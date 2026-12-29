<template>
  <div class="videos-page">
    <!-- 顶部简洁工具栏 -->
    <el-card shadow="never" class="studio-card toolbar-card">
      <div class="toolbar-row">
        <div class="toolbar-filters">
          <el-input
            v-model="query.keyword"
            placeholder="搜索标题、UP主、关键词或 BV 号"
            clearable
            style="width: 245px"
            @keyup.enter="handleSearch"
            @clear="handleSearch"
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>

          <el-select
            v-model="query.tname"
            placeholder="全部分区"
            filterable
            style="width: 145px"
            @change="handleSearch"
          >
            <el-option label="全部分区" value="全部" />
            <el-option v-for="c in categories" :key="c.tname" :label="c.tname" :value="c.tname" />
          </el-select>

          <el-select v-model="query.sort_by" style="width: 132px" @change="handleSearch">
            <el-option label="按播放量" value="view" />
            <el-option label="按点赞率" value="like_rate" />
            <el-option label="按最新发布" value="pubdate" />
            <el-option label="按点赞数" value="like" />
          </el-select>

          <el-button @click="handleSearch">查询</el-button>
        </div>

        <div class="toolbar-actions">
          <el-button plain @click="openManager">
            <el-icon><FolderOpened /></el-icon>
            样本库管理 ({{ datasets.length }})
          </el-button>
          <el-button plain :loading="quickCrawling" @click="handleQuickCrawl">
            <el-icon><Refresh /></el-icon>
            刷新热门榜
          </el-button>
          <el-button type="primary" @click="drawerVisible = true">
            <el-icon><Download /></el-icon>
            自定义时间段采集
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- 实时采集进度横幅（仅在运行中或刚完成/限流/停止时展示） -->
    <transition name="el-fade-in">
      <div
        v-if="showBanner"
        class="progress-banner"
        :class="'banner-' + bannerTone"
      >
        <div class="banner-top">
          <div class="banner-title-group">
            <span class="status-dot" :class="{ pulsing: crawlStatus.running }"></span>
            <span class="banner-title">{{ bannerHeadline }}</span>
            <el-tag v-if="crawlStatus.target_dataset_name" size="small" type="primary" effect="light" round>
              目标库：{{ crawlStatus.target_dataset_name }}
            </el-tag>
            <el-tag size="small" effect="plain" round>
              {{ crawlStatus.speed_mode === 'safe' ? '稳健模式' : '标准模式' }}
            </el-tag>
            <el-tag v-if="crawlStatus.rate_limit_hits > 0" size="small" type="warning" effect="light" round>
              触发限流 {{ crawlStatus.rate_limit_hits }} 次
            </el-tag>
          </div>
          <div class="banner-right">
            <span class="banner-meta">
              已抓取 <strong>{{ crawlStatus.fetched_count }}</strong> / {{ crawlStatus.target_count }}
              · 新增 <strong>{{ crawlStatus.inserted_count }}</strong>
              <template v-if="crawlStatus.filtered_out_count > 0">
                · 已过滤无关 <strong>{{ crawlStatus.filtered_out_count }}</strong>
              </template>
              · 耗时 {{ formatElapsed(crawlStatus.elapsed_seconds) }}
            </span>
            <el-button
              v-if="crawlStatus.running"
              type="danger"
              size="small"
              :loading="stopping"
              @click="handleStopCrawl"
            >
              停止采集
            </el-button>
            <template v-else>
              <el-button link size="small" @click="bannerDismissed = true">
                关闭
              </el-button>
            </template>
          </div>
        </div>

        <el-progress
          :percentage="Math.min(100, Number(crawlStatus.percent || 0))"
          :status="progressStatus"
          :stroke-width="8"
          :show-text="true"
          class="banner-bar"
        />

        <div class="banner-detail">
          <span>{{ crawlStatus.status_detail || crawlStatus.message }}</span>
          <span v-if="crawlStatus.current_window" class="banner-win">
            窗口：{{ crawlStatus.current_window }}
          </span>
        </div>

        <div v-if="showCrawlActions" class="banner-actions">
          <el-button type="primary" size="small" @click="emit('open-dashboard-dataset', crawlTargetId)">
            去大屏看规律
          </el-button>
          <el-button type="primary" plain size="small" @click="emit('open-ai-dataset', crawlTargetId)">
            AI 一键诊断该库
          </el-button>
          <el-button size="small" @click="browseCrawledDataset">
            切换到该库浏览
          </el-button>
        </div>
      </div>
    </transition>

    <!-- 精简视频列表 -->
    <el-card shadow="never" class="studio-card">
      <template #header>
        <div class="table-head">
          <div class="table-title-wrap">
            <span class="table-title">{{ currentDataset.name }}</span>
            <el-tag v-if="currentDataset.is_default" size="small" type="info" effect="plain" round>
              默认总库
            </el-tag>
            <el-tag v-else-if="currentDataset.is_merged" size="small" type="warning" effect="light" round>
              全部样本库去重合并
            </el-tag>
            <el-tag v-else size="small" type="success" effect="light" round>
              独立样本库
            </el-tag>
          </div>
          <div class="table-head-right">
            <span class="table-count">共 {{ total.toLocaleString() }} 条</span>
            <el-button size="small" plain @click="exportDataset(currentDatasetId)">
              导出 CSV
            </el-button>
          </div>
        </div>
      </template>

      <el-table :data="items" v-loading="loading" style="width: 100%">
        <el-table-column label="视频标题" min-width="270">
          <template #default="{ row }">
            <div class="title-cell">
              <el-tooltip :content="row.title" placement="top" :show-after="400">
                <a :href="row.url" target="_blank" rel="noopener" class="video-link">
                  {{ row.title }}
                </a>
              </el-tooltip>
              <div class="video-sub">
                <span>{{ row.author || '未知UP主' }}</span>
                <span class="sub-dot">·</span>
                <span class="mono">{{ row.bvid }}</span>
                <span class="sub-dot">·</span>
                <span>{{ formatDur(row.duration) }}</span>
              </div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="分区" width="115">
          <template #default="{ row }">
            <span class="cat-pill">{{ row.tname || '其他' }}</span>
          </template>
        </el-table-column>

        <el-table-column label="播放与点赞率" width="125" align="right">
          <template #default="{ row }">
            <div class="metric-main">{{ formatViews(row.view) }}</div>
            <div class="metric-sub">赞 {{ ((row.like_rate || 0) * 100).toFixed(1) }}%</div>
          </template>
        </el-table-column>

        <el-table-column label="核心关键词" min-width="160">
          <template #default="{ row }">
            <div class="kw-cell">
              <el-tag
                v-for="kw in (row.keywords_list || []).slice(0, 2)"
                :key="kw"
                size="small"
                effect="plain"
                round
              >
                {{ kw }}
              </el-tag>
              <el-tooltip
                v-if="(row.keywords_list || []).length > 2"
                :content="(row.keywords_list || []).slice(2).join('、')"
                placement="top"
              >
                <span class="more-kw">+{{ row.keywords_list.length - 2 }}</span>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="发布日期" width="115" align="center">
          <template #default="{ row }">
            <span class="date-text">{{ (row.pub_datetime || '').slice(0, 10) || '-' }}</span>
          </template>
        </el-table-column>

        <el-table-column label="联动分析" width="178" align="center">
          <template #default="{ row }">
            <div class="row-links">
              <el-button link type="primary" size="small" @click.stop="emit('open-competitor', row.bvid)">拆解</el-button>
              <el-button link type="primary" size="small" @click.stop="emit('open-ai-video', row.bvid, { title: row.title, tname: row.tname })">AI 复盘</el-button>
              <el-button link type="primary" size="small" :disabled="!row.title" @click.stop="emit('open-recommend', row.title)">相似</el-button>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="操作" width="76" align="center">
          <template #default="{ row }">
            <a :href="row.url" target="_blank" rel="noopener" class="action-link">原视频</a>
          </template>
        </el-table-column>
      </el-table>

      <div class="pager-row">
        <el-pagination
          v-model:current-page="query.page"
          v-model:page-size="query.page_size"
          :total="total"
          :page-sizes="[12, 20, 40]"
          layout="total, sizes, prev, pager, next"
          background
          @current-change="loadVideos"
          @size-change="handleSearch"
        />
      </div>
    </el-card>

    <!-- 样本库管理抽屉 -->
    <el-drawer
      v-model="managerVisible"
      title="独立样本库管理"
      size="620px"
    >
      <div class="manager-wrap">
        <!-- 新建空样本库 -->
        <div class="create-ds-box">
          <div class="create-ds-title">新建独立样本库</div>
          <div class="create-ds-row">
            <el-input
              v-model="newDsForm.name"
              placeholder="输入样本库名称（如：12月数码评测专项）"
              clearable
              @keyup.enter="handleCreateDataset"
            />
            <el-button type="primary" :loading="creatingDs" @click="handleCreateDataset">
              新建
            </el-button>
          </div>
          <el-input
            v-model="newDsForm.description"
            placeholder="可选备注说明（如采集目的、时间范围等）"
            size="small"
            style="margin-top: 8px"
          />
        </div>

        <!-- 合并视图快捷卡 -->
        <div
          class="ds-card ds-merged-card"
          :class="{ active: currentDatasetId === 0 }"
        >
          <div class="ds-card-top">
            <div>
              <div class="ds-card-name">
                全部样本库合并视图
                <el-tag v-if="currentDatasetId === 0" size="small" type="primary" round>当前查看</el-tag>
              </div>
              <div class="ds-card-meta">
                自动按 BV 号去重合并所有样本库 · 共 {{ totalUniqueVideos }} 条不重复视频
              </div>
            </div>
            <div class="ds-card-actions">
              <el-button
                size="small"
                :type="currentDatasetId === 0 ? 'primary' : 'default'"
                plain
                @click="switchToDataset(0)"
              >
                切换查看
              </el-button>
              <el-button size="small" plain @click="exportDataset(0)">导出 CSV</el-button>
              <template v-if="totalUniqueVideos > 0">
                <el-button size="small" link type="primary" @click="openManagerLink('open-dashboard-dataset', 0)">大屏</el-button>
                <el-button size="small" link type="primary" @click="openManagerLink('open-ai-dataset', 0)">AI 诊断</el-button>
              </template>
            </div>
          </div>
        </div>

        <!-- 各独立样本库列表 -->
        <div class="ds-list">
          <div
            v-for="ds in datasets"
            :key="ds.id"
            class="ds-card"
            :class="{ active: currentDatasetId === ds.id }"
          >
            <div class="ds-card-top">
              <div class="ds-card-info">
                <div class="ds-card-name">
                  <span>{{ ds.name }}</span>
                  <el-tag v-if="ds.is_default" size="small" type="info" effect="plain" round>默认总库</el-tag>
                  <el-tag v-if="currentDatasetId === ds.id" size="small" type="primary" round>当前查看</el-tag>
                </div>
                <div v-if="ds.description" class="ds-card-desc">{{ ds.description }}</div>
                <div class="ds-card-meta">
                  <span><strong>{{ ds.video_count }}</strong> 条视频</span>
                  <span>·</span>
                  <span>{{ ds.categories_count }} 分区</span>
                  <span>·</span>
                  <span>均播 {{ formatViews(ds.avg_view) }}</span>
                  <span>·</span>
                  <span>{{ (ds.created_at || '').slice(0, 16) }}</span>
                </div>
              </div>
            </div>

            <div class="ds-card-actions-bar">
              <el-button
                size="small"
                type="primary"
                plain
                :disabled="currentDatasetId === ds.id"
                @click="switchToDataset(ds.id)"
              >
                切换查看
              </el-button>
              <el-button size="small" plain @click="exportDataset(ds.id)">
                导出 CSV
              </el-button>
              <template v-if="ds.video_count > 0">
                <el-button size="small" plain type="primary" @click="openManagerLink('open-dashboard-dataset', ds.id)">
                  大屏
                </el-button>
                <el-button size="small" plain type="primary" @click="openManagerLink('open-ai-dataset', ds.id)">
                  AI 诊断
                </el-button>
              </template>
              <el-button
                v-if="!ds.is_default"
                size="small"
                type="success"
                plain
                :disabled="ds.video_count === 0"
                @click="handleMergeToDefault(ds)"
              >
                合并入总库
              </el-button>
              <el-button size="small" plain @click="handleRenameDataset(ds)">
                重命名
              </el-button>
              <el-button
                size="small"
                type="danger"
                plain
                :disabled="ds.is_default"
                @click="handleDeleteDataset(ds)"
              >
                删除
              </el-button>
            </div>
          </div>
        </div>
      </div>
    </el-drawer>

    <!-- 自定义时间段采集抽屉 -->
    <el-drawer
      v-model="drawerVisible"
      title="自定义时间段批量采集"
      size="480px"
      destroy-on-close
    >
      <el-form label-position="top" class="drawer-form">
        <!-- 保存位置选择：默认独立保存不混入总库 -->
        <el-form-item label="样本保存位置">
          <el-radio-group v-model="crawlForm.save_mode" class="save-mode-group">
            <el-radio value="new_dataset" border>
              单独保存为新样本库（不混入总库）
            </el-radio>
            <el-radio value="existing_dataset" border>
              合并入已有样本库
            </el-radio>
          </el-radio-group>

          <el-input
            v-if="crawlForm.save_mode === 'new_dataset'"
            v-model="crawlForm.new_dataset_name"
            placeholder="新样本库名称（留空将自动按关键词与时间命名）"
            clearable
            style="margin-top: 10px"
          />
          <el-select
            v-else
            v-model="crawlForm.target_dataset_id"
            placeholder="选择目标样本库"
            style="width: 100%; margin-top: 10px"
          >
            <el-option
              v-for="ds in datasets"
              :key="ds.id"
              :label="ds.name + ' (' + ds.video_count + '条)'"
              :value="ds.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="发布时间段">
          <el-date-picker
            v-model="crawlForm.dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 100%"
          />
          <div class="quick-chips">
            <button type="button" class="chip-btn" @click="setDatePreset(7)">近 7 天</button>
            <button type="button" class="chip-btn" @click="setDatePreset(30)">近 30 天</button>
            <button type="button" class="chip-btn" @click="setDatePreset(90)">近 90 天</button>
          </div>
        </el-form-item>

        <el-form-item label="目标采集条数（50 ~ 10,000）">
          <el-input-number
            v-model="crawlForm.target_count"
            :min="50"
            :max="10000"
            :step="100"
            style="width: 100%"
          />
          <div class="quick-chips">
            <button type="button" class="chip-btn" @click="crawlForm.target_count = 200">200 条</button>
            <button type="button" class="chip-btn" @click="crawlForm.target_count = 1000">1,000 条</button>
            <button type="button" class="chip-btn" @click="crawlForm.target_count = 5000">5,000 条</button>
            <button type="button" class="chip-btn" @click="crawlForm.target_count = 10000">10,000 条</button>
          </div>
        </el-form-item>

        <el-form-item label="采集速率与防限流模式">
          <el-radio-group v-model="crawlForm.speed_mode" style="width: 100%">
            <el-radio-button value="standard">标准模式（0.9~1.3s）</el-radio-button>
            <el-radio-button value="safe">稳健模式（1.6~2.4s，推荐大批量）</el-radio-button>
          </el-radio-group>
          <div class="form-hint">
            每页自动即时入库；遇到 B站频率限制将自动退避、刷新 Cookie 并重试，连续受限自动安全保存退出。
          </div>
        </el-form-item>

        <el-form-item label="排序方式">
          <el-select v-model="crawlForm.order" style="width: 100%">
            <el-option label="综合相关度优先（推荐）" value="totalrank" />
            <el-option label="最多播放" value="click" />
            <el-option label="最新发布" value="pubdate" />
            <el-option label="最多弹幕" value="dm" />
            <el-option label="最多收藏" value="stow" />
          </el-select>
        </el-form-item>

        <el-form-item label="严格相关性过滤（推荐）">
          <div class="strict-row">
            <el-switch v-model="crawlForm.strict_relevance" />
            <span class="form-hint" style="margin: 0">
              开启后只保留标题或 UP 主官方标签中确实包含关键词的视频，自动剔除跑题的热门视频。
            </span>
          </div>
        </el-form-item>

        <el-form-item label="快捷分类词（可选，可多选）">
          <el-select
            v-model="crawlForm.selectedKeywords"
            multiple
            collapse-tags
            collapse-tags-tooltip
            placeholder="不选则不采集分类词"
            style="width: 100%; margin-bottom: 8px"
          >
            <el-option v-for="kw in builtinKeywords" :key="kw" :label="kw" :value="kw" />
          </el-select>
        </el-form-item>

        <el-form-item label="自定义关键词（逗号分隔）">
          <el-input
            v-model="crawlForm.extraKeywords"
            placeholder="如：大模型, Python, 毕业设计"
            clearable
          />
          <div class="form-hint">
            本次将采集：<strong>{{ plannedKeywordText }}</strong>
          </div>
        </el-form-item>

        <div class="drawer-footer">
          <el-button @click="drawerVisible = false">取消</el-button>
          <el-button
            type="primary"
            :loading="starting"
            :disabled="crawlStatus.running"
            @click="handleStartCustomCrawl"
          >
            {{ crawlStatus.running ? '已有任务运行中' : '开始后台采集' }}
          </el-button>
        </div>
      </el-form>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createDataset,
  deleteDataset,
  getCrawlStatus,
  getDatasetExportUrl,
  getVideos,
  mergeDataset,
  startCustomCrawl,
  stopCustomCrawl,
  triggerCrawl,
  updateDataset,
} from '../api'
import {
  currentDataset,
  currentDatasetId,
  datasets,
  loadDatasets,
  setDataset,
  totalUniqueVideos,
} from '../stores/dataset'

