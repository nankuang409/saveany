"""Bili Note integration API."""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api", tags=["Bili Note"])


@dataclass(frozen=True)
class BiliNoteConfig:
    script_path: Path
    archive_root: Path
    work_root: Path
    obsidian_vault_root: Path


@dataclass(frozen=True)
class BiliNotePaths:
    work_dir: Path
    archive_dir: Path


class BiliNoteRequest(BaseModel):
    url: str
    title: str = ""
    output_dir: str = ""
    include_comments: bool = True
    force: bool = False
    subtitle_mode: str = "auto"


class BiliNoteResponse(BaseModel):
    success: bool
    work_dir: str
    archive_dir: str
    report_path: str
    summary: dict | None = None
    output: str = ""


class OpenPathRequest(BaseModel):
    path: str


class OpenPathResponse(BaseModel):
    success: bool
    path: str


def _default_script_candidates() -> list[Path]:
    home = Path.home()
    return [
        home / ".codex" / "skills" / "bili-note" / "scripts" / "run_bili_note.py",
        home / ".codex" / "skills" / "rimagination-bili-note" / "scripts" / "run_bili_note.py",
        home / ".agents" / "skills" / "bili-note" / "scripts" / "run_bili_note.py",
        home / ".agents" / "skills" / "rimagination-bili-note" / "scripts" / "run_bili_note.py",
    ]


def resolve_bili_note_script(env: Mapping[str, str] | None = None) -> Path:
    env = env or os.environ
    configured = env.get("BILI_NOTE_SCRIPT", "").strip()
    candidates = [Path(configured).expanduser()] if configured else _default_script_candidates()

    for candidate in candidates:
        if candidate.is_file():
            return candidate

    searched = ", ".join(str(path) for path in candidates)
    raise FileNotFoundError(
        "未找到 Rimagination/bili-note 的 run_bili_note.py。"
        "请先安装 skill，或设置 BILI_NOTE_SCRIPT 指向脚本路径。"
        f" 已检查: {searched}"
    )


def load_bili_note_config(env: Mapping[str, str] | None = None) -> BiliNoteConfig:
    env = env or os.environ
    default_vault = Path.home() / "Documents" / "Notes"
    default_archive = default_vault / "Bilibili"
    default_work = Path(__file__).resolve().parent / "data" / "bili_note_work"
    archive_root = Path(env.get("BILI_NOTE_OUTPUT_DIR", str(default_archive))).expanduser()
    vault_root = Path(env.get("BILI_NOTE_OBSIDIAN_VAULT", str(archive_root.parent))).expanduser()

    return BiliNoteConfig(
        script_path=resolve_bili_note_script(env),
        archive_root=archive_root,
        work_root=Path(env.get("BILI_NOTE_WORK_DIR", str(default_work))).expanduser(),
        obsidian_vault_root=vault_root,
    )


def safe_slug(value: str, default: str = "bili") -> str:
    value = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", value, flags=re.UNICODE).strip("_")
    return value[:80] or default


def source_id(source: str) -> str:
    bv_match = re.search(r"BV[0-9A-Za-z]+", source)
    if bv_match:
        return bv_match.group(0)

    opus_match = re.search(r"(?:opus|dynamic)/(\d+)", source)
    if opus_match:
        return f"O{opus_match.group(1)}"

    numeric_match = re.search(r"\b(\d{12,})\b", source)
    if numeric_match:
        return f"O{numeric_match.group(1)}"

    return safe_slug(source)


def create_bili_note_paths(source: str, title: str, config: BiliNoteConfig) -> BiliNotePaths:
    sid = source_id(source)
    title_slug = safe_slug(title, "note") if title else "note"
    return BiliNotePaths(
        work_dir=config.work_root / sid,
        archive_dir=config.archive_root / f"{sid}_{title_slug}",
    )


def obsidian_registry_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "obsidian" / "obsidian.json"


def ensure_obsidian_vault(vault_root: Path, registry_path: Path | None = None) -> None:
    vault_root = vault_root.expanduser().resolve()
    obsidian_dir = vault_root / ".obsidian"
    obsidian_dir.mkdir(parents=True, exist_ok=True)

    registry_path = registry_path or obsidian_registry_path()
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(registry_path.read_text(encoding="utf-8")) if registry_path.is_file() else {}
    except json.JSONDecodeError:
        data = {}

    vaults = data.get("vaults")
    if not isinstance(vaults, dict):
        vaults = {}
        data["vaults"] = vaults

    vault_path = str(vault_root)
    for vault in vaults.values():
        if isinstance(vault, dict) and vault.get("path") == vault_path:
            return

    key = safe_slug(vault_root.name, "notes")
    if key in vaults:
        key = f"{key}_{hashlib.sha1(vault_path.encode('utf-8')).hexdigest()[:8]}"
    vaults[key] = {
        "path": vault_path,
        "ts": int(time.time() * 1000),
        "open": True,
    }
    registry_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def note_path_for_archive(archive_dir: Path) -> Path:
    return archive_dir / "README.md"


def can_reuse_bili_note_run(paths: BiliNotePaths, *, include_comments: bool) -> bool:
    report = paths.work_dir / "bili_note_run_report.md"
    if not report.is_file():
        return False
    if not include_comments:
        return True
    return (paths.work_dir / "comments_raw.json").is_file() or (paths.archive_dir / "comments" / "comments_raw.json").is_file()


