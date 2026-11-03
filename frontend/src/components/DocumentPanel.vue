<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElEmpty, ElOption, ElSelect, ElSlider, ElTag } from 'element-plus'
import TemplatePicker from './TemplatePicker.vue'
import {
  MARGIN_DEFAULT_MM,
  MARGIN_MAX_MM,
  MARGIN_MIN_MM,
  docxUrl as buildDocxUrl,
  generatedNotice,
  readErrorMessage,
  type DocumentOptions,
  type TemplateOption,
} from '../pages/documentStudio'

/**
 * 导出面板（契约 §4.3）：模板切换 + 版式微调 + 生成/下载 PDF + 导出 Word + 历史文档。
 * 原先文档页的导出能力全部收在这里，简历页右栏直接挂载。
 *
 * 为什么控件值走 props/emits：版式参数同时驱动 LivePreview，父组件必须持有唯一一份；
 * 面板自己再存一份就会「预览 16mm、导出 10mm」。
 * 为什么未确认就禁用：PDF/DOCX 端点只接受 confirmed 版本，提前禁用比点了才报错清楚。
 *
 * props  versionId 当前版本 id；resumeTitle 简历标题（下载文件名用）；templateVersionId 模板；
 *        templates 可选模板列表；confirmed 版本是否已确认；options 当前版式参数。
 * emits  update:templateVersionId 模板切换；update:options 任一版式参数变化后的完整值。
 */
type DocumentRow = {
  id: string
  resume_version_id: string
  template_version_id: string
  status: string
  page_count: number | null
  created_at: string
  ready_at: string | null
}

const props = defineProps<{
  versionId: string
  resumeTitle: string
  templateVersionId: string
  templates: TemplateOption[]
  confirmed: boolean
  options: DocumentOptions
}>()

const emit = defineEmits<{
  'update:templateVersionId': [versionId: string]
  'update:options': [options: DocumentOptions]
}>()

const documents = ref<DocumentRow[]>([])
const generating = ref(false)
const docxLoading = ref(false)
const historyLoading = ref(true)
const error = ref('')
const notice = ref('')
const pickerOpen = ref(false)
const pickerSelected = ref('')
// 卸载后轮询要停：离开页面还继续查状态会对着已销毁组件 setState。
let disposed = false

const templateName = computed(
  () => props.templates.find((item) => item.version_id === props.templateVersionId)?.name || '',
)
/** 只有已确认版本能导出：两个端点都拒绝草稿，界面提前对齐。 */
const canExport = computed(() => props.confirmed && Boolean(props.versionId && props.templateVersionId))
const marginMarks = { [MARGIN_MIN_MM]: '10', [MARGIN_DEFAULT_MM]: '16', [MARGIN_MAX_MM]: '24' }

/** 任一控件变化都回传完整 options：父组件只存这一份，预览和导出才不会各用各的。 */
function patchOptions(patch: Partial<DocumentOptions>) {
  emit('update:options', { ...props.options, ...patch })
}

// 控件事件值类型由 Element Plus 决定（number | string | unknown），这里统一收口再转换。
function setFontSize(value: unknown) {
  patchOptions({ fontSize: Number(value) })
}
function setFontFamily(value: unknown) {
  patchOptions({ fontFamily: String(value) })
}
function setLineHeight(value: unknown) {
  patchOptions({ lineHeight: Number(value) })
}
function setMargin(value: unknown) {
  patchOptions({ marginMm: Number(value) })
}

function formatMargin(value: number) {
  return `${value} mm`
}

function openPicker() {
  if (!props.templates.length) return
  pickerSelected.value = props.templateVersionId
  pickerOpen.value = true
}

function onTemplateConfirm(versionId: string) {
  emit('update:templateVersionId', versionId)
  pickerOpen.value = false
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function loadDocuments() {
  try {
    const response = await fetch('/api/documents')
    if (!response.ok) throw new Error(await readErrorMessage(response, '历史文档加载失败'))
    documents.value = await response.json()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '历史文档加载失败'
  } finally {
    historyLoading.value = false
  }
}

async function generate() {
  if (!canExport.value || generating.value) return
  generating.value = true
  notice.value = ''
  error.value = ''
  try {
    const response = await fetch(`/api/resume-versions/${encodeURIComponent(props.versionId)}/documents`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      // margin_mm 与预览参数同名同值，否则导出的 PDF 会和实时预览版心不一致。
      body: JSON.stringify({
        template_version_id: props.templateVersionId,
        options: {
          font_size: props.options.fontSize,
          font_family: props.options.fontFamily,
          line_height: props.options.lineHeight,
          margin_mm: props.options.marginMm,
        },
      }),
    })
    if (!response.ok) throw new Error(await readErrorMessage(response, '提交渲染失败，请稍后重试'))
    const created: DocumentRow = await response.json()
    documents.value = [created, ...documents.value.filter((item) => item.id !== created.id)]

    // 渲染是异步任务：每 1.2s 查一次，最多约 45s；超时交给用户重试，不无限轮询。
    for (let attempt = 0; attempt < 38; attempt += 1) {
      await sleep(1200)
      if (disposed) return
      const detailResponse = await fetch(`/api/documents/${created.id}`)
      if (!detailResponse.ok) throw new Error(await readErrorMessage(detailResponse, '渲染状态查询失败'))
      const detail: DocumentRow = await detailResponse.json()
      documents.value = documents.value.map((item) => (item.id === detail.id ? detail : item))
      if (detail.status === 'ready') {
        notice.value = generatedNotice(detail.page_count)
        return
      }
      if (detail.status === 'failed') throw new Error('渲染失败，请检查模板或稍后重试')
    }
    throw new Error('渲染超时，请稍后在历史记录中查看或重试')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '生成 PDF 失败'
  } finally {
    if (!disposed) generating.value = false
  }
}

