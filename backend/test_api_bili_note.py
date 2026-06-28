import os
import json
import sys
import tempfile
import unittest
from pathlib import Path

from api_bili_note import (
    BiliNoteConfig,
    build_bili_note_command,
    build_obsidian_uri,
    can_reuse_bili_note_run,
    create_bili_note_paths,
    OpenPathRequest,
    build_open_command,
    ensure_obsidian_vault,
    note_path_for_archive,
    open_target_for_path,
    resolve_open_path,
    resolve_bili_note_script,
)


class BiliNoteIntegrationTest(unittest.TestCase):
    def test_resolve_bili_note_script_prefers_env_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "run_bili_note.py"
            script.write_text("", encoding="utf-8")

            resolved = resolve_bili_note_script({"BILI_NOTE_SCRIPT": str(script)})

            self.assertEqual(script, resolved)

    def test_create_bili_note_paths_uses_stable_source_id_and_safe_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = BiliNoteConfig(
                script_path=Path(tmp) / "run_bili_note.py",
                archive_root=Path(tmp) / "archive",
                work_root=Path(tmp) / "work",
                obsidian_vault_root=Path(tmp),
            )

            paths = create_bili_note_paths(
                "https://www.bilibili.com/video/BV1abc123456/",
                "Go / Redis: 从入门到实践?",
                config,
            )

            self.assertEqual(Path(tmp) / "work" / "BV1abc123456", paths.work_dir)
            self.assertEqual(Path(tmp) / "archive" / "BV1abc123456_Go_Redis_从入门到实践", paths.archive_dir)

    def test_can_reuse_bili_note_run_reuses_fast_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = create_bili_note_paths(
                "https://www.bilibili.com/video/BV1abc123456/",
                "title",
                BiliNoteConfig(
                    script_path=Path(tmp) / "run_bili_note.py",
                    archive_root=Path(tmp) / "archive",
                    work_root=Path(tmp) / "work",
                    obsidian_vault_root=Path(tmp),
                ),
            )
            paths.work_dir.mkdir(parents=True)
            (paths.work_dir / "bili_note_run_report.md").write_text("report", encoding="utf-8")

            self.assertTrue(can_reuse_bili_note_run(paths, include_comments=False))

    def test_can_reuse_bili_note_run_requires_comments_for_full_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = create_bili_note_paths(
                "https://www.bilibili.com/video/BV1abc123456/",
                "title",
                BiliNoteConfig(
                    script_path=Path(tmp) / "run_bili_note.py",
                    archive_root=Path(tmp) / "archive",
                    work_root=Path(tmp) / "work",
                    obsidian_vault_root=Path(tmp),
                ),
            )
            paths.work_dir.mkdir(parents=True)
            (paths.work_dir / "bili_note_run_report.md").write_text("report", encoding="utf-8")

            self.assertFalse(can_reuse_bili_note_run(paths, include_comments=True))

            (paths.work_dir / "comments_raw.json").write_text("[]", encoding="utf-8")
            self.assertTrue(can_reuse_bili_note_run(paths, include_comments=True))

    def test_build_bili_note_command_passes_work_archive_and_comments(self):
        script = Path("/opt/bili-note/scripts/run_bili_note.py")
        command = build_bili_note_command(
            script,
            "https://www.bilibili.com/video/BV1abc123456/",
            Path("/tmp/work/BV1abc123456"),
            Path("/tmp/archive/BV1abc123456_title"),
            include_comments=True,
            force=True,
            subtitle_mode="auto",
        )

        self.assertEqual(sys.executable, command[0])
        self.assertEqual(str(script), command[1])
        self.assertIn("--work-dir", command)
        self.assertIn("/tmp/work/BV1abc123456", command)
        self.assertIn("--archive-dir", command)
        self.assertIn("/tmp/archive/BV1abc123456_title", command)
        self.assertIn("--comments", command)
        self.assertIn("--force", command)
        self.assertIn("--subtitle-mode", command)
        self.assertIn("auto", command)

    def test_build_bili_note_command_omits_comments_for_fast_mode(self):
        command = build_bili_note_command(
            Path("/opt/bili-note/scripts/run_bili_note.py"),
            "https://www.bilibili.com/video/BV1abc123456/",
            Path("/tmp/work/BV1abc123456"),
            Path("/tmp/archive/BV1abc123456_title"),
            include_comments=False,
            force=False,
            subtitle_mode="auto",
        )

        self.assertNotIn("--comments", command)
        self.assertNotIn("--force", command)

    def test_resolve_open_path_allows_archive_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = BiliNoteConfig(
                script_path=Path(tmp) / "run_bili_note.py",
                archive_root=Path(tmp) / "archive",
                work_root=Path(tmp) / "work",
                obsidian_vault_root=Path(tmp),
            )
            note = config.archive_root / "BV1abc123456" / "README.md"
            note.parent.mkdir(parents=True)
            note.write_text("note", encoding="utf-8")

            resolved = resolve_open_path(OpenPathRequest(path=str(note)), config)

            self.assertEqual(note.resolve(), resolved)

    def test_resolve_open_path_rejects_paths_outside_bili_note_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = BiliNoteConfig(
                script_path=Path(tmp) / "run_bili_note.py",
                archive_root=Path(tmp) / "archive",
                work_root=Path(tmp) / "work",
                obsidian_vault_root=Path(tmp),
            )
            outside = Path(tmp) / "outside.md"
            outside.write_text("outside", encoding="utf-8")

            with self.assertRaises(ValueError):
                resolve_open_path(OpenPathRequest(path=str(outside)), config)

    def test_note_path_for_archive_points_to_readme(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive"
            archive.mkdir()

            note_path = note_path_for_archive(archive)

            self.assertEqual(archive / "README.md", note_path)

    def test_open_target_for_path_uses_readme_for_archive_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive"
            archive.mkdir()
            readme = archive / "README.md"
            readme.write_text("note", encoding="utf-8")

            target = open_target_for_path(archive)

            self.assertEqual(readme, target)

    def test_build_open_command_uses_obsidian_for_markdown_files(self):
        path = Path("/tmp/report.md")

        command = build_open_command(path)

        self.assertEqual("open", command[0])
        self.assertEqual("obsidian://open?path=/tmp/report.md", command[1])

    def test_build_obsidian_uri_uses_vault_and_relative_file(self):
        path = Path("/tmp/Notes/Bilibili/BV1abc/README.md")

        uri = build_obsidian_uri(path, Path("/tmp/Notes"))

        self.assertEqual("obsidian://open?vault=Notes&file=Bilibili/BV1abc/README.md", uri)

    def test_ensure_obsidian_vault_creates_obsidian_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Notes"
            registry = Path(tmp) / "obsidian.json"

            ensure_obsidian_vault(root, registry)

            self.assertTrue((root / ".obsidian").is_dir())
            data = json.loads(registry.read_text(encoding="utf-8"))
            self.assertEqual(str(root.resolve()), data["vaults"]["Notes"]["path"])


if __name__ == "__main__":
    unittest.main()
