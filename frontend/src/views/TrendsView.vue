<template>
  <div v-loading="loading">
    <el-card shadow="hover" class="mb16">
      <div class="sched-bar">
        <div class="sched-info">
          <span class="card-title">定时采集调度器（APScheduler）</span>
          <el-switch
            v-model="schedForm.enabled"
            active-text="已开启定时追踪"
            inactive-text="已暂停"
            class="ml12"
          />
          <el-select v-model="schedForm.interval_minutes" size="small" style="width: 130px" class="ml12">
            <el-option label="每 30 分钟" :value="30" />
            <el-option label="每 60 分钟" :value="60" />
            <el-option label="每 180 分钟" :value="180" />
          </el-select>
          <el-button size="small" type="primary" plain class="ml8" @click="saveScheduler">保存配置</el-button>
        </div>
        <div class="sched-actions">
          <el-button type="success" :loading="runningNow" @click="handleRunNow">
            {{ runningNow ? '正在抓取最新快照...' : '立即记录一次快照' }}
          </el-button>
        </div>
      </div>

      <el-row :gutter="14" class="mt14">
        <el-col :xs="12" :sm="6">
          <div class="mini-kpi"><span>累计快照记录</span><strong>{{ trends.total_snapshots || 0 }} 条</strong></div>
        </el-col>
        <el-col :xs="12" :sm="6">
          <div class="mini-kpi"><span>已追踪视频数</span><strong>{{ trends.tracked_videos || 0 }} 条</strong></div>
        </el-col>
        <el-col :xs="12" :sm="6">
          <div class="mini-kpi"><span>多点趋势视频</span><strong class="primary">{{ trends.multi_point_videos || 0 }} 条</strong></div>
        </el-col>
        <el-col :xs="12" :sm="6">
          <div class="mini-kpi"><span>最近采集时间</span><strong>{{ status.last_run_at || '-' }}</strong></div>
        </el-col>
      </el-row>
    </el-card>

    <el-row :gutter="16">
      <el-col :xs="24" :lg="13" class="mb16">
        <el-card shadow="hover">
          <template #header>
            <div class="card-head">
              <span class="card-title">热度增长黑马榜（点击任意行查看变化曲线）</span>
              <el-tag size="small" type="info">按播放增量排序</el-tag>
            </div>
          </template>
          <el-table
            :data="trends.rising_videos || []"
            stripe
            highlight-current-row
            size="small"
            style="cursor: pointer"
            @row-click="selectVideo"
          >
            <el-table-column label="视频标题" min-width="210">
              <template #default="{ row }">
                <div class="t-title">{{ row.title }}</div>
                <div class="t-sub">{{ row.tname }} · {{ row.points_count }}个快照点</div>
              </template>
            </el-table-column>
            <el-table-column label="最新播放" width="95" align="right">
              <template #default="{ row }">{{ formatViews(row.latest_view) }}</template>
            </el-table-column>
            <el-table-column label="播放增量" width="105" align="right">
              <template #default="{ row }">
                <el-tag :type="row.view_delta > 0 ? 'danger' : 'info'" size="small">
                  +{{ formatViews(row.view_delta) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="点赞增量" width="95" align="right">
              <template #default="{ row }">+{{ formatViews(row.like_delta) }}</template>
            </el-table-column>
            <el-table-column label="联动" width="88" align="center">
              <template #default="{ row }">
                <div @click.stop>
                  <el-button link type="primary" size="small" @click.stop="emit('open-competitor', row.bvid)">
                    雷达拆解
                  </el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>

      <el-col :xs="24" :lg="11">
        <el-card shadow="hover">
          <template #header>
            <span class="card-title">
              {{ selectedSeries ? '热度变化曲线：' + selectedSeries.title.slice(0, 20) : '单视频热度变化趋势图' }}
            </span>
          </template>
            <div class="trend-note">提示：左轴为播放量（蓝线），右轴为点赞数（绿线），采用独立刻度避免双曲线重叠；开启定时采集或多次增量采集后趋势更清晰。</div>
          <div v-if="selectedSeries" ref="trendChartRef" class="trend-chart"></div>
          <el-empty v-else description="点击左侧任意视频查看播放量与点赞数变化曲线" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { getSchedulerStatus, getTrends, getVideoTrendSeries, runSchedulerNow, updateSchedulerConfig } from '../api'

const emit = defineEmits(['data-updated', 'open-competitor'])

const loading = ref(false)
const runningNow = ref(false)
const status = ref({})
const trends = ref({ rising_videos: [] })
const selectedSeries = ref(null)
const trendChartRef = ref(null)
let trendChart = null

const schedForm = reactive({
  enabled: false,
  interval_minutes: 60,
})

function formatViews(v) {
  if (!v) return '0'
  return Math.abs(v) >= 10000 ? (v / 10000).toFixed(1) + '万' : String(v)
}

async function loadAll() {
  loading.value = true
  try {
    const [st, tr] = await Promise.all([getSchedulerStatus(), getTrends(15)])
    status.value = st
    schedForm.enabled = !!st.enabled
    schedForm.interval_minutes = st.interval_minutes || 60
    trends.value = tr
    if (tr.rising_videos?.length) {
      await selectVideo(tr.rising_videos[0])
    }
  } finally {
    loading.value = false
  }
}

async function saveScheduler() {
  const st = await updateSchedulerConfig({ ...schedForm })
  status.value = st
  ElMessage.success(st.enabled ? '定时采集已开启（下次执行：' + st.next_run_time + '）' : '定时采集已暂停')
}

async function handleRunNow() {
  runningNow.value = true
  try {
    const res = await runSchedulerNow()
    ElMessage.success('快照采集完成：新增视频 ' + res.newly_added + ' 条，写入快照 ' + res.snapshots_recorded + ' 条')
    emit('data-updated')
    await loadAll()
  } catch {
    ElMessage.error('快照采集失败，请稍后重试')
  } finally {
    runningNow.value = false
  }
}

async function selectVideo(row) {
  selectedSeries.value = await getVideoTrendSeries(row.bvid)
  await nextTick()
  renderTrendChart()
}

function renderTrendChart() {
  if (!trendChartRef.value || !selectedSeries.value) return
  if (!trendChart) {
    trendChart = echarts.init(trendChartRef.value)
  }
  const pts = selectedSeries.value.points || []
  trendChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['播放量', '点赞数'], bottom: 0 },
    grid: { left: 68, right: 64, top: 34, bottom: 56 },
    xAxis: {
      type: 'category',
      data: pts.map((p) => p.snapshot_at.slice(5, 16)),
      axisLabel: { rotate: 20, fontSize: 11 },
    },
    yAxis: [
      {
        type: 'value',
        name: '播放量',
        scale: true,
        splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } }, axisLabel: { color: '#94a3b8', formatter: (v) => (v >= 10000 ? (v / 10000).toFixed(1) + '万' : v) },
      },
      {
        type: 'value',
        name: '点赞数',
        scale: true,
        splitLine: { show: false },
        axisLabel: { formatter: (v) => (v >= 10000 ? (v / 10000).toFixed(1) + '万' : v) },
      },
    ],
    series: [
      {
        name: '播放量',
        type: 'line',
        smooth: true,
        data: pts.map((p) => p.view),
        itemStyle: { color: '#4f6ef7' },
        areaStyle: { color: 'rgba(79, 110, 247, 0.14)' },
      },
      {
        name: '点赞数',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: pts.map((p) => p.like),
        itemStyle: { color: '#10b981' },
      },
    ],
  })
}

function handleResize() {
  if (trendChart) trendChart.resize()
}

onMounted(() => {
  loadAll()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (trendChart) {
    trendChart.dispose()
    trendChart = null
  }
})
</script>

<style scoped>
.mb16 { margin-bottom: 16px; }
.mt14 { margin-top: 14px; }
.ml12 { margin-left: 12px; }
.ml8 { margin-left: 8px; }
.card-title { font-weight: 600; color: #1e293b; }
.sched-bar, .card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.sched-info {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.mini-kpi {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 14px;
}
.mini-kpi span { display: block; font-size: 12px; color: #64748b; margin-bottom: 4px; }
.mini-kpi strong { font-size: 18px; color: #0f172a; }
.mini-kpi strong.primary { color: #4f6ef7; }
.t-title { font-weight: 500; color: #0f172a; }
.t-sub { font-size: 12px; color: #94a3b8; }
.trend-note { font-size: 12px; color: #64748b; margin-bottom: 10px; line-height: 1.5; }
.trend-chart { min-height: 380px; height: calc(100vh - 380px); width: 100%; }
</style>
