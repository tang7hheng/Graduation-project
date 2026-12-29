<template>
  <div class="competitor-page">
    <!-- 顶部输入栏 -->
    <el-card shadow="never" class="studio-card">
      <div class="input-row">
        <el-input
          v-model="bvidInput"
          placeholder="输入任意 B站 BV 号或完整视频链接（如 BV1MN4y177PB）"
          clearable
          @keyup.enter="handleAnalyze"
        >
          <template #prefix>
            <el-icon><Aim /></el-icon>
          </template>
        </el-input>

        <el-select
          v-model="quickPick"
          placeholder="快速选择样本库视频"
          style="width: 240px"
          @change="handleQuickPick"
        >
          <el-option
            v-for="v in sampleVideos"
            :key="v.bvid"
            :label="(v.title || v.bvid).slice(0, 22) + ((v.title || '').length > 22 ? '...' : '')"
            :value="v.bvid"
          />
        </el-select>

        <el-checkbox v-model="forceRefresh">实时拉取</el-checkbox>

        <el-button type="primary" :loading="loading" @click="handleAnalyze">
          开始拆解
        </el-button>
      </div>
    </el-card>

    <!-- 明确的错误提示卡片（不再空白失败） -->
    <el-alert
      v-if="errorMsg && !loading"
      :title="errorMsg"
      type="error"
      show-icon
      :closable="false"
      class="error-banner"
    >
      <template #default>
        <div class="error-actions">
          <span>支持直接输入 BV 号（如 BV1MN4y177PB）、B站完整视频 URL，或从右侧下拉框选择当前样本库视频。</span>
          <el-button
            v-if="sampleVideos.length"
            size="small"
            type="primary"
            plain
            @click="handleQuickPick(sampleVideos[0].bvid)"
          >
            拆解示例视频
          </el-button>
        </div>
      </template>
    </el-alert>

    <!-- 骨架屏加载态 -->
    <el-card v-if="loading" shadow="never" class="studio-card">
      <div class="loading-tip">正在计算视频五维雷达指标与同分区基准，请稍候...</div>
      <el-skeleton :rows="6" animated />
    </el-card>

    <template v-else-if="result">
      <!-- 视频概要卡 -->
      <el-card shadow="never" class="studio-card">
        <div class="video-header">
          <div class="video-meta">
            <div class="video-title-row">
              <a :href="result.video.url" target="_blank" rel="noopener" class="video-title">
                {{ result.video.title }}
              </a>
              <el-tag size="small" effect="plain" round>{{ result.video.tname }}</el-tag>
              <el-tag v-if="result.fetched_live" size="small" type="success" effect="light" round>实时拉取</el-tag>
            </div>
            <div class="video-sub">
              UP主：{{ result.video.author }} · {{ result.video.bvid }} · 时长 {{ formatDur(result.video.duration) }} · 发布于 {{ result.video.pub_datetime }}
            </div>
            <div class="kw-row" v-if="videoKeywords.length">
              <el-tag
                v-for="kw in videoKeywords.slice(0, 5)"
                :key="kw"
                size="small"
                effect="plain"
                type="info"
                round
              >
                {{ kw }}
              </el-tag>
            </div>
          </div>

          <div class="action-btns">
            <el-button type="primary" plain @click="openAiReview">
              <el-icon><ChatDotRound /></el-icon>
              AI 深度复盘
            </el-button>
            <el-button @click="saveToDraft">
              <el-icon><Notebook /></el-icon>
              存入草稿本
            </el-button>
          </div>
        </div>
      </el-card>

      <!-- 核心 2 列 Hero：左五维雷达图 + 右精简 4 指标与优劣势 -->
      <el-row :gutter="20">
        <el-col :xs="24" :lg="11">
          <el-card shadow="never" class="studio-card hero-card">
            <template #header>
              <div class="card-head">
                <span class="card-title">五维雷达对标</span>
                <span class="card-sub">基准：{{ result.baseline_label || result.benchmark_scope }}</span>
              </div>
            </template>
            <div ref="radarRef" class="radar-box"></div>
          </el-card>
        </el-col>

        <el-col :xs="24" :lg="13">
          <el-card shadow="never" class="studio-card hero-card">
            <template #header>
              <div class="card-head">
                <span class="card-title">核心指标与优劣势诊断</span>
                <span class="card-sub">与同分区均值对比</span>
              </div>
            </template>

            <div class="metric-grid">
              <div v-for="m in topFourMetrics" :key="m.label" class="metric-tile">
                <div class="tile-label">{{ m.label }}</div>
                <div class="tile-val">{{ m.val }}</div>
                <div class="tile-base">基准 {{ m.base }}</div>
              </div>
            </div>

            <div class="diag-grid">
              <div class="diag-box diag-good">
                <div class="diag-title">可借鉴优势</div>
                <ul class="diag-list">
                  <li v-for="(s, idx) in result.strengths" :key="idx">{{ s }}</li>
                </ul>
              </div>
              <div class="diag-box diag-warn">
                <div class="diag-title">差异化超越点</div>
                <ul class="diag-list">
                  <li v-for="(w, idx) in result.weaknesses" :key="idx">{{ w }}</li>
                </ul>
              </div>
            </div>
          </el-card>
        </el-col>
      </el-row>

      <!-- 底部 Tab 卡片：观众热评情感分析（独立异步加载） / 相似爆款参考 -->
      <el-card shadow="never" class="studio-card">
        <template #header>
          <div class="card-head">
            <div class="pill-tabs">
              <button
                type="button"
                class="pill-tab"
                :class="{ active: bottomTab === 'sentiment' }"
                @click="switchBottomTab('sentiment')"
              >
                观众热评情感分析（SnowNLP）
              </button>
              <button
                type="button"
                class="pill-tab"
                :class="{ active: bottomTab === 'similar' }"
                @click="switchBottomTab('similar')"
              >
                相似爆款参考（{{ (result.similar_videos || []).length }}）
              </button>
            </div>

            <div v-if="bottomTab === 'sentiment' && commentsLoading" class="sent-badges">
              <el-tag type="info" effect="plain" round>热评异步分析中...</el-tag>
            </div>
            <div v-else-if="bottomTab === 'sentiment' && sentiment?.available" class="sent-badges">
              <el-tag type="success" effect="light" round>综合口碑 {{ sentiment.avg_score }} / 100</el-tag>
              <el-tag type="info" effect="plain" round>已分析 {{ sentiment.total_analyzed }} 条热评</el-tag>
            </div>
          </div>
        </template>

        <!-- Tab 1: 热评情感分析（独立加载态，不阻塞雷达图） -->
        <div v-if="bottomTab === 'sentiment'">
          <div v-if="commentsLoading" style="padding: 12px 0">
            <div class="loading-tip">正在异步拉取前 50 条公开热评并执行 SnowNLP 情感分析...</div>
            <el-skeleton :rows="4" animated />
          </div>
          <el-row v-else-if="sentiment?.available" :gutter="24" align="middle">
            <el-col :xs="24" :md="9">
              <div ref="sentimentRef" class="sentiment-box"></div>
            </el-col>
            <el-col :xs="24" :md="15">
              <div v-if="sentiment.keywords?.length" class="sent-kw-box">
                <span class="kw-label">观众热议词：</span>
                <el-tag
                  v-for="w in sentiment.keywords"
                  :key="w"
                  size="small"
                  effect="plain"
                  round
                >
                  {{ w }}
                </el-tag>
              </div>
              <div class="comment-list">
                <div v-for="(c, idx) in sentiment.sample_comments" :key="idx" class="comment-item">
                  <div class="comment-top">
                    <span class="comment-user">{{ c.uname }}</span>
                    <div class="comment-right">
                      <span class="comment-like">赞 {{ c.like }}</span>
                      <el-tag
                        size="small"
                        round
                        :type="c.sentiment_type === 'positive' ? 'success' : c.sentiment_type === 'negative' ? 'danger' : 'warning'"
                      >
                        {{ c.sentiment_label }}
                      </el-tag>
                    </div>
                  </div>
                  <div class="comment-body">{{ c.message }}</div>
                </div>
              </div>
            </el-col>
          </el-row>
          <div v-else class="empty-comment-wrap">
            <el-empty :description="sentiment?.message || '暂未获取到公开热评数据（不影响上方五维雷达分析）'" :image-size="64">
              <el-button size="small" plain @click="retryComments">重试加载热评</el-button>
            </el-empty>
          </div>
        </div>

        <!-- Tab 2: 相似爆款参考 -->
        <div v-else>
          <el-table :data="result.similar_videos || []" style="width: 100%">
            <el-table-column label="参考视频" min-width="300">
              <template #default="{ row }">
                <a :href="row.url" target="_blank" rel="noopener" class="sim-link">{{ row.title }}</a>
                <div class="sim-sub">{{ row.author }} · {{ row.tname }}</div>
              </template>
            </el-table-column>
            <el-table-column label="播放量" width="120" align="right">
              <template #default="{ row }">
                <strong>{{ formatViews(row.view) }}</strong>
              </template>
            </el-table-column>
            <el-table-column label="匹配类型" width="150" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.match_type === '同分区高热参考' || row.match_type === 'fallback'" type="info" effect="plain" size="small" round>
                  同分区高热参考
                </el-tag>
                <el-tag v-else type="primary" effect="light" size="small" round>
                  相似度 {{ ((row.similarity || 0) * 100).toFixed(0) }}%
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { analyzeCompetitor, createDraft, getCompetitorComments, getVideos } from '../api'
import { currentDatasetId } from '../stores/dataset'

