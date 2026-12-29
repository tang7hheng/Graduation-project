<template>
  <div>
    <el-card shadow="hover" class="mb16">
      <div class="api-bar">
        <div class="api-left">
          <span class="card-title">大模型 API 配置（可选）</span>
          <el-tag :type="llmConfig.api_key ? 'success' : 'info'" size="small" class="ml8">
            {{ llmConfig.api_key ? '已填入 API Key：将调用实时大模型' : '未填 API Key：自动使用本地数据驱动对话引擎' }}
          </el-tag>
          <el-tag v-if="attachedBvid" type="warning" closable size="small" class="ml8" @close="clearBvid">
            已关联竞品：{{ attachedBvid }}
          </el-tag>
        </div>
        <el-button link type="primary" @click="showConfig = !showConfig">
          {{ showConfig ? '收起配置' : '展开配置' }}
        </el-button>
      </div>
      <el-form v-show="showConfig" :model="llmConfig" label-width="96px" class="mt12">
        <el-row :gutter="12">
          <el-col :xs="24" :md="8">
            <el-form-item label="Base URL">
              <el-input v-model="llmConfig.base_url" placeholder="https://api.deepseek.com/v1" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="模型名称">
              <el-input v-model="llmConfig.model" placeholder="deepseek-chat" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="API Key">
              <el-input v-model="llmConfig.api_key" type="password" show-password placeholder="留空则使用本地引擎" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
    </el-card>

    <el-card shadow="hover">
      <template #header>
        <div class="chat-header">
          <div class="chat-controls">
            <span class="card-title">多轮智能运营顾问</span>
            <el-select v-model="selectedTname" filterable size="small" style="width: 170px">
              <el-option label="全站热门（全部）" value="全部" />
              <el-option v-for="c in categories" :key="c.tname" :label="c.tname + ' (' + c.count + ')'" :value="c.tname" />
            </el-select>
          </div>
          <div class="export-btns">
            <el-button size="small" type="primary" plain :disabled="!hasAssistantReply" @click="exportMarkdown">
              一键导出 Markdown
            </el-button>
            <el-button size="small" type="warning" plain :disabled="!hasAssistantReply" @click="exportPrintPdf">
              导出 / 打印 PDF
            </el-button>
            <el-button size="small" type="success" plain :disabled="!hasAssistantReply" @click="saveReportToDraft">
              保存到选题草稿本
            </el-button>
            <el-button size="small" type="danger" plain @click="clearChat">清空对话</el-button>
          </div>
        </div>
      </template>

      <div class="packet-bar">
        <button type="button" class="packet-toggle" @click="packetOpen = !packetOpen">
          <span class="packet-caret">{{ packetOpen ? '▾' : '▸' }}</span>
          查看发给 AI 的数据包 (JSON)
        </button>
        <span v-if="packetLoading" class="packet-hint">正在生成数据包…</span>
        <template v-else-if="packetText">
          <span class="packet-badge">{{ packetBlocks }}</span>
          <span class="packet-badge">约 {{ packetTokens }} tokens · {{ packetBytes }}</span>
        </template>
      </div>
      <div v-show="packetOpen" class="packet-panel">
        <div class="packet-panel-head">
          <span class="packet-hint">
            当前范围：{{ packetScope }}{{ attachedBvid ? ' · 目标视频 ' + attachedBvid : '' }}
          </span>
          <div>
            <el-button size="small" link type="primary" :loading="packetLoading" @click="loadPacket">刷新</el-button>
            <el-button size="small" type="primary" plain :disabled="!packetText" @click="copyPacket">复制 JSON</el-button>
          </div>
        </div>
        <pre class="packet-json">{{ packetError || packetText || '暂无数据包' }}</pre>
      </div>

      <div class="quick-prompts">
        <span>快捷指令：</span>
        <el-tag
          v-for="p in quickPrompts"
          :key="p"
          class="prompt-tag"
          effect="plain"
          @click="sendQuick(p)"
        >
          {{ p }}
        </el-tag>
      </div>

      <div ref="chatBoxRef" class="chat-history">
        <div
          v-for="(msg, idx) in messages"
          :key="idx"
          :class="['msg-row', msg.role === 'user' ? 'msg-user' : 'msg-ai']"
        >
          <div class="msg-avatar">{{ msg.role === 'user' ? '我' : 'AI' }}</div>
          <div class="msg-bubble">
            <div v-if="msg.role === 'user'" class="user-text">{{ msg.content }}</div>
            <div v-else class="markdown-body" v-html="renderSimpleMarkdown(msg.content)"></div>
            <div v-if="msg.meta" class="msg-meta">{{ msg.meta }}</div>
          </div>
        </div>
        <div v-if="loading" class="msg-row msg-ai">
          <div class="msg-avatar">AI</div>
          <div class="msg-bubble">正在结合实时统计数据与模型分析，请稍候...</div>
        </div>
      </div>

      <div class="input-area">
        <el-input
          v-model="inputText"
          type="textarea"
          :rows="2"
          placeholder="输入你的运营或创作问题，例如：帮我改写 3 个更有吸引力的标题 / 这个分区几点发布更容易火？（Ctrl+Enter 发送）"
          @keydown.ctrl.enter="handleSend"
        />
        <el-button type="primary" :loading="loading" class="send-btn" @click="handleSend">发送</el-button>
      </div>
    </el-card>
  </div>