const props = defineProps({
  categories: { type: Array, default: () => [] },
  initialKeyword: { type: String, default: '' },
  openManagerSignal: { type: Number, default: 0 },
})
const emit = defineEmits([
  'data-updated',
  'clear-initial-keyword',
  'open-dashboard-dataset',
  'open-ai-dataset',
  'open-competitor',
  'open-ai-video',
  'open-recommend',
])

const loading = ref(false)
const quickCrawling = ref(false)
const starting = ref(false)
const stopping = ref(false)
const drawerVisible = ref(false)
const managerVisible = ref(false)
const creatingDs = ref(false)
const bannerDismissed = ref(false)

const items = ref([])
const total = ref(0)

const query = reactive({
  page: 1,
  page_size: 12,
  tname: '全部',
  keyword: '',
  sort_by: 'view',
  order: 'desc',
})

const newDsForm = reactive({
  name: '',
  description: '',
})

const builtinKeywords = [
  '数码', '美食', '日常', '游戏', '知识', '影视', '科技', '汽车',
  '音乐', '动画', '健身', '旅游', '编程', '评测', '纪录片', '搞笑',
]

function getRecentRange(days) {
  const end = new Date()
  const start = new Date()
  start.setDate(end.getDate() - days)
  const fmt = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  return [fmt(start), fmt(end)]
}

