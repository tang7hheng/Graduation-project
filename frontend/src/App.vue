<template>
  <el-container class="app-layout">
    <el-aside width="220px" class="app-aside">
      <div class="brand-box">
        <div class="brand-icon">B</div>
        <div class="brand-text">
          <div class="brand-title">创作者数据助手</div>
          <div class="brand-sub">智能分析与辅助系统</div>
        </div>
      </div>

      <nav class="side-nav">
        <div v-for="group in menuGroups" :key="group.label" class="nav-group">
          <div class="nav-group-label">{{ group.label }}</div>
          <button
            v-for="item in group.items"
            :key="item.key"
            type="button"
            class="nav-item"
            :class="{ active: activeMenu === item.key }"
            @click="navigateSidebar(item.key)"
          >
            <el-icon class="nav-icon"><component :is="item.icon" /></el-icon>
            <span>{{ item.title }}</span>
          </button>
        </div>
      </nav>

      <div class="aside-footer">
        <div class="footer-ver">Creator Studio v3.2</div>
        <div class="footer-stack">Vue 3 · FastAPI · ECharts</div>
      </div>
    </el-aside>

    <el-container class="main-shell">
      <el-header class="app-header">
        <div class="header-left">
          <h1 class="page-title">{{ currentTitle }}</h1>
        </div>
        <div class="header-right">
          <div class="dataset-switcher">
            <span class="switcher-dot"></span>
            <span class="switcher-label">当前样本库</span>
            <el-select
              v-model="currentDatasetId"
              size="small"
              class="switcher-select"
              :loading="loadingDatasets"
              @change="handleDatasetChange"
            >
              <el-option
                v-for="ds in datasets"
                :key="ds.id"
                :label="ds.name + ' (' + ds.video_count + '条)'"
                :value="ds.id"
              >
                <div class="ds-opt-row">
                  <span class="ds-opt-name">
                    {{ ds.name }}
                    <el-tag v-if="ds.is_default" size="small" type="info" effect="plain" round class="ds-opt-tag">
                      默认
                    </el-tag>
                  </span>
                  <span class="ds-opt-cnt">{{ ds.video_count }} 条</span>
                </div>
              </el-option>
              <el-option
                :label="'全部样本库合并视图 (' + totalUniqueVideos + '条)'"
                :value="0"
              >
                <div class="ds-opt-row">
                  <span class="ds-opt-name">全部样本库合并视图</span>
                  <span class="ds-opt-cnt">{{ totalUniqueVideos }} 条</span>
                </div>
              </el-option>
            </el-select>
            <span class="switcher-meta">{{ health.categories_count }} 分区</span>
            <el-button
              size="small"
              text
              type="primary"
              class="manage-btn"
              @click="openDatasetManager"
            >
              管理
            </el-button>
          </div>
        </div>
      </el-header>

      <el-main class="app-main">
        <div class="main-inner">
          <DashboardView
            v-if="activeMenu === 'dashboard'"
            :categories="categories"
            @filter-keyword="handleFilterKeyword"
            @open-ai-dataset="openAiForDataset"
          />
          <VideosView
            v-else-if="activeMenu === 'videos'"
            :categories="categories"
            :initial-keyword="videoSearchKeyword"
            :open-manager-signal="openManagerSignal"
            @clear-initial-keyword="videoSearchKeyword = ''"
            @data-updated="refreshMeta"
            @open-dashboard-dataset="openDashboardForDataset"
            @open-ai-dataset="openAiForDataset"
            @open-competitor="openCompetitor"
            @open-ai-video="openAiForVideo"
            @open-recommend="openRecommendForQuery"
          />
          <PredictView v-else-if="activeMenu === 'predict'" :categories="categories" />
          <RecommendView
            v-else-if="activeMenu === 'recommend'"
            :categories="categories"
            :initial-query="recommendNav.query"
            :trigger-query="recommendNav.trigger"
            @open-competitor="openCompetitor"
            @open-ai-video="openAiForVideo"
          />
          <CompetitorView
            v-else-if="activeMenu === 'competitor'"
            :initial-bvid="competitorNav.bvid"
            :trigger-bvid="competitorNav.trigger"
            @open-ai-review="handleOpenAiReview"
            @data-updated="refreshMeta"
          />
          <AiAdvisorView
            v-else-if="activeMenu === 'ai'"
            :categories="categories"
            :initial-context="aiContext"
            @clear-context="aiContext = null"
          />
          <DraftsView v-else-if="activeMenu === 'drafts'" :categories="categories" />
          <TrendsView
            v-else-if="activeMenu === 'trends'"
            @data-updated="refreshMeta"
            @open-competitor="openCompetitor"
          />
        </div>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { getCategories, getHealth } from './api'
