<template>
  <div class="dashboard-page" v-loading="loading">
    <!-- 顶部轻量筛选条 -->
    <div class="top-bar">
      <div class="top-bar-left">
        <span class="filter-label">数据视角</span>
        <el-select
          v-model="selectedCategory"
          placeholder="全部分区"
          filterable
          style="width: 190px"
          @change="loadData"
        >
          <el-option label="全部分区（总览）" value="全部" />
          <el-option
            v-for="c in categories"
            :key="c.tname"
            :label="c.tname + '（' + c.count + '）'"
            :value="c.tname"
          />
        </el-select>
      </div>
      <div class="top-bar-right">
        <el-button type="primary" plain size="default" @click="emit('open-ai-dataset', currentDatasetId)">
          <el-icon><ChatDotRound /></el-icon>
          AI 一键诊断当前库
        </el-button>
        <el-button plain size="default" @click="loadData">
          <el-icon><Refresh /></el-icon>
          刷新看板
        </el-button>
      </div>
    </div>

    <!-- 第一行：4 个通透 KPI 指标卡 -->
    <el-row :gutter="20" class="section-gap">
      <el-col :xs="12" :sm="6" v-for="card in kpiCards" :key="card.label">
        <div class="kpi-card">
          <div class="kpi-head">
            <span class="kpi-label">{{ card.label }}</span>
            <span class="kpi-badge" :style="{ background: card.bg, color: card.color }">
              <el-icon><component :is="card.icon" /></el-icon>
            </span>
          </div>
          <div class="kpi-value">{{ card.value }}</div>
          <div class="kpi-sub">{{ card.sub }}</div>
        </div>
      </el-col>
    </el-row>

    <!-- 第二行：2 列宽敞图表区（通过 Tab 切换减少视觉拥挤） -->
    <el-row :gutter="20" class="section-gap">
      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="studio-card">
          <template #header>
            <div class="card-header-row">
              <div>
                <div class="card-title">热门分区对比（Top 8）</div>
                <div class="card-desc">聚焦头部赛道，避免长尾干扰</div>
              </div>
              <div class="pill-tabs">
                <button
                  type="button"
                  class="pill-tab"
                  :class="{ active: leftTab === 'view' }"
                  @click="switchLeftTab('view')"
                >
                  分区播放 Top 8
                </button>
                <button
                  type="button"
                  class="pill-tab"
                  :class="{ active: leftTab === 'rate' }"
                  @click="switchLeftTab('rate')"
                >
                  分区互动率 Top 8
                </button>
              </div>
            </div>
          </template>
          <div ref="leftChartRef" class="chart-box"></div>
        </el-card>
      </el-col>

      <el-col :xs="24" :lg="12">
        <el-card shadow="never" class="studio-card">
          <template #header>
            <div class="card-header-row">
              <div>
                <div class="card-title">发布节奏与时长规律</div>
                <div class="card-desc">辅助选择最佳发布时段与视频长度</div>
              </div>
              <div class="pill-tabs">
                <button
                  type="button"
                  class="pill-tab"
                  :class="{ active: rightTab === 'hour' }"
                  @click="switchRightTab('hour')"
                >
                  24小时发布分布
                </button>
                <button
                  type="button"
                  class="pill-tab"
                  :class="{ active: rightTab === 'duration' }"
                  @click="switchRightTab('duration')"
                >
                  视频时长区间
                </button>
              </div>
            </div>
          </template>
          <div ref="rightChartRef" class="chart-box"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 第三行：热门关键词 Top 15（左侧互动词云胶囊 + 右侧精简 Top 8 排行） -->
    <el-card shadow="never" class="studio-card">
      <template #header>
        <div class="card-header-row">
          <div>
            <div class="card-title">热门关键词 Top 15</div>
            <div class="card-desc">点击任意关键词可直接跳转至视频库筛选相关爆款</div>
          </div>
          <el-tag effect="plain" round type="info">
            {{ selectedCategory === '全部' ? '全站高频词' : selectedCategory + ' 分区高频词' }}
          </el-tag>
        </div>
      </template>

      <el-row :gutter="24" align="middle">
        <el-col :xs="24" :md="13">
          <div v-if="topKeywords.length" class="kw-cloud">
            <button
              v-for="(item, idx) in topKeywords"
              :key="item.keyword || item.word"
              type="button"
              class="kw-pill"
              :style="keywordPillStyle(item, idx)"
              @click="emit('filter-keyword', item.keyword || item.word)"
            >
              <span>{{ item.keyword || item.word }}</span>
              <span class="kw-count">{{ item.count }}</span>
            </button>
          </div>
          <el-empty v-else description="暂无关键词数据" :image-size="64" />
        </el-col>
        <el-col :xs="24" :md="11">
          <div ref="kwChartRef" class="kw-chart-box"></div>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { getDashboard } from '../api'