const crawlForm = reactive({
  save_mode: 'new_dataset',
  new_dataset_name: '',
  target_dataset_id: 1,
  dateRange: getRecentRange(30),
  target_count: 500,
  speed_mode: 'standard',
  order: 'totalrank',
  strict_relevance: true,
  selectedKeywords: [],
  extraKeywords: '',
})

const plannedKeywords = computed(() => {
  const extra = crawlForm.extraKeywords
    .split(/[,，、\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  // 只使用用户实际勾选的快捷分类词与实际输入的自定义关键词，绝不偷偷混入默认分类
  return [...new Set([...crawlForm.selectedKeywords, ...extra])]
})

const plannedKeywordText = computed(() =>
  plannedKeywords.value.length
    ? plannedKeywords.value.join('、')
    : '未指定关键词，将按内置全品类分类词轮询采集')

const crawlStatus = ref({
  running: false,
  status: 'idle',
  speed_mode: 'standard',
  fetched_count: 0,
  inserted_count: 0,
  target_count: 0,
  percent: 0,
  current_keyword: '',
  current_page: 0,
  current_window: '',
  elapsed_seconds: 0,
  rate_limit_hits: 0,
  target_dataset_id: 1,
  target_dataset_name: '默认总样本库',
  status_detail: '',
  message: '空闲',
})

let pollTimer = null
let wasRunning = false

const showBanner = computed(() => {
  if (crawlStatus.value.running) return true
  if (bannerDismissed.value) return false
  return ['completed', 'stopped', 'rate_limited', 'error'].includes(crawlStatus.value.status)
})

const crawlTargetId = computed(() => Number(crawlStatus.value.target_dataset_id ?? 1))

const showCrawlActions = computed(() => {
  const st = crawlStatus.value
  if (st.running || !['completed', 'stopped', 'rate_limited', 'error'].includes(st.status)) return false
  if (!(Number(st.inserted_count) > 0 || Number(st.fetched_count) > 0)) return false
  const id = crawlTargetId.value
  if (id === 0) return totalUniqueVideos.value > 0
  if (!datasets.value.length) return true
  const ds = datasets.value.find((d) => d.id === id)
  return !!ds && ds.video_count > 0
})

const bannerTone = computed(() => {
  if (crawlStatus.value.running) return 'running'
  if (crawlStatus.value.status === 'completed') return 'success'
  if (crawlStatus.value.status === 'rate_limited' || crawlStatus.value.status === 'stopped') return 'warning'
  return 'error'
})

const bannerHeadline = computed(() => {
  if (crawlStatus.value.running) {
    return `正在采集「${crawlStatus.value.current_keyword || '初始化'}」`
  }
  if (crawlStatus.value.status === 'completed') return '批量采集已完成'
  if (crawlStatus.value.status === 'rate_limited') return '触发 B站限流，已安全保存数据'
  if (crawlStatus.value.status === 'stopped') return '已手动停止采集'
  return '采集任务已结束'
})

const progressStatus = computed(() => {
  if (crawlStatus.value.running) return undefined
  if (crawlStatus.value.status === 'completed') return 'success'
  if (crawlStatus.value.status === 'rate_limited' || crawlStatus.value.status === 'stopped') return 'warning'
  if (crawlStatus.value.status === 'error') return 'exception'
  return undefined
})

function setDatePreset(days) {
  crawlForm.dateRange = getRecentRange(days)
}

function formatViews(v) {
  if (!v) return '0'
  return v >= 10000 ? (v / 10000).toFixed(1) + '万' : String(v)
}

function formatDur(sec) {
  const m = Math.floor((sec || 0) / 60)
  const s = (sec || 0) % 60
  return m > 0 ? `${m}:${String(s).padStart(2, '0')}` : `${s}s`
}

function formatElapsed(sec) {
  const s = Math.floor(sec || 0)
  if (s < 60) return s + '秒'
  return `${Math.floor(s / 60)}分${s % 60}秒`
}

async function openManager() {
  managerVisible.value = true
  await loadDatasets()
}

function switchToDataset(id) {
  setDataset(id)
  managerVisible.value = false
  ElMessage.success('已切换样本库')
}

async function browseCrawledDataset() {
  const id = crawlTargetId.value
  await loadDatasets()
  if (currentDatasetId.value !== id) {
    switchToDataset(id)
  } else {
    query.page = 1
    query.tname = '全部'
    query.keyword = ''
    await loadVideos()
  }
}

function openManagerLink(event, id) {
  managerVisible.value = false
  emit(event, id)
}

function exportDataset(id) {
  window.open(getDatasetExportUrl(id), '_blank')
}

async function handleCreateDataset() {
  const name = newDsForm.name.trim()
  if (!name) {
    ElMessage.warning('请输入新样本库名称')
    return
  }
  creatingDs.value = true
  try {
    await createDataset({ name, description: newDsForm.description.trim() })
    newDsForm.name = ''
    newDsForm.description = ''
    await loadDatasets()
    emit('data-updated')
    ElMessage.success(`已创建样本库「${name}」`)
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '创建失败')
  } finally {
    creatingDs.value = false
  }
}

async function handleRenameDataset(ds) {
  try {
    const { value } = await ElMessageBox.prompt('请输入新的样本库名称', '重命名样本库', {
      inputValue: ds.name,
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValidator: (v) => (v && v.trim().length > 0) || '名称不能为空',
    })
    await updateDataset(ds.id, { name: value.trim() })
    await loadDatasets()
    emit('data-updated')
    ElMessage.success('样本库名称已更新')
  } catch (err) {
    if (err !== 'cancel' && err !== 'close') {
      ElMessage.error(err?.response?.data?.detail || '重命名失败')
    }
  }
}

async function handleMergeToDefault(ds) {
  try {
    await ElMessageBox.confirm(
      `确认将「${ds.name}」中的 ${ds.video_count} 条视频按 BV 号去重合并至「默认总样本库」吗？（合并后原独立样本库仍会保留）`,
      '合并入默认总样本库',
      {
        confirmButtonText: '确认合并',
        cancelButtonText: '取消',
        type: 'info',
      }
    )
    const res = await mergeDataset(ds.id, { target_dataset_id: 1, delete_source: false })
    await loadDatasets()
    await loadVideos()
    emit('data-updated')
    ElMessage.success(res.message || '合并完成')
  } catch (err) {
    if (err !== 'cancel' && err !== 'close') {
      ElMessage.error(err?.response?.data?.detail || '合并失败')
    }
  }
}

async function handleDeleteDataset(ds) {
  if (ds.is_default) return
  try {
    await ElMessageBox.confirm(
      `删除样本库「${ds.name}」将同时移除其包含的 ${ds.video_count} 条独立视频数据（不影响默认总样本库），是否继续？`,
      '删除样本库',
      {
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
        type: 'warning',
      }
    )
    await deleteDataset(ds.id)
    await loadDatasets()
    await loadVideos()
    emit('data-updated')
    ElMessage.success(`已删除样本库「${ds.name}」`)
  } catch (err) {
    if (err !== 'cancel' && err !== 'close') {
      ElMessage.error(err?.response?.data?.detail || '删除失败')
    }
  }
}

let videosSeq = 0

async function loadVideos() {
  const seq = ++videosSeq
  loading.value = true
  try {
    const res = await getVideos({
      page: query.page,
      page_size: query.page_size,
      tname: query.tname,
      keyword: query.keyword,
      sort_by: query.sort_by,
      order: query.order,
      dataset_id: currentDatasetId.value,
    })
    if (seq !== videosSeq) return
    items.value = res.items || []
    total.value = res.total || 0
  } finally {
    if (seq === videosSeq) loading.value = false
  }
}

function handleSearch() {
  query.page = 1
  loadVideos()
}

async function handleQuickCrawl() {
  quickCrawling.value = true
  try {
    const targetId = currentDatasetId.value > 0 ? currentDatasetId.value : 1
    const res = await triggerCrawl({ save_mode: 'existing_dataset', dataset_id: targetId })
    ElMessage.success(`热门榜刷新完成，新增 ${res.newly_added || 0} 条视频至「${res.target_dataset_name || '默认总样本库'}」`)
    await loadDatasets()
    await loadVideos()
    emit('data-updated')
  } catch {
    ElMessage.error('刷新热门榜失败，请稍后重试')
  } finally {
    quickCrawling.value = false
  }
}

async function handleStartCustomCrawl() {
  if (!crawlForm.dateRange || crawlForm.dateRange.length !== 2) {
    ElMessage.warning('请先选择采集起止日期')
    return
  }
  const merged = plannedKeywords.value

  starting.value = true
  try {
    const res = await startCustomCrawl({
      start_date: crawlForm.dateRange[0],
      end_date: crawlForm.dateRange[1],
      target_count: crawlForm.target_count,
      keywords: merged.length ? merged : null,
      order: crawlForm.order,
      strict_relevance: crawlForm.strict_relevance,
      speed_mode: crawlForm.speed_mode,
      save_mode: crawlForm.save_mode,
      dataset_id: crawlForm.target_dataset_id || 1,
      new_dataset_name: crawlForm.new_dataset_name.trim() || null,
    })
    crawlStatus.value = res.state || crawlStatus.value
    bannerDismissed.value = false
    wasRunning = true
    drawerVisible.value = false
    await loadDatasets()
    ElMessage.success(`后台采集已启动，目标样本库：${res.target_dataset_name || ''}`)
    startPolling()
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '启动采集失败')
  } finally {
    starting.value = false
  }
}