def read_run_summary(paths: BiliNotePaths) -> dict | None:
    report_json = paths.work_dir / "bili_note_run_report.json"
    if not report_json.is_file():
        return None
    try:
        data = json.loads(report_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    summary = data.get("summary") if isinstance(data, dict) else None
    return summary if isinstance(summary, dict) else None


def build_bili_note_command(
    script_path: Path,
    source: str,
    work_dir: Path,
    archive_dir: Path,
    *,
    include_comments: bool,
    force: bool,
    subtitle_mode: str,
) -> list[str]:
    command = [
        sys.executable,
        str(script_path),
        source,
        "--work-dir",
        str(work_dir),
        "--archive-dir",
        str(archive_dir),
        "--subtitle-mode",
        subtitle_mode,
    ]
    if include_comments:
        command.append("--comments")
    if force:
        command.append("--force")
    return command


def parse_summary(output: str) -> dict | None:
    start = output.rfind("\n{")
    if start == -1:
        start = output.find("{")
    else:
        start += 1
    if start == -1:
        return None
    try:
        data = json.loads(output[start:])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def resolve_open_path(req: OpenPathRequest, config: BiliNoteConfig) -> Path:
    target = Path(req.path).expanduser().resolve()
    if not target.exists():
        raise ValueError("路径不存在")

    allowed_root = config.archive_root.resolve()
    if not _is_relative_to(target, allowed_root):
        raise ValueError("只能打开 Obsidian vault 中的 Bili Note 材料")

    return target


def open_target_for_path(path: Path) -> Path:
    if path.is_dir():
        readme = path / "README.md"
        if readme.is_file():
            return readme
    return path


def build_obsidian_uri(path: Path, vault_root: Path) -> str:
    target = open_target_for_path(path).resolve()
    vault_root = vault_root.expanduser().resolve()
    try:
        file_path = target.relative_to(vault_root).as_posix()
    except ValueError:
        return "obsidian://open?path=" + quote(str(target), safe="/")
    return (
        "obsidian://open?vault="
        + quote(vault_root.name)
        + "&file="
        + quote(file_path, safe="/")
    )


def build_open_command(path: Path, vault_root: Path | None = None) -> list[str]:
    target = open_target_for_path(path)
    if target.suffix.lower() == ".md":
        uri = build_obsidian_uri(target, vault_root) if vault_root else "obsidian://open?path=" + quote(str(target), safe="/")
        return ["open", uri]
    return ["open", str(target)]


@router.post("/open-path", response_model=OpenPathResponse)
async def open_path(req: OpenPathRequest) -> OpenPathResponse:
    try:
        config = load_bili_note_config()
        ensure_obsidian_vault(config.obsidian_vault_root)
        target = resolve_open_path(req, config)
        subprocess.run(build_open_command(target, config.obsidian_vault_root), check=True)
        return OpenPathResponse(success=True, path=str(target))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail=f"打开路径失败: {exc}")


@router.post("/bili-note", response_model=BiliNoteResponse)
async def generate_bili_note(req: BiliNoteRequest) -> BiliNoteResponse:
    if req.subtitle_mode not in {"auto", "public", "browser", "none"}:
        raise HTTPException(status_code=400, detail="subtitle_mode 必须是 auto/public/browser/none")

    try:
        config = load_bili_note_config()
        if req.output_dir.strip():
            config = BiliNoteConfig(
                script_path=config.script_path,
                archive_root=Path(req.output_dir).expanduser(),
                work_root=config.work_root,
                obsidian_vault_root=Path(req.output_dir).expanduser().parent,
            )
        ensure_obsidian_vault(config.obsidian_vault_root)
        paths = create_bili_note_paths(req.url, req.title, config)
        paths.work_dir.mkdir(parents=True, exist_ok=True)
        paths.archive_dir.mkdir(parents=True, exist_ok=True)

        report_path = note_path_for_archive(paths.archive_dir)
        if not req.force and can_reuse_bili_note_run(paths, include_comments=req.include_comments):
            return BiliNoteResponse(
                success=True,
                work_dir=str(paths.work_dir),
                archive_dir=str(paths.archive_dir),
                report_path=str(report_path),
                summary=read_run_summary(paths),
                output="cached",
            )

        command = build_bili_note_command(
            config.script_path,
            req.url,
            paths.work_dir,
            paths.archive_dir,
            include_comments=req.include_comments,
            force=req.force,
            subtitle_mode=req.subtitle_mode,
        )

        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        output = stdout.decode("utf-8", errors="replace")
        error_output = stderr.decode("utf-8", errors="replace")

        if process.returncode != 0:
            detail = error_output.strip() or output.strip() or "bili-note 执行失败"
            raise HTTPException(status_code=500, detail=detail)

        return BiliNoteResponse(
            success=True,
            work_dir=str(paths.work_dir),
            archive_dir=str(paths.archive_dir),
            report_path=str(report_path),
            summary=parse_summary(output),
            output=output,
        )
    except HTTPException:
        raise
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"生成 Bili Note 失败: {exc}")