</template>

<script>
// 记录已执行的跨页面分析，避免返回 AI 页面时重复发起请求
const consumedAiTriggers = new Set()
</script>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { createDraft, getAiContextPreview, sendAiChat } from '../api'
import { currentDataset, currentDatasetId } from '../stores/dataset'

const props = defineProps({
  categories: { type: Array, default: () => [] },
  initialContext: { type: Object, default: null },
})
const emit = defineEmits(['clear-context'])

const showConfig = ref(false)
const selectedTname = ref('数码')
const attachedBvid = ref('')
const attachedTitle = ref('')
const inputText = ref('')
const loading = ref(false)
const chatBoxRef = ref(null)

const llmConfig = reactive({
  base_url: 'https://api.deepseek.com/v1',
  model: 'deepseek-chat',
  api_key: '',
})

const quickPrompts = [
  '诊断当前分区趋势与流量机会',
  '帮我改写 3 个爆款标题',
  '分析最佳发布时段与视频时长',
  '当前有哪些高频热门关键词值得跟拍？',
]

const messages = ref([
  {
    role: 'assistant',
    content: '你好！我是你的视频数据分析与智能运营顾问。你可以先选择上方目标分区，点击快捷指令，或直接输入你的选题和问题与我进行多轮交流；对话结束后支持一键导出 **Markdown / PDF 诊断报告** 或存入 **选题草稿本**。',
    meta: '系统就绪 · 已连接真实数据库统计上下文',
  },
])

const packetOpen = ref(false)
const packetLoading = ref(false)
const packet = ref(null)
const packetError = ref('')
let packetSeq = 0

const packetText = computed(() => (packet.value ? JSON.stringify(packet.value, null, 2) : ''))
const packetBytes = computed(() => {
  const n = new TextEncoder().encode(packetText.value).length
  return n >= 1024 ? (n / 1024).toFixed(1) + ' KB' : n + ' B'
})
const packetTokens = computed(() => {
  // 粗略估算：中文约 1 字 1 token，其余字符约 4 个 1 token
  const text = packetText.value
  const cjk = (text.match(/[\u4e00-\u9fff]/g) || []).length
  return Math.ceil(cjk + (text.length - cjk) / 4)
})
const packetBlocks = computed(() => {
  if (!packet.value) return ''
  const keys = ['overview', 'hit_vs_normal', 'keywords_top10', 'samples_and_ml'].filter((k) => k in packet.value)
  return keys.length + ' 块' + (packet.value.target_video ? ' + 目标视频' : '')
})
const packetScope = computed(() =>
  (currentDataset.value?.name || '当前样本库') + ' · ' + (selectedTname.value === '全部' ? '全部分区' : selectedTname.value)
)

async function loadPacket() {
  const seq = ++packetSeq
  packetLoading.value = true
  packetError.value = ''
  try {
    const res = await getAiContextPreview({
      dataset_id: currentDatasetId.value,
      tname: selectedTname.value,
      bvid: attachedBvid.value || undefined,
    })
    if (seq === packetSeq) packet.value = res.context_packet || null
  } catch {
    if (seq === packetSeq) packetError.value = '数据包加载失败，请确认后端服务运行正常'
  } finally {
    if (seq === packetSeq) packetLoading.value = false
  }
}