async function handleStopCrawl() {
  stopping.value = true
  try {
    const res = await stopCustomCrawl()
    if (res.state) crawlStatus.value = res.state
    ElMessage.info('已发送停止信号，正在安全保存已采集数据...')
  } finally {
    stopping.value = false
  }
}

async function pollStatus() {
  try {
    const st = await getCrawlStatus()
    crawlStatus.value = st
    if (st.running) {
      wasRunning = true
      bannerDismissed.value = false
    } else if (wasRunning) {
      wasRunning = false
      stopPolling()
      await loadDatasets()
      await loadVideos()
      emit('data-updated')
      if (st.status === 'rate_limited') {
        ElMessage.warning(st.message)
      } else if (st.status === 'completed') {
        ElMessage.success(st.message)
      } else if (st.status === 'error') {
        ElMessage.error(st.message)
      }
    } else {
      stopPolling()
    }
  } catch {
    // 忽略瞬时轮询波动
  }
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(pollStatus, 1500)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

watch(currentDatasetId, () => {
  query.tname = '全部'
  query.page = 1
  loadVideos()
})

watch(
  () => props.openManagerSignal,
  (val) => {
    if (val > 0) {
      openManager()
    }
  }
)

watch(
  () => props.initialKeyword,
  (kw) => {
    if (kw) {
      query.keyword = kw
      query.page = 1
      loadVideos()
      emit('clear-initial-keyword')
    }
  },
  { immediate: true }
)

onMounted(async () => {
  await loadDatasets()
  if (!props.initialKeyword) {
    await loadVideos()
  }
  await pollStatus()
  if (crawlStatus.value.running) {
    startPolling()
  }
})

onBeforeUnmount(() => {
  stopPolling()
})
</script>

<style scoped>
.videos-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.toolbar-card :deep(.el-card__body) {
  padding: 16px 20px;
}

.toolbar-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.toolbar-filters,
.toolbar-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.progress-banner {
  background: #ffffff;
  border: 1px solid #dbe4ff;
  border-radius: 12px;
  padding: 16px 20px;
  box-shadow: 0 2px 8px rgba(79, 110, 247, 0.06);
}

.progress-banner.banner-success {
  border-color: #bbf7d0;
  background: #f8fffb;
}

.progress-banner.banner-warning {
  border-color: #fde68a;
  background: #fffdf5;
}

.progress-banner.banner-error {
  border-color: #fecaca;
  background: #fff8f8;
}

.banner-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}

