import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

export async function parseVideo(url) {
  const { data } = await api.post('/parse', { url })
  return data
}

export async function getDirectUrl(url, formatId) {
  const { data } = await api.post('/direct-url', { url, format_id: formatId })
  return data
}

export function getDownloadUrl() {
  return '/api/download'
}

export async function downloadViaServer(url, formatId) {
  const response = await api.post(
    '/download',
    { url, format_id: formatId },
    { responseType: 'blob', timeout: 600000 }
  )
  return response
}

export async function generateBiliNote(url, title, includeComments = false) {
  const { data } = await api.post(
    '/bili-note',
    { url, title, include_comments: includeComments },
    { timeout: 1800000 }
  )
  return data
}

export async function openLocalPath(path) {
  const { data } = await api.post('/open-path', { path })
  return data
}