import { currentDatasetId } from '../stores/dataset'

defineProps({
  categories: { type: Array, default: () => [] },
})
const emit = defineEmits(['filter-keyword', 'open-ai-dataset'])

const loading = ref(false)
const selectedCategory = ref('全部')
const leftTab = ref('view')
const rightTab = ref('hour')
const dashData = ref({
  kpis: {},
  category_stats: [],
  hourly_stats: [],
  duration_stats: [],
  hot_keywords: [],
})

const leftChartRef = ref(null)
const rightChartRef = ref(null)
const kwChartRef = ref(null)

let leftChart = null
let rightChart = null
let kwChart = null

const topKeywords = computed(() => (dashData.value.hot_keywords || []).slice(0, 15))

const kpiCards = computed(() => {
  const k = dashData.value.kpis || {}
  const likeRate = k.avg_like_rate !== undefined ? k.avg_like_rate : k.avg_tri_rate
  return [
    {
      label: '总视频数',
      value: (k.total_videos || 0).toLocaleString(),
      sub: selectedCategory.value === '全部' ? `覆盖 ${k.categories_count || 0} 个细分分区` : `全库共 ${k.all_videos || 0} 条`,
      icon: 'VideoPlay',
      color: '#4f6ef7',
      bg: '#eef2ff',
    },
    {
      label: '平均播放量',
      value: formatViews(k.avg_view || 0),
      sub: `平均时长 ${formatDur(k.avg_duration || 0)}`,
      icon: 'View',
      color: '#fb7299',
      bg: '#fff1f5',
    },
    {
      label: '平均点赞率',
      value: (likeRate || 0) + '%',
      sub: `综合三连率 ${k.avg_tri_rate || 0}%`,
      icon: 'Star',
      color: '#10b981',
      bg: '#ecfdf5',
    },
    {
      label: '最热分区',
      value: k.top_category || '-',
      sub: '当前样本库视频占比最高',
      icon: 'Trophy',
      color: '#f59e0b',
      bg: '#fffbeb',
    },
  ]
})

function formatViews(v) {
  if (!v) return '0'
  if (v >= 100000000) return (v / 100000000).toFixed(2) + '亿'
  if (v >= 10000) return (v / 10000).toFixed(1) + '万'
  return String(v)
}

function formatDur(sec) {
  const m = Math.floor((sec || 0) / 60)
  const s = (sec || 0) % 60
  return m > 0 ? `${m}分${s}秒` : `${s}秒`
}

function keywordPillStyle(item, idx) {
  const palette = [
    { bg: '#eef2ff', color: '#4f6ef7', border: '#dbe4ff' },
    { bg: '#fff1f5', color: '#e11d74', border: '#ffd6e4' },
    { bg: '#ecfdf5', color: '#059669', border: '#c6f6e5' },
    { bg: '#fffbeb', color: '#d97706', border: '#fde68a' },
    { bg: '#f8fafc', color: '#475569', border: '#e2e8f0' },
  ]
  const c = palette[idx % palette.length]
  const maxC = topKeywords.value[0]?.count || 1
  const ratio = item.count / maxC
  const fontSize = Math.round(12.5 + ratio * 4)
  return {
    background: c.bg,
    color: c.color,
    borderColor: c.border,
    fontSize: fontSize + 'px',
  }
}

function ensureChart(refEl, current) {
  if (!refEl) return null
  if (current) return current
  return echarts.init(refEl)
}