import {
  currentDatasetId,
  datasets,
  loadDatasets,
  setDataset,
  loadingDatasets,
  totalUniqueVideos,
} from './stores/dataset'
import DashboardView from './views/DashboardView.vue'
import VideosView from './views/VideosView.vue'
import PredictView from './views/PredictView.vue'
import RecommendView from './views/RecommendView.vue'
import CompetitorView from './views/CompetitorView.vue'
import AiAdvisorView from './views/AiAdvisorView.vue'
import DraftsView from './views/DraftsView.vue'
import TrendsView from './views/TrendsView.vue'

const activeMenu = ref('dashboard')
const categories = ref([])
const health = ref({ total_videos: 0, categories_count: 0 })
const aiContext = ref(null)
const videoSearchKeyword = ref('')
const openManagerSignal = ref(0)
let navTrigger = 0
const competitorNav = ref({ bvid: '', trigger: 0 })
const recommendNav = ref({ query: '', trigger: 0 })

const menuGroups = [
  {
    label: '数据与洞察',
    items: [
      { key: 'videos', title: '数据采集与样本库', icon: 'Collection' },
      { key: 'dashboard', title: '多维可视化大屏', icon: 'DataAnalysis' },
    ],
  },
  {
    label: '拆解与预判',
    items: [
      { key: 'competitor', title: '竞品雷达拆解', icon: 'Aim' },
      { key: 'predict', title: '热度预测分析', icon: 'TrendCharts' },
      { key: 'recommend', title: '相似爆款参考', icon: 'Search' },
    ],
  },
  {
    label: '决策与沉淀',
    items: [
      { key: 'ai', title: 'AI 智能诊断', icon: 'ChatDotRound' },
      { key: 'drafts', title: '选题草稿本', icon: 'Notebook' },
      { key: 'trends', title: '定时趋势追踪', icon: 'Timer' },
    ],
  },
]

const titleMap = {
  dashboard: '多维可视化大屏',
  videos: '数据采集与管理',
  predict: '热度预测与特征分析',
  recommend: '相似爆款参考推荐',
  competitor: '竞品雷达深度拆解',
  ai: 'AI 多轮诊断与运营报告',
  drafts: '创作者选题草稿本',
  trends: '定时采集与热度趋势追踪',
}

const currentTitle = computed(() => titleMap[activeMenu.value] || '多维可视化大屏')

async function refreshActiveMeta() {
  try {
    const dsId = currentDatasetId.value
    const [h, c] = await Promise.all([getHealth(dsId), getCategories(dsId)])
    health.value = h || { total_videos: 0, categories_count: 0 }
    categories.value = c?.items || c?.categories || []
  } catch (err) {
    console.error('加载元数据失败', err)
  }
}

async function refreshMeta() {
  await loadDatasets()
  await refreshActiveMeta()
}

function handleDatasetChange() {
  refreshActiveMeta()
}

function openDatasetManager() {
  activeMenu.value = 'videos'
  openManagerSignal.value += 1
}

function goTo(view) {
  activeMenu.value = view
  nextTick(() => {
    const main = document.querySelector('.app-main')
    if (main) main.scrollTop = 0
  })
}

function navigateSidebar(key) {
  if (activeMenu.value === key) return
  competitorNav.value = { bvid: '', trigger: ++navTrigger }
  recommendNav.value = { query: '', trigger: ++navTrigger }
  if (key === 'ai') aiContext.value = null
  activeMenu.value = key
}

function activateDataset(datasetId) {
  const parsed = Number(datasetId)
  const id = datasetId !== undefined && datasetId !== null && datasetId !== '' && Number.isFinite(parsed)
    ? parsed
    : currentDatasetId.value
  setDataset(id)
  if (id > 0 && !datasets.value.some((d) => d.id === id)) loadDatasets()
  return id
}

function openCompetitor(bvid) {
  if (!bvid) return
  competitorNav.value = { bvid, trigger: ++navTrigger }
  goTo('competitor')
}