function download(document: DocumentRow) {
  if (document.status !== 'ready') return
  const link = window.document.createElement('a')
  link.href = `/api/documents/${document.id}/pdf`
  link.download = ''
  link.click()
}

/**
 * 导出 Word（契约 §4）：fetch + blob 而不是直接 a[href]。
 * 导出失败（非 confirmed / 模板不存在）要能落成同页错误提示，不能让浏览器跳到一段 JSON。
 */
async function exportDocx() {
  if (!canExport.value || docxLoading.value || generating.value) return
  docxLoading.value = true
  notice.value = ''
  error.value = ''
  try {
    const response = await fetch(buildDocxUrl(props.versionId, props.templateVersionId))
    if (!response.ok) throw new Error(await readErrorMessage(response, '导出 Word 失败，请稍后重试'))
    const objectUrl = URL.createObjectURL(await response.blob())
    const link = window.document.createElement('a')
    link.href = objectUrl
    link.download = `resume-${props.resumeTitle || 'untitled'}.docx`
    link.click()
    // 立即 revoke 会让部分浏览器取消下载，延迟释放对象 URL。
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
    notice.value = 'Word 已导出，浏览器开始下载'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '导出 Word 失败'
  } finally {
    if (!disposed) docxLoading.value = false
  }
}

function statusType(status: string) {
  if (status === 'ready') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'rendering') return 'warning'
  return 'info'
}

function statusLabel(status: string) {
  return { queued: '排队中', rendering: '渲染中', ready: '已生成', failed: '失败' }[status] || status
}