function renderLeftChart() {
  leftChart = ensureChart(leftChartRef.value, leftChart)
  if (!leftChart) return
  const raw = [...(dashData.value.category_stats || [])]

  if (leftTab.value === 'view') {
    const top8 = raw.sort((a, b) => b.avg_view - a.avg_view).slice(0, 8).reverse()
    leftChart.setOption(
      {
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: (params) => {
            const p = params[0]
            return `${p.name}<br/>平均播放量：<b>${formatViews(p.value)}</b>`
          },
        },
        grid: { left: 86, right: 56, top: 14, bottom: 26 },
        xAxis: {
          type: 'value',
          splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
          axisLabel: { color: '#94a3b8', fontSize: 11, formatter: (v) => formatViews(v) },
        },
        yAxis: {
          type: 'category',
          data: top8.map((d) => d.tname),
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: '#334155', fontSize: 12.5, fontWeight: 500 },
        },
        series: [
          {
            type: 'bar',
            barWidth: 18,
            data: top8.map((d) => d.avg_view),
            itemStyle: {
              borderRadius: [0, 6, 6, 0],
              color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
                { offset: 0, color: '#818cf8' },
                { offset: 1, color: '#4f6ef7' },
              ]),
            },
            label: {
              show: true,
              position: 'right',
              color: '#475569',
              fontSize: 11.5,
              formatter: (p) => formatViews(p.value),
            },
          },
        ],
      },
      true
    )
  } else {
    const top8 = raw.sort((a, b) => b.tri_rate - a.tri_rate).slice(0, 8).reverse()
    leftChart.setOption(
      {
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: (params) => {
            const p = params[0]
            return `${p.name}<br/>综合互动三连率：<b>${p.value}%</b>`
          },
        },
        grid: { left: 86, right: 56, top: 14, bottom: 26 },
        xAxis: {
          type: 'value',
          splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
          axisLabel: { color: '#94a3b8', fontSize: 11, formatter: '{value}%' },
        },
        yAxis: {
          type: 'category',
          data: top8.map((d) => d.tname),
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: '#334155', fontSize: 12.5, fontWeight: 500 },
        },
        series: [
          {
            type: 'bar',
            barWidth: 18,
            data: top8.map((d) => d.tri_rate),
            itemStyle: {
              borderRadius: [0, 6, 6, 0],
              color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
                { offset: 0, color: '#fda4af' },
                { offset: 1, color: '#fb7299' },
              ]),
            },
            label: {
              show: true,
              position: 'right',
              color: '#475569',
              fontSize: 11.5,
              formatter: '{c}%',
            },
          },
        ],
      },
      true
    )
  }
}

function renderRightChart() {
  rightChart = ensureChart(rightChartRef.value, rightChart)
  if (!rightChart) return

  if (rightTab.value === 'hour') {
    const hrs = dashData.value.hourly_stats || []
    rightChart.setOption(
      {
        tooltip: {
          trigger: 'axis',
          formatter: (params) => {
            const p = params[0]
            return `${p.name} 发布<br/>投稿数：<b>${p.value} 条</b>`
          },
        },
        grid: { left: 46, right: 20, top: 20, bottom: 32 },
        xAxis: {
          type: 'category',
          data: hrs.map((d) => d.label),
          axisLine: { lineStyle: { color: '#e2e8f0' } },
          axisLabel: { color: '#64748b', fontSize: 11, interval: 2 },
        },
        yAxis: {
          type: 'value',
          splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
          axisLabel: { color: '#94a3b8', fontSize: 11 },
        },
        series: [
          {
            name: '发布视频数',
            type: 'line',
            smooth: true,
            symbol: 'circle',
            symbolSize: 6,
            data: hrs.map((d) => d.count),
            lineStyle: { color: '#4f6ef7', width: 2.5 },
            itemStyle: { color: '#4f6ef7' },
            areaStyle: {
              color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: 'rgba(79, 110, 247, 0.24)' },
                { offset: 1, color: 'rgba(79, 110, 247, 0.01)' },
              ]),
            },
          },
        ],
      },
      true
    )
  } else {
    const durs = dashData.value.duration_stats || []
    rightChart.setOption(
      {
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: (params) => {
            const p = params[0]
            const row = durs[p.dataIndex] || {}
            return `${p.name}<br/>平均播放量：<b>${formatViews(p.value)}</b><br/>视频数：${row.count || 0} 条`
          },
        },
        grid: { left: 56, right: 20, top: 24, bottom: 32 },
        xAxis: {
          type: 'category',
          data: durs.map((d) => d.bucket),
          axisLine: { lineStyle: { color: '#e2e8f0' } },
          axisLabel: { color: '#475569', fontSize: 12 },
        },
        yAxis: {
          type: 'value',
          splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
          axisLabel: { color: '#94a3b8', fontSize: 11, formatter: (v) => formatViews(v) },
        },
        series: [
          {
            name: '平均播放量',
            type: 'bar',
            barWidth: 28,
            data: durs.map((d) => d.avg_view),
            itemStyle: {
              borderRadius: [6, 6, 0, 0],
              color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: '#10b981' },
                { offset: 1, color: '#6ee7b7' },
              ]),
            },
            label: {
              show: true,
              position: 'top',
              color: '#475569',
              fontSize: 11,
              formatter: (p) => formatViews(p.value),
            },
          },
        ],
      },
      true
    )
  }
}