function openAiForVideo(bvid, video = {}) {
  if (!bvid) return
  const extra = video && typeof video === 'object' ? video : {}
  const label = extra.title ? '《' + extra.title + '》（' + bvid + '）' : bvid
  aiContext.value = {
    trigger: ++navTrigger,
    reset: true,
    bvid,
    title: extra.title || '',
    tname: '全部',
    autoPrompt: '请对视频 ' + label + ' 进行竞品复盘，分析其优势与不足，并给出改进建议。',
  }
  goTo('ai')
}

function openAiForDataset(datasetId) {
  const id = activateDataset(datasetId)
  aiContext.value = {
    trigger: ++navTrigger,
    reset: true,
    datasetId: id,
    bvid: '',
    title: '',
    tname: '全部',
    autoPrompt: '请诊断当前样本库的整体表现与发展趋势，并给出可执行的创作建议。',
  }
  goTo('ai')
}

function openDashboardForDataset(datasetId) {
  activateDataset(datasetId)
  goTo('dashboard')
}

function openRecommendForQuery(query) {
  const q = String(query || '').trim()
  if (!q) return
  recommendNav.value = { query: q, trigger: ++navTrigger }
  goTo('recommend')
}

function handleOpenAiReview(ctx) {
  aiContext.value = { ...ctx, trigger: ++navTrigger, reset: true }
  goTo('ai')
}

function handleFilterKeyword(kw) {
  videoSearchKeyword.value = kw
  activeMenu.value = 'videos'
}

watch(currentDatasetId, () => {
  refreshActiveMeta()
})

onMounted(refreshMeta)
</script>

<style scoped>
.app-layout {
  height: 100vh;
  background: var(--bg-page);
}

.app-aside {
  background: #ffffff;
  border-right: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  padding: 0 12px;
  user-select: none;
}

.brand-box {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 18px 8px 16px;
  border-bottom: 1px solid #f1f5f9;
  margin-bottom: 12px;
}

.brand-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: linear-gradient(135deg, #4f6ef7, #fb7299);
  color: #ffffff;
  font-weight: 800;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.brand-title {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.2;
}

.brand-sub {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 2px;
}

.side-nav {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-bottom: 12px;
}

.nav-group-label {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
  letter-spacing: 0.04em;
  padding: 0 10px 6px;
}

.nav-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  border: none;
  background: transparent;
  color: #475569;
  font-size: 13.5px;
  font-weight: 500;
  padding: 9px 12px;
  border-radius: 8px;
  cursor: pointer;
  text-align: left;
  transition: all 0.16s ease;
  margin-bottom: 2px;
}

.nav-item:hover {
  background: #f8fafc;
  color: #1e293b;
}

.nav-item.active {
  background: #eef2ff;
  color: #4f6ef7;
  font-weight: 600;
}

.nav-icon {
  font-size: 16px;
  flex-shrink: 0;
}

.aside-footer {
  padding: 12px 10px 14px;
  border-top: 1px solid #f1f5f9;
  font-size: 11px;
  color: #94a3b8;
  line-height: 1.6;
}

.footer-ver {
  font-weight: 600;
  color: #64748b;
}

.main-shell {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.app-header {
  height: 60px;
  background: #ffffff;
  border-bottom: 1px solid var(--border-subtle);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 28px;
  flex-shrink: 0;
}

.page-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.01em;
}

.dataset-switcher {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  padding: 4px 10px 4px 12px;
  font-size: 12.5px;
  color: #475569;
}

.switcher-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #10b981;
  flex-shrink: 0;
}

.switcher-label {
  color: #64748b;
  font-weight: 500;
  white-space: nowrap;
}

.switcher-select {
  width: 220px;
}

.switcher-select :deep(.el-select__wrapper) {
  box-shadow: none !important;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
}

.switcher-meta {
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
  padding-left: 2px;
}

.manage-btn {
  padding: 2px 6px;
  font-weight: 600;
}

.ds-opt-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.ds-opt-name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
}

.ds-opt-tag {
  height: 18px;
  line-height: 16px;
  padding: 0 6px;
  font-size: 11px;
}

.ds-opt-cnt {
  color: #94a3b8;
  font-size: 12px;
}

.app-main {
  padding: 24px 28px 32px;
  overflow-y: auto;
  background: var(--bg-page);
}

.main-inner {
  max-width: 1360px;
  margin: 0 auto;
}
</style>