const props = defineProps({
  initialBvid: { type: String, default: '' },
  triggerBvid: { type: Number, default: 0 },
})
const emit = defineEmits(['open-ai-review', 'data-updated'])

const bvidInput = ref('')
const quickPick = ref('')
const forceRefresh = ref(false)
const loading = ref(false)
const errorMsg = ref('')
const sampleVideos = ref([])
const result = ref(null)
const bottomTab = ref('sentiment')

const sentiment = ref(null)
const commentsLoading = ref(false)
let analysisSeq = 0

const radarRef = ref(null)
const sentimentRef = ref(null)
let radarChart = null
let sentimentChart = null
let resizeObserver = null

const videoKeywords = computed(() => {
  if (!result.value) return []
  return result.value.keywords || result.value.video?.keywords_list || []
})

const topFourMetrics = computed(() => {
  if (!result.value) return []
  const r = result.value.raw_metrics
  const a = result.value.avg_metrics
  return [
    { label: '播放规模', val: formatViews(r.view), base: formatViews(a.view) },
    { label: '点赞率', val: r.like_rate + '%', base: a.like_rate + '%' },
    { label: '收藏率', val: r.favorite_rate + '%', base: a.favorite_rate + '%' },
    {
      label: '综合三连率',
      val: (r.like_rate + r.coin_rate + r.favorite_rate).toFixed(2) + '%',
      base: (a.like_rate + a.coin_rate + a.favorite_rate).toFixed(2) + '%',
    },
  ]
})

