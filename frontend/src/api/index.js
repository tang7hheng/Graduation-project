import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

export const getHealth = (dataset_id = 1) =>
  api.get('/health', { params: { dataset_id } }).then((r) => r.data)

export const getCategories = (dataset_id = 1) =>
  api.get('/categories', { params: { dataset_id } }).then((r) => r.data)

export const getVideos = (params) => api.get('/videos', { params }).then((r) => r.data)

export const triggerCrawl = (payload = {}) =>
  api.post('/crawl', payload, { timeout: 60000 }).then((r) => r.data)

export const getDashboard = (tname, dataset_id = 1) =>
  api
    .get('/dashboard', {
      params: {
        dataset_id,
        ...(tname && tname !== '全部' ? { tname } : {}),
      },
    })
    .then((r) => r.data)

export const getModelMetrics = (dataset_id = 1) =>
  api.get('/model/metrics', { params: { dataset_id } }).then((r) => r.data)

export const predictVideo = (payload) => api.post('/model/predict', payload).then((r) => r.data)

export const recommendVideos = (params) => api.get('/recommend', { params }).then((r) => r.data)

export const getAiAdvice = (payload) =>
  api.post('/ai/advise', payload, { timeout: 45000 }).then((r) => r.data)

// 竞品五维雷达拆解（核心雷达与热评情感分析解耦）
export const analyzeCompetitor = (bvid, refresh = false, dataset_id = 1) =>
  api
    .get('/competitor/analyze', { params: { bvid, refresh, dataset_id } })
    .then((r) => r.data)

export const getCompetitorComments = ({ bvid, aid, max_count = 50 } = {}) =>
  api
    .get('/competitor/comments', {
      params: {
        ...(bvid ? { bvid } : {}),
        ...(aid ? { aid } : {}),
        max_count,
      },
      timeout: 45000,
    })
    .then((r) => r.data)

// AI 多轮对话
export const sendAiChat = (payload) =>
  api.post('/ai/chat', payload, { timeout: 45000 }).then((r) => r.data)

// 查看发给 AI 的结构化数据包（JSON）
export const getAiContextPreview = (params) =>
  api.get('/ai/context-preview', { params, timeout: 30000 }).then((r) => r.data)

// 创作者选题草稿本
export const getDrafts = (status) =>
  api.get('/drafts', { params: status && status !== '全部' ? { status } : {} }).then((r) => r.data)
export const createDraft = (payload) => api.post('/drafts', payload).then((r) => r.data)
export const updateDraft = (id, payload) => api.put('/drafts/' + id, payload).then((r) => r.data)
export const deleteDraft = (id) => api.delete('/drafts/' + id).then((r) => r.data)

// 定时采集调度与热度趋势追踪
export const getSchedulerStatus = () => api.get('/scheduler/status').then((r) => r.data)
export const updateSchedulerConfig = (payload) => api.post('/scheduler/config', payload).then((r) => r.data)
export const runSchedulerNow = () => api.post('/scheduler/run-now', {}, { timeout: 60000 }).then((r) => r.data)
export const getTrends = (top_k = 15) => api.get('/trends', { params: { top_k } }).then((r) => r.data)
export const getVideoTrendSeries = (bvid) => api.get('/trends/video/' + bvid).then((r) => r.data)

// 自定义时间段异步采集
export const startCustomCrawl = (payload) => api.post('/crawl/custom', payload).then((r) => r.data)
export const getCrawlStatus = () => api.get('/crawl/status').then((r) => r.data)
export const stopCustomCrawl = () => api.post('/crawl/stop').then((r) => r.data)

// 独立样本库管理
export const getDatasets = () => api.get('/datasets').then((r) => r.data)
export const createDataset = (payload) => api.post('/datasets', payload).then((r) => r.data)
export const updateDataset = (id, payload) => api.put('/datasets/' + id, payload).then((r) => r.data)
export const deleteDataset = (id) => api.delete('/datasets/' + id).then((r) => r.data)
export const mergeDataset = (id, payload) => api.post('/datasets/' + id + '/merge', payload).then((r) => r.data)
export const getDatasetExportUrl = (id) => '/api/datasets/' + id + '/export'