async function copyPacket() {
  if (!packetText.value) return
  try {
    await navigator.clipboard.writeText(packetText.value)
    ElMessage.success('已复制发给 AI 的数据包 JSON')
  } catch {
    const ta = document.createElement('textarea')
    ta.value = packetText.value
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
    ElMessage.success('已复制发给 AI 的数据包 JSON')
  }
}

watch([currentDatasetId, selectedTname, attachedBvid], () => loadPacket())

const hasAssistantReply = computed(() => messages.value.filter((m) => m.role === 'assistant').length > 1)

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

function renderSimpleMarkdown(md) {
  if (!md) return ''
  const lines = escapeHtml(md).replace(/\r\n/g, '\n').split('\n')
  const out = []
  let inList = false
  let i = 0

  const fmt = (str) =>
    str
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>')

  const closeList = () => {
    if (inList) {
      out.push('</ul>')
      inList = false
    }
  }

  const isTableRow = (l) => l.startsWith('|') && l.endsWith('|') && l.includes('|')
  const isTableSep = (l) => /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$/.test(l)
  const splitCells = (l) =>
    l
      .replace(/^\|/, '')
      .replace(/\|$/, '')
      .split('|')
      .map((c) => c.trim())

  while (i < lines.length) {
    const line = lines[i].trim()
    if (!line) {
      closeList()
      i++
      continue
    }

    // Markdown table: header row + separator row (+ optional blank lines between rows)
    if (isTableRow(line)) {
      let sepIdx = i + 1
      while (sepIdx < lines.length && !lines[sepIdx].trim()) sepIdx++
      if (sepIdx < lines.length && isTableSep(lines[sepIdx].trim())) {
        closeList()
        const headers = splitCells(line)
        const rows = []
        let r = sepIdx + 1
        while (r < lines.length) {
          const rl = lines[r].trim()
          if (!rl) {
            // peek next non-empty line in case model inserted blank lines between table rows
            let nextIdx = r + 1
            while (nextIdx < lines.length && !lines[nextIdx].trim()) nextIdx++
            if (nextIdx < lines.length && isTableRow(lines[nextIdx].trim()) && !isTableSep(lines[nextIdx].trim())) {
              r = nextIdx
              continue
            }
            break
          }
          if (isTableRow(rl) && !isTableSep(rl)) {
            rows.push(splitCells(rl))
            r++
          } else {
            break
          }
        }
        let html = '<div class="md-table-wrap"><table><thead><tr>'
        for (const h of headers) html += '<th>' + fmt(h) + '</th>'
        html += '</tr></thead><tbody>'
        for (const row of rows) {
          html += '<tr>'
          for (let c = 0; c < headers.length; c++) {
            html += '<td>' + fmt(row[c] || '') + '</td>'
          }
          html += '</tr>'
        }
        html += '</tbody></table></div>'
        out.push(html)
        i = r
        continue
      }
    }

    if (/^[-*_]{3,}$/.test(line)) {
      closeList()
      out.push('<hr />')
    } else if (line.startsWith('#### ')) {
      closeList()
      out.push('<h4>' + fmt(line.slice(5)) + '</h4>')
    } else if (line.startsWith('### ')) {
      closeList()
      out.push('<h3>' + fmt(line.slice(4)) + '</h3>')
    } else if (line.startsWith('## ')) {
      closeList()
      out.push('<h2>' + fmt(line.slice(3)) + '</h2>')
    } else if (line.startsWith('# ')) {
      closeList()
      out.push('<h2>' + fmt(line.slice(2)) + '</h2>')
    } else if (line.startsWith('&gt; ')) {
      closeList()
      out.push('<blockquote>' + fmt(line.slice(5)) + '</blockquote>')
    } else if (/^([-*•] |\d+\.\s)/.test(line)) {
      if (!inList) { out.push('<ul>'); inList = true }
      const item = line.replace(/^([-*•] |\d+\.\s)/, '')
      out.push('<li>' + fmt(item) + '</li>')
    } else {
      closeList()
      out.push('<p>' + fmt(line) + '</p>')
    }
    i++
  }
  closeList()
  return out.join('')
}

async function scrollToBottom() {
  await nextTick()
  if (chatBoxRef.value) {
    chatBoxRef.value.scrollTop = chatBoxRef.value.scrollHeight
  }
}