function formatViews(v) {
  return v >= 10000 ? (v / 10000).toFixed(1) + '万' : String(v || 0)
}
function formatDur(sec) {
  const m = Math.floor((sec || 0) / 60)
  const s = (sec || 0) % 60
  return m > 0 ? m + '分' + s + '秒' : s + '秒'
}

function disconnectObserver() {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
}

function observeCharts() {
  disconnectObserver()
  if (typeof ResizeObserver === 'undefined') return
  resizeObserver = new ResizeObserver(() => {
    if (radarChart) radarChart.resize()
    if (sentimentChart) sentimentChart.resize()
  })
  if (radarRef.value) resizeObserver.observe(radarRef.value)
  if (sentimentRef.value) resizeObserver.observe(sentimentRef.value)
}

function disposeCharts() {
  disconnectObserver()
  if (radarChart) {
    radarChart.dispose()
    radarChart = null
  }
  if (sentimentChart) {
    sentimentChart.dispose()
    sentimentChart = null
  }
}

async function loadSamples(autoAnalyzeIfEmpty = true) {
  try {
    const res = await getVideos({
      page: 1,
      page_size: 12,
      sort_by: 'view',
      order: 'desc',
      dataset_id: currentDatasetId.value,
    })
    sampleVideos.value = res.items || []
    if (autoAnalyzeIfEmpty && sampleVideos.value.length && !bvidInput.value) {
      bvidInput.value = sampleVideos.value[0].bvid
      await handleAnalyze()
    }
  } catch (err) {
    console.error(err)
  }
}

function handleQuickPick(bvid) {
  if (!bvid) return
  bvidInput.value = bvid
  handleAnalyze()
}

async function switchBottomTab(tab) {
  bottomTab.value = tab
  if (tab === 'sentiment' && sentiment.value?.available) {
    await nextTick()
    requestAnimationFrame(() => {
      renderSentiment()
      observeCharts()
    })
  }
}