function renderKwChart() {
  kwChart = ensureChart(kwChartRef.value, kwChart)
  if (!kwChart) return
  const top8 = [...topKeywords.value].slice(0, 8).reverse()
  kwChart.setOption(
    {
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 76, right: 42, top: 8, bottom: 16 },
      xAxis: {
        type: 'value',
        splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
        axisLabel: { color: '#94a3b8', fontSize: 11 },
      },
      yAxis: {
        type: 'category',
        data: top8.map((d) => d.keyword || d.word),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: '#334155', fontSize: 12.5, fontWeight: 500 },
      },
      series: [
        {
          name: '出现频次',
          type: 'bar',
          barWidth: 14,
          data: top8.map((d) => d.count),
          itemStyle: { color: '#f59e0b', borderRadius: [0, 5, 5, 0] },
          label: { show: true, position: 'right', color: '#64748b', fontSize: 11.5 },
        },
      ],
    },
    true
  )
}

function switchLeftTab(tab) {
  leftTab.value = tab
  renderLeftChart()
}

function switchRightTab(tab) {
  rightTab.value = tab
  renderRightChart()
}

async function loadData() {
  loading.value = true
  try {
    const res = await getDashboard(selectedCategory.value, currentDatasetId.value)
    dashData.value = res || {}
    await nextTick()
    renderLeftChart()
    renderRightChart()
    renderKwChart()
  } finally {
    loading.value = false
  }
}

function handleResize() {
  if (leftChart) leftChart.resize()
  if (rightChart) rightChart.resize()
  if (kwChart) kwChart.resize()
}

watch(currentDatasetId, () => {
  selectedCategory.value = '全部'
  loadDashboard()
})

onMounted(() => {
  loadData()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (leftChart) leftChart.dispose()
  if (rightChart) rightChart.dispose()
  if (kwChart) kwChart.dispose()
  leftChart = rightChart = kwChart = null
})
</script>

<style scoped>
.dashboard-page {
  display: flex;
  flex-direction: column;
}

.section-gap {
  margin-bottom: 20px;
}

.top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  flex-wrap: wrap;
  gap: 12px;
}

.top-bar-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.top-bar-right {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
  flex-wrap: wrap;
}
.top-bar-right .el-button + .el-button { margin-left: 0; }

.filter-label {
  font-size: 13px;
  font-weight: 600;
  color: #475569;
}

.kpi-card {
  background: #ffffff;
  border: 1px solid #ebeef5;
  border-radius: 12px;
  padding: 20px 22px;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.03);
  height: 100%;
}

.kpi-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.kpi-label {
  font-size: 13px;
  font-weight: 500;
  color: #64748b;
}

.kpi-badge {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 17px;
}

.kpi-value {
  font-size: 26px;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.2;
  letter-spacing: -0.02em;
}

.kpi-sub {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 8px;
}

.card-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.card-title {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}

.card-desc {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
}

.chart-box {
  height: 310px;
  width: 100%;
}

.kw-cloud {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 8px 4px;
}

.kw-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: 999px;
  border: 1px solid transparent;
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.kw-pill:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 10px rgba(15, 23, 42, 0.08);
}

.kw-count {
  font-size: 11px;
  opacity: 0.72;
  font-weight: 500;
}

.kw-chart-box {
  height: 240px;
  width: 100%;
}
</style>
