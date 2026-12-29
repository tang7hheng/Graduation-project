<template>
  <div class="predict-page" v-loading="loading">
    <el-row :gutter="20">
      <!-- 左侧：爆款潜力自测表单 + 预测结果 -->
      <el-col :xs="24" :lg="11">
        <el-card shadow="never" class="studio-card">
          <template #header>
            <div class="card-head">
              <div>
                <div class="card-title">爆款潜力自测</div>
                <div class="card-desc">输入发布前参数，双模型实时评估高热度概率</div>
              </div>
              <el-tag v-if="metrics" size="small" effect="plain" round>
                高热阈值 {{ formatViews(metrics.threshold_view) }}
              </el-tag>
            </div>
          </template>

          <el-form :model="form" label-position="top">
            <el-form-item label="拟定视频标题">
              <el-input v-model="form.title" placeholder="例如：【实测】2026年最值得买的笔记本推荐！" />
            </el-form-item>

            <el-row :gutter="14">
              <el-col :span="12">
                <el-form-item label="目标分区">
                  <el-select v-model="form.tname" filterable style="width: 100%">
                    <el-option v-for="c in categories" :key="c.tname" :label="c.tname" :value="c.tname" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="计划发布时段（小时）">
                  <el-input-number v-model="form.pub_hour" :min="0" :max="23" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>

            <el-form-item label="预计视频时长（秒）">
              <el-slider v-model="form.duration" :min="30" :max="1800" :step="30" show-input />
            </el-form-item>

            <el-form-item label="视频简介（可选）">
              <el-input v-model="form.desc" type="textarea" :rows="2" placeholder="简述核心内容或卖点..." />
            </el-form-item>

            <el-button type="primary" :loading="predicting" style="width: 100%" size="large" @click="handlePredict">
              立即评估爆款潜力
            </el-button>
          </el-form>

          <!-- 预测结果区 -->
          <div v-if="prediction" class="result-panel">
            <div class="result-top">
              <div>
                <div class="result-label">综合高热度概率</div>
                <div class="result-prob">{{ pct(prediction.combined_prob) }}</div>
              </div>
              <el-tag :type="levelType" size="large" effect="light" round>
                {{ prediction.predicted_level }}
              </el-tag>
            </div>

            <div class="model-split">
              <span>逻辑回归：<strong>{{ pct(prediction.lr_prob) }}</strong></span>
              <span>随机森林：<strong>{{ pct(prediction.rf_prob) }}</strong></span>
            </div>

            <ul v-if="prediction.factors?.length" class="factor-list">
              <li v-for="(f, i) in prediction.factors" :key="i">{{ f }}</li>
            </ul>

            <el-button plain size="small" style="margin-top: 10px" @click="savePredictionToDraft">
              <el-icon><Notebook /></el-icon>
              将此选题存入草稿本
            </el-button>
          </div>
        </el-card>
      </el-col>

      <!-- 右侧：Tab 切换模型效果对比 / 特征重要性 Top 8 -->
      <el-col :xs="24" :lg="13">
        <el-card shadow="never" class="studio-card right-card">
          <template #header>
            <div class="card-head">
              <div>
                <div class="card-title">模型评估与核心因子</div>
                <div class="card-desc">基于 {{ metrics?.sample_count || 0 }} 条真实样本（80% 训练 / 20% 测试）</div>
              </div>
              <div class="pill-tabs">
                <button
                  type="button"
                  class="pill-tab"
                  :class="{ active: rightTab === 'compare' }"
                  @click="switchTab('compare')"
                >
                  模型效果对比
                </button>
                <button
                  type="button"
                  class="pill-tab"
                  :class="{ active: rightTab === 'importance' }"
                  @click="switchTab('importance')"
                >
                  影响热度 Top 8 特征
                </button>
              </div>
            </div>
          </template>

          <div v-if="metrics" class="summary-strip">
            <div class="strip-item">
              <span class="strip-label">逻辑回归准确率 / F1</span>
              <span class="strip-val">{{ pct(lr.accuracy) }} / {{ pct(lr.f1) }}</span>
            </div>
            <div class="strip-item">
              <span class="strip-label">随机森林准确率 / F1</span>
              <span class="strip-val accent">{{ pct(rf.accuracy) }} / {{ pct(rf.f1) }}</span>
            </div>
            <div class="strip-item">
              <span class="strip-label">随机森林 ROC-AUC</span>
              <span class="strip-val">{{ pct(rf.roc_auc) }}</span>
            </div>
          </div>

          <div ref="chartRef" class="chart-box"></div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { createDraft, getModelMetrics, predictVideo } from '../api'
import { currentDatasetId } from '../stores/dataset'

defineProps({
  categories: { type: Array, default: () => [] },
})

const loading = ref(false)
const predicting = ref(false)
const metrics = ref(null)
const prediction = ref(null)
const rightTab = ref('compare')

const chartRef = ref(null)
let chart = null

const form = reactive({
  title: '【实测】2026年最值得买的3款高性价比笔记本电脑推荐！',
  tname: '数码',
  duration: 420,
  pub_hour: 19,
  desc: '详细对比三款热门笔记本的性能、续航与屏幕素质，帮助大学生避坑选购。',
})

const lr = computed(() => metrics.value?.models?.logistic_regression || {})
const rf = computed(() => metrics.value?.models?.random_forest || {})
const levelType = computed(() => {
  const p = prediction.value?.combined_prob || 0
  if (p >= 0.6) return 'success'
  if (p >= 0.35) return 'warning'
  return 'info'
})