async function loadCommentsAsync(bvid, aid, seq) {
  commentsLoading.value = true
  sentiment.value = null
  try {
    const res = await getCompetitorComments({ bvid, aid, max_count: 50 })
    if (seq !== analysisSeq) return
    sentiment.value = res
  } catch (err) {
    if (seq !== analysisSeq) return
    sentiment.value = {
      available: false,
      message: '热评接口响应超时或暂受限流，不影响上方五维雷达分析。',
    }
  } finally {
    if (seq !== analysisSeq) return
    commentsLoading.value = false
    if (bottomTab.value === 'sentiment' && sentiment.value?.available) {
      await nextTick()
      requestAnimationFrame(() => {
        renderSentiment()
        observeCharts()
      })
    }
  }
}

function retryComments() {
  if (!result.value?.video) return
  loadCommentsAsync(result.value.video.bvid, result.value.video.aid, analysisSeq)
}

async function handleAnalyze() {
  const raw = bvidInput.value.trim()
  if (!raw) {
    ElMessage.warning('请输入 BV 号或完整 B站链接')
    return
  }
  const seq = ++analysisSeq
  disposeCharts()
  errorMsg.value = ''
  result.value = null
  sentiment.value = null
  commentsLoading.value = false
  loading.value = true

  try {
    const data = await analyzeCompetitor(raw, forceRefresh.value, currentDatasetId.value)
    if (seq !== analysisSeq) return
    result.value = data
    if (data.fetched_live) {
      emit('data-updated')
    }
    // 异步并行加载热评情感，绝不阻塞雷达图
    loadCommentsAsync(data.video.bvid, data.video.aid, seq)
  } catch (err) {
    if (seq !== analysisSeq) return
    const detail =
      err?.response?.data?.detail ||
      (err?.code === 'ECONNABORTED' ? '请求超时，请稍后重试。' : '拆解失败，请检查 BV 号是否正确或后端服务状态。')
    errorMsg.value = detail
    ElMessage.error(detail)
  } finally {
    if (seq !== analysisSeq) return
    loading.value = false
    if (result.value) {
      await nextTick()
      requestAnimationFrame(() => {
        renderRadar()
        observeCharts()
      })
    }
  }
}

function renderRadar() {
  if (!radarRef.value || !result.value) return
  if (radarChart) radarChart.dispose()
  radarChart = echarts.init(radarRef.value)
  radarChart.setOption({
    tooltip: {},
    legend: { data: ['当前视频', '同分区均值'], bottom: 0, textStyle: { color: '#64748b' } },
    radar: {
      indicator: result.value.radar_indicators,
      radius: '64%',
      splitNumber: 4,
      axisName: { color: '#475569', fontSize: 12 },
      splitLine: { lineStyle: { color: '#e2e8f0' } },
      splitArea: { areaStyle: { color: ['#ffffff', '#f8fafc'] } },
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            value: result.value.video_radar,
            name: '当前视频',
            areaStyle: { color: 'rgba(79, 110, 247, 0.22)' },
            lineStyle: { color: '#4f6ef7', width: 2 },
            itemStyle: { color: '#4f6ef7' },
          },
          {
            value: result.value.avg_radar,
            name: '同分区均值',
            areaStyle: { color: 'rgba(16, 185, 129, 0.14)' },
            lineStyle: { color: '#10b981', type: 'dashed', width: 2 },
            itemStyle: { color: '#10b981' },
          },
        ],
      },
    ],
  })
}

function renderSentiment() {
  const s = sentiment.value
  if (!sentimentRef.value || !s || !s.available) return
  if (sentimentChart) sentimentChart.dispose()
  sentimentChart = echarts.init(sentimentRef.value)
  sentimentChart.setOption({
    tooltip: { trigger: 'item', formatter: '{b}: {c} 条 ({d}%)' },
    legend: { bottom: 0, textStyle: { color: '#64748b' } },
    color: ['#10b981', '#f59e0b', '#fb7299'],
    series: [
      {
        name: '热评情感',
        type: 'pie',
        radius: ['48%', '72%'],
        center: ['50%', '44%'],
        itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
        label: { formatter: '{b}\n{d}%', fontSize: 12, color: '#475569' },
        data: [
          { name: '正面好评', value: s.positive_count },
          { name: '中性客观', value: s.neutral_count },
          { name: '负面吐槽', value: s.negative_count },
        ],
      },
    ],
  })
}

function openAiReview() {
  if (!result.value) return
  emit('open-ai-review', {
    bvid: result.value.video.bvid,
    tname: result.value.video.tname,
    title: result.value.video.title,
    autoPrompt: `请结合视频《${result.value.video.title}》（${result.value.video.bvid}）的五维雷达指标，帮我生成一份深度竞品复盘报告，并给出 3 个差异化超越选题与标题建议。`,
  })
}