.banner-title-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

.banner-title {
  font-size: 14px;
  font-weight: 700;
  color: #0f172a;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #4f6ef7;
}

.status-dot.pulsing {
  animation: pulse 1.4s infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.4; transform: scale(0.85); }
}

.banner-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.banner-meta {
  font-size: 12.5px;
  color: #475569;
}

.banner-meta strong {
  color: #0f172a;
}

.banner-bar {
  margin-bottom: 8px;
}

.banner-detail {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12.5px;
  color: #64748b;
}

.banner-win {
  color: #94a3b8;
  font-size: 12px;
}

.table-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.table-title {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}

.table-count {
  font-size: 12.5px;
  color: #94a3b8;
}

.title-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.video-link {
  color: #1e293b;
  font-weight: 600;
  font-size: 13.5px;
  text-decoration: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  display: block;
}

.video-link:hover {
  color: #4f6ef7;
}

.video-sub {
  font-size: 12px;
  color: #94a3b8;
  display: flex;
  align-items: center;
  gap: 6px;
}

.sub-dot {
  color: #cbd5e1;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
}

.cat-pill {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
}

.metric-main {
  font-size: 14px;
  font-weight: 700;
  color: #0f172a;
}

.metric-sub {
  font-size: 12px;
  color: #10b981;
  margin-top: 2px;
}

