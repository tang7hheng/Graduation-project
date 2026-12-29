<template>
  <div>
    <el-card shadow="hover">
      <div class="toolbar">
        <el-radio-group v-model="statusFilter" @change="loadDrafts">
          <el-radio-button label="全部" value="全部" />
          <el-radio-button label="待拍" value="待拍" />
          <el-radio-button label="拍摄中" value="拍摄中" />
          <el-radio-button label="已发布" value="已发布" />
        </el-radio-group>
        <div class="spacer"></div>
        <el-button type="primary" @click="openCreateDialog">+ 新建选题草稿</el-button>
      </div>

      <el-table v-loading="loading" :data="items" stripe border style="width: 100%">
        <el-table-column label="选题标题与备注" min-width="280">
          <template #default="{ row }">
            <div class="draft-title">{{ row.title }}</div>
            <div v-if="row.ai_notes" class="draft-notes">{{ row.ai_notes }}</div>
            <div v-if="row.reference_bvid" class="draft-ref">
              参考爆款：
              <a :href="'https://www.bilibili.com/video/' + row.reference_bvid" target="_blank" rel="noopener">
                {{ row.reference_title || row.reference_bvid }}
              </a>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="tname" label="分区" width="100">
          <template #default="{ row }">
            <el-tag size="small" type="primary" effect="light">{{ row.tname }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="计划时长 / 时段" width="140" align="center">
          <template #default="{ row }">
            {{ Math.round((row.planned_duration || 0) / 60) }}分钟 / {{ row.planned_pub_hour }}:00
          </template>
        </el-table-column>
        <el-table-column label="预测爆款潜力" width="120" align="center">
          <template #default="{ row }">
            <el-tag :type="row.predicted_prob >= 0.6 ? 'success' : row.predicted_prob >= 0.35 ? 'warning' : 'info'" size="small">
              {{ ((row.predicted_prob || 0) * 100).toFixed(0) }}%
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="当前状态" width="130" align="center">
          <template #default="{ row }">
            <el-select
              :model-value="row.status"
              size="small"
              style="width: 96px"
              @change="(val) => quickChangeStatus(row, val)"
            >
              <el-option label="待拍" value="待拍" />
              <el-option label="拍摄中" value="拍摄中" />
              <el-option label="已发布" value="已发布" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEditDialog(row)">编辑</el-button>
            <el-popconfirm title="确定删除这条选题草稿吗？" @confirm="handleDelete(row.id)">
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑选题草稿' : '新建选题草稿'" width="580px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="选题标题">
          <el-input v-model="form.title" placeholder="输入拟定的视频标题" />
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="所属分区">
              <el-select v-model="form.tname" filterable style="width: 100%">
                <el-option v-for="c in categories" :key="c.tname" :label="c.tname" :value="c.tname" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="当前状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option label="待拍" value="待拍" />
                <el-option label="拍摄中" value="拍摄中" />
                <el-option label="已发布" value="已发布" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="计划时长(秒)">
              <el-input-number v-model="form.planned_duration" :min="15" :max="7200" :step="30" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="发布时段(点)">
              <el-input-number v-model="form.planned_pub_hour" :min="0" :max="23" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="参考视频BV">
          <el-input v-model="form.reference_bvid" placeholder="可选：如 BV1bW411n7fY" />
        </el-form-item>
        <el-form-item label="AI 建议/笔记">
          <el-input v-model="form.ai_notes" type="textarea" :rows="4" placeholder="记录脚本灵感、优化标题或 AI 建议" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { createDraft, deleteDraft, getDrafts, updateDraft } from '../api'

defineProps({
  categories: { type: Array, default: () => [] },
})

const loading = ref(false)
const saving = ref(false)
const statusFilter = ref('全部')
const items = ref([])
const dialogVisible = ref(false)
const editingId = ref(null)

const form = reactive({
  title: '',
  tname: '日常',
  planned_duration: 360,
  planned_pub_hour: 19,
  predicted_prob: 0.5,
  reference_bvid: '',
  reference_title: '',
  ai_notes: '',
  status: '待拍',
})

async function loadDrafts() {
  loading.value = true
  try {
    const res = await getDrafts(statusFilter.value)
    items.value = res.items || []
  } finally {
    loading.value = false
  }
}

function openCreateDialog() {
  editingId.value = null
  Object.assign(form, {
    title: '',
    tname: '日常',
    planned_duration: 360,
    planned_pub_hour: 19,
    predicted_prob: 0.5,
    reference_bvid: '',
    reference_title: '',
    ai_notes: '',
    status: '待拍',
  })
  dialogVisible.value = true
}

function openEditDialog(row) {
  editingId.value = row.id
  Object.assign(form, {
    title: row.title,
    tname: row.tname,
    planned_duration: row.planned_duration,
    planned_pub_hour: row.planned_pub_hour,
    predicted_prob: row.predicted_prob,
    reference_bvid: row.reference_bvid || '',
    reference_title: row.reference_title || '',
    ai_notes: row.ai_notes || '',
    status: row.status,
  })
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.title.trim()) {
    ElMessage.warning('请输入选题标题')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await updateDraft(editingId.value, { ...form })
      ElMessage.success('草稿已更新')
    } else {
      await createDraft({ ...form })
      ElMessage.success('草稿已创建')
    }
    dialogVisible.value = false
    loadDrafts()
  } finally {
    saving.value = false
  }
}

async function quickChangeStatus(row, newStatus) {
  await updateDraft(row.id, { status: newStatus })
  row.status = newStatus
  ElMessage.success('状态已更新为：' + newStatus)
}

async function handleDelete(id) {
  await deleteDraft(id)
  ElMessage.success('已删除选题草稿')
  loadDrafts()
}

onMounted(loadDrafts)
</script>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  margin-bottom: 16px;
  gap: 12px;
  flex-wrap: wrap;
}
.spacer { flex: 1; }
.draft-title { font-weight: 600; color: #0f172a; margin-bottom: 4px; }
.draft-notes {
  font-size: 12.5px;
  color: #475569;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.draft-ref { font-size: 12px; color: #64748b; margin-top: 4px; }
.draft-ref a { color: #4f6ef7; text-decoration: none; }
</style>