async function saveToDraft() {
  if (!result.value) return
  try {
    await createDraft({
      title: '【对标拆解】' + result.value.video.title.slice(0, 28),
      tname: result.value.video.tname,
      planned_duration: result.value.video.duration || 300,
      planned_pub_hour: result.value.video.pub_hour ?? 19,
      predicted_prob: 0.65,
      reference_bvid: result.value.video.bvid,
      reference_title: result.value.video.title,
      ai_notes: '优势参考：' + (result.value.strengths || []).join('；') + '。超越切入点：' + (result.value.weaknesses || []).join('；'),
    })
    ElMessage.success('已存入「创作者选题草稿本」！')
  } catch {
    ElMessage.error('保存草稿失败')
  }
}

function handleResize() {
  if (radarChart) radarChart.resize()
  if (sentimentChart) sentimentChart.resize()
}

watch(currentDatasetId, async () => {
  quickPick.value = ''
  await loadSamples(false)
  if (bvidInput.value) {
    await handleAnalyze()
  }
})

function analyze(bvid) {
  if (!bvid) return
  bvidInput.value = bvid
  quickPick.value = ''
  bottomTab.value = 'sentiment'
  return handleAnalyze()
}

watch(
  () => [props.triggerBvid, props.initialBvid],
  () => {
    if (props.initialBvid) analyze(props.initialBvid)
  }
)

onMounted(() => {
  if (props.initialBvid) {
    analyze(props.initialBvid)
    loadSamples(false)
  } else {
    loadSamples(true)
  }
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  disposeCharts()
})
</script>

<style scoped>
.competitor-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.input-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.input-row :deep(.el-input) {
  flex: 1;
  min-width: 240px;
}

.loading-tip {
  font-size: 13px;
  color: #64748b;
  margin-bottom: 14px;
}

.video-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}

.video-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}

.video-title {
  font-size: 16.5px;
  font-weight: 700;
  color: #0f172a;
  text-decoration: none;
}

.video-title:hover {
  color: #4f6ef7;
}

.video-sub {
  font-size: 12.5px;
  color: #64748b;
  margin-bottom: 8px;
}

.kw-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.action-btns {
  display: flex;
  gap: 10px;
  flex-shrink: 0;
}

.hero-card {
  height: 100%;
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.card-title {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}

.card-sub {
  font-size: 12px;
  color: #94a3b8;
}

.radar-box {
  height: 330px;
  width: 100%;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
  margin-bottom: 18px;
}

.metric-tile {
  background: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 10px;
  padding: 14px 16px;
}

.tile-label {
  font-size: 12px;
  color: #64748b;
}

.tile-val {
  font-size: 22px;
  font-weight: 700;
  color: #0f172a;
  margin: 4px 0 2px;
}

.tile-base {
  font-size: 12px;
  color: #94a3b8;
}

.diag-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}

.diag-box {
  border-radius: 10px;
  padding: 12px 14px;
}

.diag-good {
  background: #f0fdf4;
  border: 1px solid #dcfce7;
}

.diag-warn {
  background: #fffbeb;
  border: 1px solid #fef3c7;
}

.diag-title {
  font-size: 13px;
  font-weight: 700;
  margin-bottom: 6px;
  color: #1e293b;
}

.diag-list {
  margin: 0;
  padding-left: 16px;
  font-size: 12.5px;
  line-height: 1.7;
  color: #475569;
}

.sent-badges {
  display: flex;
  gap: 8px;
}

.sentiment-box {
  height: 250px;
  width: 100%;
}

.sent-kw-box {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 12px;
}

.kw-label {
  font-size: 12.5px;
  font-weight: 600;
  color: #475569;
}

.comment-list {
  max-height: 240px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.comment-item {
  background: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 8px;
  padding: 10px 12px;
}

.comment-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}

.comment-user {
  font-size: 12.5px;
  font-weight: 600;
  color: #334155;
}

.comment-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.comment-like {
  font-size: 12px;
  color: #94a3b8;
}

.comment-body {
  font-size: 13px;
  color: #1e293b;
  line-height: 1.5;
}

.sim-link {
  color: #1e293b;
  font-weight: 600;
  text-decoration: none;
}

.sim-link:hover {
  color: #4f6ef7;
}

.sim-sub {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
}

.error-banner {
  border-radius: 10px;
}

.error-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 6px;
  flex-wrap: wrap;
}

.empty-comment-wrap {
  padding: 8px 0;
}
</style>
