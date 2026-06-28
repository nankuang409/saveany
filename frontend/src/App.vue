<template>
  <div class="min-h-screen flex flex-col bg-bg-main">
    <AppHeader />
    <main class="flex-1">
      <HeroSection
        @parse="handleParse"
        :loading="loading"
        :compact="!!videoData"
        :showSlogan="!videoData || demoMode"
      />
      <!-- 视频信息 + AI 总结：左右双栏同屏布局 -->
      <section v-if="videoData" class="py-4 sm:py-6 bg-white">
        <div class="max-w-7xl mx-auto px-4 sm:px-6">
          <div class="flex flex-col lg:flex-row gap-6">
            <!-- 左栏：视频信息 -->
            <div class="w-full lg:w-2/5 lg:flex-shrink-0">
              <VideoResult
                :video="videoData"
                :downloading="downloading"
                :summarizing="summarizing"
                :videoUrl="currentUrl"
                :noteGenerating="noteGenerating"
                :noteMode="noteMode"
                :noteResult="noteResult"
                @open-note-path="handleOpenNotePath"
                @download="handleDownload"
                @summarize="handleSummarize"
                @generate-note="handleGenerateBiliNote"
                @generate-note-with-comments="handleGenerateBiliNoteWithComments"
              />
            </div>
            <!-- 右栏：AI 总结 -->
            <div class="w-full lg:w-3/5 min-w-0">
              <VideoSummary
                :videoUrl="currentUrl"
                :videoTitle="videoData.title"
                :key="summaryKey"
                @loading-change="handleSummarizeLoadingChange"
              />
            </div>
          </div>
        </div>
      </section>
      <FeatureSection />
      <PlatformSection />
    </main>
    <AppFooter />

  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import AppHeader from './components/AppHeader.vue'
import HeroSection from './components/HeroSection.vue'
import VideoResult from './components/VideoResult.vue'
import VideoSummary from './components/VideoSummary.vue'
import FeatureSection from './components/FeatureSection.vue'
import PlatformSection from './components/PlatformSection.vue'
import AppFooter from './components/AppFooter.vue'
import { parseVideo, downloadViaServer, generateBiliNote, openLocalPath } from './api/video.js'

const demoMode = ref(false)
let enterCount = 0
let enterTimer = null

function onKeyDown(e) {
  if (e.key === 'Enter' && !e.target.matches('input, textarea, [contenteditable]')) {
    enterCount++
    clearTimeout(enterTimer)
    if (enterCount >= 3) {
      demoMode.value = !demoMode.value
      enterCount = 0
    } else {
      enterTimer = setTimeout(() => { enterCount = 0 }, 800)
    }
  }
}

onMounted(() => {
  document.addEventListener('keydown', onKeyDown)
})
onBeforeUnmount(() => { document.removeEventListener('keydown', onKeyDown) })

// ===== 视频功能 =====
const loading = ref(false)
const downloading = ref(false)
const videoData = ref(null)
const currentUrl = ref('')
const summaryKey = ref(0)
const summarizing = ref(false)
const noteGenerating = ref(false)
const noteMode = ref('')
const noteResult = ref(null)

function handleSummarize() {
  summaryKey.value++
}

function handleSummarizeLoadingChange(isLoading) {
  summarizing.value = isLoading
}

async function handleParse(url) {
  loading.value = true
  videoData.value = null
  noteResult.value = null
  currentUrl.value = url
  try {
    const res = await parseVideo(url)
    if (res.success) {
      videoData.value = res.data
      summaryKey.value++
    } else {
      alert('解析失败：' + (res.error || '未知错误'))
    }
  } catch (err) {
    const msg = err.response?.data?.detail?.error || err.response?.data?.detail || err.message
    alert('解析失败：' + msg)
  } finally {
    loading.value = false
  }
}

async function handleOpenNotePath(path) {
  try {
    await openLocalPath(path)
  } catch (err) {
    const msg = err.response?.data?.detail || err.message || '请稍后重试'
    alert('打开失败：' + msg)
  }
}

async function runBiliNote(includeComments) {
  noteGenerating.value = true
  noteMode.value = includeComments ? 'full' : 'fast'
  noteResult.value = null
  try {
    noteResult.value = await generateBiliNote(currentUrl.value, videoData.value?.title || '', includeComments)
  } catch (err) {
    const msg = err.response?.data?.detail || err.message || '请稍后重试'
    alert('生成学习笔记失败：' + msg)
  } finally {
    noteGenerating.value = false
    noteMode.value = ''
  }
}

async function handleGenerateBiliNote() {
  await runBiliNote(false)
}

async function handleGenerateBiliNoteWithComments() {
  await runBiliNote(true)
}

async function handleDownload(formatId) {
  downloading.value = true
  try {
    const response = await downloadViaServer(currentUrl.value, formatId)
    const contentDisposition = response.headers['content-disposition']
    let filename = 'video.mp4'
    if (contentDisposition) {
      const match = contentDisposition.match(/filename\*?=(?:UTF-8'')?([^;\n]+)/i)
      if (match) filename = decodeURIComponent(match[1].replace(/"/g, ''))
    }
    const blob = new Blob([response.data])
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    window.URL.revokeObjectURL(url)
  } catch (err) {
    alert('下载失败：' + (err.message || '请稍后重试'))
  } finally {
    downloading.value = false
  }
}
</script>

<style>
@keyframes toast-in {
  from { opacity: 0; transform: translate(-50%, -10px); }
  to { opacity: 1; transform: translate(-50%, 0); }
}
.animate-toast-in {
  animation: toast-in 0.3s ease-out;
}
</style>