async function sendText(text) {
  const clean = (text || '').trim()
  if (!clean || loading.value) return
  messages.value.push({ role: 'user', content: clean })
  inputText.value = ''
  await scrollToBottom()

  loading.value = true
  try {
    const payloadMessages = messages.value
      .filter((m, idx) => idx > 0)
      .map((m) => ({ role: m.role, content: m.content }))
    const res = await sendAiChat({
      dataset_id: currentDatasetId.value,
      messages: payloadMessages,
      tname: selectedTname.value,
      bvid: attachedBvid.value || undefined,
      api_key: llmConfig.api_key || undefined,
      base_url: llmConfig.base_url || undefined,
      model: llmConfig.model || undefined,
    })
    if (res.context_packet) packet.value = res.context_packet
    messages.value.push({
      role: 'assistant',
      content: res.reply || '',
      meta: (res.used_llm ? '实时大模型：' : '本地数据引擎：') + (res.note || ''),
    })
    await scrollToBottom()
  } catch {
    ElMessage.error('获取 AI 回复失败，请确认后端服务运行正常')
  } finally {
    loading.value = false
  }
}

function handleSend() {
  sendText(inputText.value)
}

function sendQuick(prompt) {
  sendText(prompt)
}

function clearBvid() {
  attachedBvid.value = ''
  attachedTitle.value = ''
  emit('clear-context')
}

function clearChat() {
  messages.value = messages.value.slice(0, 1)
}

function buildReportMarkdown() {
  const now = new Date().toLocaleString('zh-CN')
  const parts = [
    '# 《面向创作者的视频数据分析与智能辅助系统》运营诊断报告',
    '',
    '- 导出时间：' + now,
    '- 数据分析范围：' + selectedTname.value + (attachedBvid.value ? '（关联竞品：' + attachedBvid.value + '）' : ''),
    '',
    '---',
    '',
  ]
  messages.value.slice(1).forEach((m, idx) => {
    parts.push(m.role === 'user' ? '## 提问 ' + (idx + 1) + '：' + m.content : m.content)
    parts.push('')
  })
  return parts.join('\n')
}

function exportMarkdown() {
  const md = buildReportMarkdown()
  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = '创作者运营诊断报告_' + selectedTname.value + '.md'
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('已导出 Markdown 报告')
}

function exportPrintPdf() {
  const md = buildReportMarkdown()
  const html = renderSimpleMarkdown(md)
  const win = window.open('', '_blank', 'width=900,height=720')
  if (!win) {
    ElMessage.warning('浏览器拦截了弹出窗口，请允许弹窗后重试打印 PDF')
    return
  }
  win.document.write(
    '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>运营诊断报告</title>' +
    '<style>body{font-family:"PingFang SC","Microsoft YaHei",sans-serif;max-width:800px;margin:32px auto;line-height:1.8;color:#1e293b;padding:0 24px;}' +
    'h3{color:#0f172a;border-bottom:1px solid #e2e8f0;padding-bottom:6px;}h4{color:#4f6ef7;}blockquote{background:#f8fafc;border-left:3px solid #94a3b8;padding:8px 12px;color:#475569;}</style>' +
    '</head><body>' + html + '</body></html>'
  )
  win.document.close()
  setTimeout(() => {
    win.print()
  }, 300)
}

async function saveReportToDraft() {
  const lastAi = [...messages.value].reverse().find((m) => m.role === 'assistant')
  if (!lastAi) return
  try {
    await createDraft({
      title: attachedTitle.value ? '【AI复盘】' + attachedTitle.value.slice(0, 26) : '【AI建议】' + selectedTname.value + '赛道新选题',
      tname: selectedTname.value === '全部' ? '日常' : selectedTname.value,
      planned_duration: 360,
      planned_pub_hour: 19,
      predicted_prob: 0.55,
      reference_bvid: attachedBvid.value || '',
      reference_title: attachedTitle.value || '',
      ai_notes: lastAi.content.slice(0, 600),
      status: '待拍',
    })
    ElMessage.success('已将最新 AI 诊断笔记存入「创作者选题草稿本」！')
  } catch {
    ElMessage.error('保存草稿失败')
  }
}