.kw-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.more-kw {
  font-size: 11.5px;
  color: #64748b;
  background: #f1f5f9;
  border-radius: 999px;
  padding: 2px 7px;
  cursor: default;
}

.date-text {
  font-size: 12.5px;
  color: #64748b;
}

.action-link {
  color: #4f6ef7;
  font-size: 12.5px;
  font-weight: 500;
  text-decoration: none;
}

.action-link:hover {
  text-decoration: underline;
}

.pager-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 18px;
}

.drawer-form {
  padding: 0 4px;
}

.quick-chips {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  flex-wrap: wrap;
}

.chip-btn {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #475569;
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}

.chip-btn:hover {
  border-color: #4f6ef7;
  color: #4f6ef7;
  background: #eef2ff;
}

.form-hint {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.5;
  margin-top: 6px;
}

.strict-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.drawer-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid #f1f5f9;
}

.table-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.table-head-right {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}

.save-mode-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.save-mode-group :deep(.el-radio) {
  margin-right: 0;
  width: 100%;
}

.manager-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.create-ds-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
}

.create-ds-title {
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  margin-bottom: 8px;
}

.create-ds-row {
  display: flex;
  gap: 8px;
}

.ds-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ds-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.ds-card.active {
  border-color: #4f6ef7;
  box-shadow: 0 0 0 2px rgba(79, 110, 247, 0.12);
}

.ds-merged-card {
  background: #f8fafc;
}

.ds-card-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.ds-card-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14.5px;
  font-weight: 700;
  color: #0f172a;
}

.ds-card-desc {
  font-size: 12px;
  color: #64748b;
  margin-top: 4px;
}

.ds-card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
  color: #64748b;
  margin-top: 6px;
}

.ds-card-meta strong {
  color: #4f6ef7;
}

.ds-card-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.ds-card-actions-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
}

.banner-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.banner-actions .el-button + .el-button,
.row-links .el-button + .el-button,
.ds-card-actions-bar .el-button + .el-button,
.ds-card-actions .el-button + .el-button {
  margin-left: 0;
}
.row-links {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 12px;
  white-space: nowrap;
}
.ds-card-actions {
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
}
</style>
