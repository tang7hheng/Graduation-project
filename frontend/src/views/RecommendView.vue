<template>
  <el-card shadow="hover">
    <div class="search-row">
      <el-input
        v-model="queryText"
        placeholder="输入你想拍的选题、主题或拟定标题，例如：电脑故障排查与数码评测"
        size="large"
        clearable
        @keyup.enter="handleSearch"
      />
      <el-select v-model="selectedTname" filterable size="large" style="width: 190px">
        <el-option label="全部分区" value="全部" />
        <el-option v-for="c in categories" :key="c.tname" :label="c.tname" :value="c.tname" />
      </el-select>
      <el-button type="primary" size="large" :loading="loading" @click="handleSearch">匹配相似爆款</el-button>
    </div>

    <div class="quick-demos">
      <span>快捷选题示例：</span>
      <el-tag
        v-for="demo in demos"
        :key="demo"
        class="demo-tag"
        effect="plain"
        @click="useDemo(demo)"
      >
        {{ demo }}
      </el-tag>
    </div>

    <div v-if="searched" class="status-line">
      <span>分词提取：</span>
      <el-tag v-for="t in queryTokens" :key="t" size="small" type="success" class="mr4">{{ t }}</el-tag>
      <span v-if="!matchedBySim" class="fallback-tip">（当前选题在库中无直接词重叠，已为你展示该范围最热门视频作为参考）</span>
    </div>

    <el-row :gutter="16" v-loading="loading">
      <el-col v-for="item in items" :key="item.bvid" :xs="24" :md="12" class="mb16">
        <el-card shadow="hover" class="rec-card">
          <div class="rec-top">
            <el-tag type="primary" size="small">{{ item.tname }}</el-tag>
            <el-tag
              v-if="item.match_type === '内容相似' && item.similarity > 0"
              :type="item.similarity > 0.2 ? 'success' : 'primary'"
              size="small"
              effect="dark"
            >
              相似度 {{ (item.similarity * 100).toFixed(1) }}%
            </el-tag>
            <el-tag v-else type="warning" size="small" effect="light">
              {{ item.match_type || '同分区高热参考' }}
            </el-tag>
          </div>
          <a :href="item.url" target="_blank" rel="noopener" class="rec-title">{{ item.title }}</a>
          <div class="rec-meta">
            <span>UP主：{{ item.author }}</span>
            <span>播放：<strong>{{ formatViews(item.view) }}</strong></span>
            <span>三连率：{{ ((item.like_rate + item.coin_rate + item.favorite_rate) * 100).toFixed(1) }}%</span>
          </div>
          <div class="rec-kws">
            <el-tag v-for="kw in item.keywords" :key="kw" size="small" type="info" class="mr4">{{ kw }}</el-tag>
          </div>
          <div class="rec-actions">
            <el-button link type="primary" size="small" @click.stop="emit('open-competitor', item.bvid)">雷达拆解</el-button>
            <el-button link type="primary" size="small" @click.stop="emit('open-ai-video', item.bvid, { title: item.title, tname: item.tname })">AI 复盘</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-empty v-if="!loading && searched && items.length === 0" description="暂无匹配视频" />
  </el-card>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { recommendVideos } from '../api'
import { currentDatasetId } from '../stores/dataset'

const props = defineProps({
  categories: { type: Array, default: () => [] },
  initialQuery: { type: String, default: '' },
  triggerQuery: { type: Number, default: 0 },
})
const emit = defineEmits(['open-competitor', 'open-ai-video'])

const queryText = ref(props.initialQuery || '电脑故障排查与数码评测')
let searchSeq = 0
const selectedTname = ref('全部')
const loading = ref(false)
const searched = ref(false)
const matchedBySim = ref(true)
const queryTokens = ref([])
const items = ref([])

const demos = [
  '电脑故障排查与数码评测',
  '电影解说与悬疑纪录片',
  '校园生活搞笑日常',
  '猫咪宠物日常互动',
  '美食教程与家常菜制作',
]

function formatViews(v) {
  return v >= 10000 ? (v / 10000).toFixed(1) + '万' : String(v || 0)
}

function useDemo(text) {
  queryText.value = text
  handleSearch()
}

async function handleSearch() {
  if (!queryText.value.trim()) {
    ElMessage.warning('请输入选题或标题关键词')
    return
  }
  const seq = ++searchSeq
  loading.value = true
  try {
    const res = await recommendVideos({
      dataset_id: currentDatasetId.value,
      query: queryText.value.trim(),
      tname: selectedTname.value === '全部' ? undefined : selectedTname.value,
      top_k: 8,
    })
    if (seq !== searchSeq) return
    queryTokens.value = res.query_tokens || []
    matchedBySim.value = res.matched_by_similarity
    items.value = res.items || []
    searched.value = true
  } catch (err) {
    if (seq === searchSeq) ElMessage.error('获取相似推荐失败，请稍后重试')
  } finally {
    if (seq === searchSeq) loading.value = false
  }
}

function search(query) {
  if (!query || !query.trim()) return
  queryText.value = query.trim()
  selectedTname.value = '全部'
  return handleSearch()
}

watch(
  () => [props.triggerQuery, props.initialQuery],
  () => {
    if (props.initialQuery) search(props.initialQuery)
  }
)

watch(currentDatasetId, () => {
  handleSearch()
})

onMounted(() => {
  if (props.initialQuery) search(props.initialQuery)
  else handleSearch()
})
</script>

<style scoped>
.search-row {
  display: flex;
  gap: 10px;
  margin-bottom: 12px;
}
.quick-demos {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #64748b;
  margin-bottom: 16px;
}
.demo-tag {
  cursor: pointer;
}
.status-line {
  font-size: 13px;
  color: #475569;
  margin-bottom: 16px;
}
.fallback-tip {
  color: #d97706;
  margin-left: 8px;
}
.mb16 { margin-bottom: 16px; }
.mr4 { margin-right: 6px; }
.rec-card {
  height: 100%;
  border-radius: 10px;
}
.rec-top {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
}
.rec-title {
  display: block;
  font-size: 15px;
  font-weight: 600;
  color: #4f6ef7;
  text-decoration: none;
  margin-bottom: 10px;
  line-height: 1.45;
}
.rec-title:hover {
  text-decoration: underline;
}
.rec-actions {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 16px;
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
}
.rec-actions .el-button + .el-button { margin-left: 0; }
.rec-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  font-size: 13px;
  color: #475569;
  margin-bottom: 10px;
}
</style>