function applyInitialContext(ctx) {
  if (!ctx) return
  if (ctx.trigger && consumedAiTriggers.has(ctx.trigger)) return
  if (ctx.trigger) consumedAiTriggers.add(ctx.trigger)
  if (loading.value) {
    if (ctx.autoPrompt) ElMessage.info('当前 AI 分析仍在进行中，请等待完成后再发起新的分析')
    return
  }
  if (ctx.reset) {
    selectedTname.value = '全部'
    attachedBvid.value = ''
    attachedTitle.value = ''
    clearChat()
  }
  if (ctx.tname) selectedTname.value = ctx.tname
  if (ctx.bvid) attachedBvid.value = ctx.bvid
  if (ctx.title) attachedTitle.value = ctx.title
  if (ctx.autoPrompt) {
    sendText(ctx.autoPrompt)
  }
}

watch(() => props.initialContext, (val) => applyInitialContext(val))
onMounted(() => {
  if (props.initialContext) applyInitialContext(props.initialContext)
  loadPacket()
})
</script>

<style scoped>
.mb16 { margin-bottom: 16px; }
.mt12 { margin-top: 12px; }
.ml8 { margin-left: 8px; }
.card-title { font-weight: 600; color: #1e293b; }
.api-bar, .chat-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.api-left, .chat-controls, .export-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.quick-prompts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #64748b;
  margin-bottom: 14px;
}
.prompt-tag { cursor: pointer; }
.packet-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.packet-toggle {
  border: none;
  background: transparent;
  padding: 2px 0;
  font-size: 13px;
  color: #64748b;
  cursor: pointer;
}
.packet-toggle:hover { color: #4f6ef7; }
.packet-caret { display: inline-block; width: 14px; }
.packet-hint { font-size: 12px; color: #94a3b8; }
.packet-badge {
  font-size: 11px;
  color: #64748b;
  background: #f1f5f9;
  border-radius: 999px;
  padding: 1px 8px;
}
.packet-panel {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #f8fafc;
  margin-bottom: 14px;
  overflow: hidden;
}
.packet-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  border-bottom: 1px solid #e2e8f0;
}
.packet-json {
  margin: 0;
  padding: 12px;
  max-height: 360px;
  overflow: auto;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  color: #334155;
  white-space: pre;
}
.chat-history {
  min-height: 520px;
  height: calc(100vh - 260px);
  overflow-y: auto;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 14px;
}
.msg-row {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}
.msg-user { flex-direction: row-reverse; }
.msg-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: #4f6ef7;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.msg-user .msg-avatar { background: #10b981; }
.msg-bubble {
  max-width: 82%;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 12px 16px;
  font-size: 14px;
  line-height: 1.7;
}
.msg-user .msg-bubble {
  background: #eff6ff;
  border-color: #bfdbfe;
}
.msg-meta {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 8px;
}
.input-area {
  display: flex;
  gap: 10px;
  align-items: flex-end;
}
.send-btn {
  height: 54px;
  padding: 0 24px;
}
.markdown-body :deep(h2) { margin: 14px 0 8px; font-size: 16px; font-weight: 700; color: #0f172a; border-bottom: 1px solid #eef2f6; padding-bottom: 4px; }
.markdown-body :deep(h3) { margin: 12px 0 8px; font-size: 15px; font-weight: 600; color: #0f172a; }
.markdown-body :deep(code) { background: #f1f5f9; color: #334155; padding: 1px 5px; border-radius: 4px; font-size: 12px; }
.markdown-body :deep(hr) { border: none; border-top: 1px solid #e2e8f0; margin: 12px 0; }
.markdown-body :deep(.md-table-wrap) { overflow-x: auto; margin: 10px 0 14px; }
.markdown-body :deep(table) { width: 100%; border-collapse: collapse; font-size: 13px; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; }
.markdown-body :deep(th) { background: #f8fafc; color: #334155; font-weight: 600; text-align: left; padding: 8px 10px; border-bottom: 1px solid #e2e8f0; white-space: nowrap; }
.markdown-body :deep(td) { padding: 8px 10px; border-bottom: 1px solid #f1f5f9; color: #475569; vertical-align: top; }
.markdown-body :deep(tbody tr:last-child td) { border-bottom: none; }
.markdown-body :deep(tbody tr:hover) { background: #f8fafc; }
.markdown-body :deep(h4) { margin: 12px 0 6px; font-size: 14px; color: #4f6ef7; }
.markdown-body :deep(ul) { margin: 4px 0 10px; padding-left: 20px; }
.markdown-body :deep(blockquote) {
  margin: 10px 0 0; padding: 8px 12px; background: #f8fafc;
  border-left: 3px solid #94a3b8; color: #64748b; font-size: 12.5px;
}
</style>