function pct(v) {
  return ((v || 0) * 100).toFixed(1) + '%'
}
function formatViews(v) {
  return v >= 10000 ? (v / 10000).toFixed(1) + '万' : String(v || 0)
}

async function loadMetrics() {
  loading.value = true
  try {
    metrics.value = await getModelMetrics(currentDatasetId.value)
    await nextTick()
    renderChart()
  } finally {
    loading.value = false
  }
}

function switchTab(tab) {
  rightTab.value = tab
  renderChart()
}

function renderChart() {
  if (!chartRef.value || !metrics.value) return
  if (!chart) {
    chart = echarts.init(chartRef.value)
  }

  if (rightTab.value === 'compare') {
    const keys = ['accuracy', 'precision', 'recall', 'f1', 'roc_auc']
    const labels = ['准确率', '精确率', '召回率', 'F1分数', 'ROC-AUC']
    chart.setOption(
      {
        tooltip: { trigger: 'axis' },
        legend: { data: ['逻辑回归', '随机森林'], bottom: 0, textStyle: { color: '#64748b' } },
        grid: { left: 48, right: 20, top: 24, bottom: 48 },
        xAxis: {
          type: 'category',
          data: labels,
          axisLine: { lineStyle: { color: '#e2e8f0' } },
          axisLabel: { color: '#475569', fontSize: 12 },
        },
        yAxis: {
          type: 'value',
          max: 100,
          splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
          axisLabel: { color: '#94a3b8', formatter: '{value}%' },
        },
        series: [
          {
            name: '逻辑回归',
            type: 'bar',
            barWidth: 22,
            data: keys.map((k) => Number(((lr.value[k] || 0) * 100).toFixed(1))),
            itemStyle: { color: '#93c5fd', borderRadius: [6, 6, 0, 0] },
          },
          {
            name: '随机森林',
            type: 'bar',
            barWidth: 22,
            data: keys.map((k) => Number(((rf.value[k] || 0) * 100).toFixed(1))),
            itemStyle: { color: '#4f6ef7', borderRadius: [6, 6, 0, 0] },
          },
        ],
      },
      true
    )
  } else {
    const imps = [...(metrics.value.feature_importances || [])].slice(0, 8).reverse()
    chart.setOption(
      {
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
        grid: { left: 132, right: 48, top: 16, bottom: 26 },
        xAxis: {
          type: 'value',
          splitLine: { lineStyle: { type: 'dashed', color: '#eef2f7' } },
          axisLabel: { color: '#94a3b8', formatter: '{value}%' },
        },
        yAxis: {
          type: 'category',
          data: imps.map((i) => i.name),
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: '#334155', fontSize: 12.5 },
        },
        series: [
          {
            name: '特征重要性',
            type: 'bar',
            barWidth: 18,
            data: imps.map((i) => Number((i.importance * 100).toFixed(1))),
            itemStyle: { color: '#10b981', borderRadius: [0, 6, 6, 0] },
            label: { show: true, position: 'right', color: '#475569', formatter: '{c}%' },
          },
        ],
      },
      true
    )
  }
}

async function handlePredict() {
  if (!form.title.trim()) {
    ElMessage.warning('请先输入拟定视频标题')
    return
  }
  predicting.value = true
  try {
    prediction.value = await predictVideo({ ...form, dataset_id: currentDatasetId.value })
  } finally {
    predicting.value = false
  }
}

async function savePredictionToDraft() {
  if (!prediction.value) return
  await createDraft({
    title: form.title,
    tname: form.tname,
    planned_duration: form.duration,
    planned_pub_hour: form.pub_hour,
    predicted_prob: prediction.value.combined_prob,
    ai_notes: '模型评级：' + prediction.value.predicted_level + '。' + (prediction.value.factors || []).join(' '),
    status: '待拍',
  })
  ElMessage.success('已将本次预测选题存入「创作者选题草稿本」！')
}

function handleResize() {
  if (chart) chart.resize()
}

watch(currentDatasetId, () => {
  prediction.value = null
  loadMetrics()
})

onMounted(() => {
  loadMetrics()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (chart) {
    chart.dispose()
    chart = null
  }
})
</script>

<style scoped>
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

.card-desc {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
}

.right-card {
  height: 100%;
}

.result-panel {
  margin-top: 20px;
  background: #f8faff;
  border: 1px solid #dbe4ff;
  border-radius: 10px;
  padding: 16px 18px;
}

.result-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.result-label {
  font-size: 12px;
  color: #64748b;
}

.result-prob {
  font-size: 28px;
  font-weight: 800;
  color: #4f6ef7;
  line-height: 1.2;
}

.model-split {
  display: flex;
  gap: 18px;
  font-size: 12.5px;
  color: #475569;
  margin-bottom: 8px;
}

.factor-list {
  margin: 0;
  padding-left: 16px;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.7;
}

.summary-strip {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 18px;
}

.strip-item {
  background: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 9px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.strip-label {
  font-size: 11.5px;
  color: #64748b;
}

.strip-val {
  font-size: 15px;
  font-weight: 700;
  color: #1e293b;
}

.strip-val.accent {
  color: #4f6ef7;
}

.chart-box {
  height: 360px;
  width: 100%;
}
</style>