function formatTime(value: string | null) {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

onMounted(loadDocuments)
onBeforeUnmount(() => {
  disposed = true
})

// 页面顶部「模板选项」复用这里的同一个弹窗与同一份选择状态：两处入口不会各开一个对话框，
// 也不会出现「顶部选了 A、导出面板还显示 B」。
defineExpose({ openPicker })
</script>

<template>
  <section class="document-panel" aria-label="导出与历史">
    <header class="panel-head">
      <h2>PDF 与 Word</h2>
      <p class="lede">生成的文件不可修改；换模板或版式请重新生成。</p>
    </header>

    <div class="template-row">
      <span class="field-label">模板</span>
      <button type="button" class="template-button" :disabled="!templates.length" @click="openPicker">
        <span class="template-name">{{ templateName || '暂无可用模板' }}</span>
        <span class="template-change">更换</span>
      </button>
    </div>

    <!-- 折叠而不是常驻：版式参数调好一次就很少动，默认让位给模板与导出动作。 -->
    <details class="fine-tune">
      <summary>
        版式微调
        <span class="summary-hint">字号 / 字体 / 行高 / 页边距</span>
      </summary>
      <div class="fields">
        <label class="field">
          <span class="field-label">正文字号</span>
          <el-select :model-value="options.fontSize" aria-label="正文字号" @update:model-value="setFontSize">
            <el-option label="紧凑（9.5pt）" :value="9.5" />
            <el-option label="标准（10.5pt）" :value="10.5" />
            <el-option label="宽松（11.5pt）" :value="11.5" />
          </el-select>
        </label>
        <label class="field">
          <span class="field-label">正文字体</span>
          <el-select :model-value="options.fontFamily" aria-label="正文字体" @update:model-value="setFontFamily">
            <el-option label="微软雅黑" value="Microsoft YaHei" />
            <el-option label="宋体" value="SimSun" />
            <el-option label="楷体" value="KaiTi" />
          </el-select>
        </label>
        <label class="field">
          <span class="field-label">行高</span>
          <el-select :model-value="options.lineHeight" aria-label="行高" @update:model-value="setLineHeight">
            <el-option label="紧凑（1.4）" :value="1.4" />
            <el-option label="标准（1.55）" :value="1.55" />
            <el-option label="宽松（1.7）" :value="1.7" />
          </el-select>
        </label>
        <div class="field">
          <span class="field-label">页边距 <span class="margin-value">{{ options.marginMm }} mm</span></span>
          <!-- 拖动中连续回传，父组件的预览防抖会收敛成一次渲染。 -->
          <div class="slider-field">
            <el-slider
              :model-value="options.marginMm"
              aria-label="页边距（毫米）"
              :min="MARGIN_MIN_MM"
              :max="MARGIN_MAX_MM"
              :step="1"
              :marks="marginMarks"
              :format-tooltip="formatMargin"
              @update:model-value="setMargin"
            />
          </div>
        </div>
      </div>
    </details>

    <div class="actions">
      <el-button type="primary" class="generate" :disabled="!canExport" :loading="generating" @click="generate">
        {{ generating ? '正在生成…' : '生成 PDF' }}
      </el-button>
      <el-button class="export-docx" :disabled="!canExport || docxLoading" :loading="docxLoading" @click="exportDocx">
        导出 Word
      </el-button>
    </div>
    <p v-if="!confirmed" class="gate-hint">确认版本后才能生成 PDF</p>

    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <el-alert v-if="error" class="inline-error" type="error" :closable="false" show-icon :title="error" />

    <div class="history">
      <div class="history-head">
        <h3>历史</h3>
        <span>投递只能引用已生成的 PDF</span>
      </div>
      <p v-if="historyLoading" class="history-loading">正在加载历史…</p>
      <el-empty v-else-if="!documents.length" :image-size="56" description="还没有生成过 PDF。" />
      <ul v-else class="doc-list">
        <li v-for="document in documents" :key="document.id" class="doc-row">
          <span class="doc-when">{{ formatTime(document.created_at) }}</span>
          <span class="doc-status"><el-tag :type="statusType(document.status)" effect="plain" size="small">{{ statusLabel(document.status) }}</el-tag></span>
          <span class="doc-pages">{{ document.page_count ? `${document.page_count} 页` : '—' }}</span>
          <span class="doc-download">
            <el-button size="small" :disabled="document.status !== 'ready'" @click="download(document)">下载 PDF</el-button>
          </span>
        </li>
      </ul>
    </div>

    <TemplatePicker
      v-model="pickerOpen"
      :templates="templates"
      :selected="pickerSelected"
      title="切换简历模板"
      @update:selected="pickerSelected = $event"
      @confirm="onTemplateConfirm"
    />
  </section>
</template>

<style scoped>
/*
 * 导出面板视觉：与简历页同一套纸面/结构线/墨色按钮，不再自带一套绿色主题变量。
 * 颜色全部走 tokens.css；Element Plus 的主色已在 element-plus.css 统一为主题色。
 */
.document-panel {
  display: grid;
  gap: 16px;
  padding: 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.panel-head h2 {
  font-size: var(--font-size-section);
  font-weight: 600;
}

.lede {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.template-row {
  display: grid;
  gap: 6px;
}

.field-label {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

/* 模板行是「当前版式 + 更换」的入口，样式等同次按钮，不做成彩色卡片。 */
.template-button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid var(--control-line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.template-button:hover:not(:disabled) {
  background: var(--ground);
}

.template-button:disabled {
  background: var(--soft);
  color: var(--muted);
  cursor: not-allowed;
}

.template-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.template-change {
  flex: none;
  color: var(--accent);
  font-size: 12px;
}

.fine-tune {
  padding-top: 12px;
  border-top: 1px solid var(--line);
}

.fine-tune > summary {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  color: var(--ink);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.summary-hint {
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}

.fields {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.field {
  display: grid;
  gap: 6px;
}

.margin-value {
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

/* 滑块刻度标签是绝对定位的，必须留出下边距，否则会和下面内容叠在一起。 */
.slider-field {
  padding-bottom: 16px;
}

.actions {
  display: grid;
  gap: 8px;
}

.generate,
.export-docx {
  width: 100%;
  margin-left: 0;
}

/* shortcut: 同页面的禁用态修补——共享样式只改背景，primary 禁用文字仍是白色，
   「生成 PDF」在未确认时几乎看不见。Lead 在 element-plus.css 统一补色后可删除本条。 */
.document-panel :deep(.el-button.is-disabled) {
  color: var(--muted);
}

.gate-hint {
  margin: -8px 0 0;
  color: var(--muted);
  font-size: 12px;
}

/* .notice 是既有的 E2E 钩子：保留类名，只换配色为确认绿。 */
.notice {
  margin: 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--state-ok-bg);
  color: var(--positive);
  font-size: 12px;
}

.inline-error {
  margin: 0;
}

.history {
  padding-top: 16px;
  border-top: 1px solid var(--line);
}

.history-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 4px;
}

.history-head h3 {
  font-size: 14px;
  font-weight: 600;
}

.history-head span {
  color: var(--muted);
  font-size: 12px;
}

.history-loading {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

/* 窄栏里用两行网格：一行时间/状态，一行页数/下载，避免五个控件挤成一条。
   状态由标签文字表达，不再用彩色圆点单独表示（规范 §3.1）。 */
.doc-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas:
    "when status"
    "pages download";
  align-items: center;
  gap: 4px 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--row-line);
}

.doc-row:last-child {
  border-bottom: 0;
}

.doc-when {
  grid-area: when;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.doc-status {
  grid-area: status;
  justify-self: end;
}

.doc-pages {
  grid-area: pages;
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.doc-download {
  grid-area: download;
  justify-self: end;
}
</style>
