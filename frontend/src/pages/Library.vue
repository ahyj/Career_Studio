<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElAlert, ElButton, ElDialog, ElDrawer, ElEmpty, ElInput, ElMessage, ElMessageBox, ElSkeleton, ElTag } from 'element-plus'
import { canGenerateResumeDraft } from './libraryDraft'

/** 资料库：上传 md/docx/pdf，查看提取状态与文本；正文不直接进列表响应。 */
type FileRow = {
  id: string
  filename: string
  mime_type: string
  size: number
  created_at: string
  text_status: string
  text_error: string | null
}
type TaskRow = { id: string; kind: string; status: string; attempt: number; error_code: string | null; created_at: string }

const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const notice = ref('')
const files = ref<FileRow[]>([])
const uploading = ref(false)
const input = ref<HTMLInputElement>()
const dialogVisible = ref(false)
const dialogTitle = ref('')
const dialogText = ref('')
const dialogLoading = ref(false)
const dialogWarnings = ref<Array<{ text?: string; page?: number; score?: number; reason?: string }>>([])
const dialogKind = ref('')
const dialogSaving = ref(false)
const dialogFileId = ref('')
const draftLoading = ref(false)
const draftError = ref('')
const router = useRouter()
const tasks = ref<TaskRow[]>([])
const taskDrawer = ref(false)

async function message(response: Response, fallback: string) {
  try {
    const body = await response.json()
    return typeof body?.detail?.message === 'string' ? body.detail.message : fallback
  } catch {
    return fallback
  }
}

async function loadTasks() {
  try {
    const response = await fetch('/api/tasks?limit=20')
    if (response.ok) tasks.value = await response.json()
  } catch {
    // 任务列表是辅助信息，失败不打断资料库主流程。
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const response = await fetch('/api/files')
    if (!response.ok) throw new Error(await message(response, '资料库加载失败'))
    files.value = await response.json()
    state.value = files.value.length ? 'success' : 'empty'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '资料库加载失败'
  }
}

async function upload(file: File) {
  uploading.value = true
  error.value = ''
  notice.value = ''
  try {
    const buffer = await file.arrayBuffer()
    const response = await fetch('/api/files', {
      method: 'POST',
      headers: { 'x-filename': file.name, 'content-type': 'application/octet-stream' },
      body: buffer,
    })
    if (!response.ok) throw new Error(await message(response, '上传失败，请检查文件类型与大小'))
    notice.value = `已上传「${file.name}」，提取状态见列表`
    await load()
    await loadTasks()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '上传失败'
  } finally {
    uploading.value = false
    if (input.value) input.value.value = ''
  }
}

function onPick(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  if (file) void upload(file)
}

async function viewText(row: FileRow, kind: string = '') {
  dialogTitle.value = row.filename
  dialogFileId.value = row.id
  dialogText.value = ''
  dialogWarnings.value = []
  draftError.value = ''
  // 先清掉上一次的类型，避免本次读取失败时沿用旧 kind 误显示 OCR 操作。
  dialogKind.value = ''
  dialogVisible.value = true
  dialogLoading.value = true
  try {
    const response = await fetch(`/api/files/${row.id}/text${kind ? `?kind=${encodeURIComponent(kind)}` : ''}`)
    if (!response.ok) throw new Error(await message(response, '提取文本不可用'))
    const body = await response.json()
    dialogText.value = body.text || '（没有提取到文本）'
    dialogWarnings.value = Array.isArray(body.warnings) ? body.warnings : []
    dialogKind.value = typeof body.kind === 'string' ? body.kind : ''
  } catch (cause) {
    dialogText.value = cause instanceof Error ? cause.message : '读取失败'
  } finally {
    dialogLoading.value = false
  }
}

/** 保存人工校正后的 OCR 文本；追加新版本，不覆盖原始识别记录。 */
async function saveOcrText() {
  if (!dialogKind.value || dialogSaving.value) return
  dialogSaving.value = true
  try {
    const response = await fetch(`/api/files/${dialogFileId.value}/text`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ text: dialogText.value }),
    })
    if (!response.ok) throw new Error(await message(response, '校正文本保存失败'))
    dialogWarnings.value = []
    ElMessage.success('校正文本已保存')
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '校正文本保存失败'
  } finally {
    dialogSaving.value = false
  }
}

/**
 * 从当前 OCR 文本生成简历草稿：后端只读 OCR 文本并新建 draft，不改原文件。
 * 成功后直接打开简历页对应版本，用户仍需自行核对事实再确认。
 */
async function generateDraft() {
  if (draftLoading.value) return
  draftLoading.value = true
  draftError.value = ''
  try {
    const response = await fetch(`/api/files/${dialogFileId.value}/resume-draft`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: '{}',
    })
    if (!response.ok) throw new Error(await message(response, '生成简历草稿失败'))
    const body = await response.json()
    const resumeId = typeof body?.resume_id === 'string' ? body.resume_id : ''
    if (!resumeId) throw new Error('生成简历草稿失败：响应缺少简历 id')
    const itemCount = Number(body?.item_count ?? 0)
    const warnings = Array.isArray(body?.warnings) ? body.warnings.length : 0
    ElMessage.success(warnings ? `草稿已生成，共 ${itemCount} 条；有 ${warnings} 处需核对` : `草稿已生成，共 ${itemCount} 条`)
    dialogVisible.value = false
    // 编辑页是 /resumes/{id}；带上版本直接打开新草稿，省去用户再选版本。
    await router.push({
      path: `/resumes/${resumeId}`,
      query: {
        ...(typeof body?.version_id === 'string' ? { version_id: body.version_id } : {}),
      },
    })
  } catch (cause) {
    draftError.value = cause instanceof Error ? cause.message : '生成简历草稿失败'
  } finally {
    draftLoading.value = false
  }
}

/** 图片/扫描 PDF 走 OCR 任务；上传图片时后端已自动排队，这里用于扫描 PDF/重跑。 */
async function startOcr(row: FileRow) {
  try {
    const response = await fetch(`/api/files/${row.id}/ocr`, { method: 'POST' })
    if (!response.ok) throw new Error(await message(response, 'OCR 任务创建失败'))
    notice.value = `已提交「${row.filename}」OCR，完成后可查看 OCR 文本`
    await loadTasks()
    window.setTimeout(() => { void load(); void loadTasks() }, 1500)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'OCR 任务创建失败'
  }
}

/** 删除文件（软删除进回收站）；成功后重拉列表，提取状态等派生信息一并刷新。 */
async function removeFile(row: FileRow) {
  try {
    await ElMessageBox.confirm(`删除「${row.filename}」后将进入回收站，可在回收站恢复。`, '删除文件', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  try {
    const response = await fetch(`/api/files/${row.id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error(await message(response, '删除失败，请稍后重试'))
    ElMessage.success('文件已删除，可在回收站恢复')
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败'
  }
}

function formatSize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function formatDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

/** 文件类型只看扩展名与 MIME，纯展示标签；上传校验仍在后端。 */
function typeLabel(row: FileRow) {
  const name = row.filename.toLowerCase()
  if (name.endsWith('.pdf') || row.mime_type === 'application/pdf') return 'PDF'
  if (name.endsWith('.docx') || row.mime_type.includes('wordprocessingml')) return 'Word'
  if (name.endsWith('.md') || row.mime_type.includes('markdown')) return 'Markdown'
  return '其他'
}

function textLabel(status: string) {
  return { succeeded: '已提取', failed: '提取失败', pending: '待提取' }[status] || status
}

/** 提取状态标签：文字表达状态，颜色只做辅助（ok/warn/中性）。 */
function textPill(status: string) {
  if (status === 'succeeded') return 'pill ok'
  if (status === 'failed') return 'pill warn'
  return 'pill'
}

function kindLabel(kind: string) {
  return { extract_file: '文件提取', ocr: 'OCR 识别', ai_run: 'AI 运行', document_render: 'PDF 渲染' }[kind] || kind
}

function statusType(status: string) {
  if (status === 'succeeded') return 'success' as const
  if (status === 'failed' || status === 'cancelled') return 'danger' as const
  if (status === 'running') return 'warning' as const
  return 'info' as const
}

function statusLabel(status: string) {
  return { queued: '排队中', running: '运行中', succeeded: '成功', failed: '失败', cancelled: '已取消' }[status] || status
}

onMounted(() => {
  void load()
  void loadTasks()
})
</script>

<template>
  <section class="library">
    <header class="page-head">
      <div>
        <h1>资料库</h1>
        <p class="lede">保留原始材料，把可核对的经历整理进简历。上传后在本机提取文本，扫描 PDF 可走 OCR；原文件不发送给 AI。</p>
      </div>
      <div class="actions">
        <span v-if="files.length" class="pill">{{ files.length }} 个文件</span>
      </div>
    </header>

    <!-- 材料添加区：类型与限制写在按钮上方，用户不用猜能传什么。 -->
    <section class="panel panel-pad upload-panel" aria-labelledby="upload-heading">
      <div class="upload-copy">
        <h2 id="upload-heading">添加材料</h2>
        <p>支持 PDF、Word（.docx）与 Markdown（.md），单个文件 ≤ 10 MB。扩展名、MIME 与文件结构都会校验；提取失败的原文仍保留在列表中。</p>
      </div>
      <div class="upload-actions">
        <input ref="input" class="hidden-input" type="file" accept=".md,.docx,.pdf" @change="onPick" />
        <el-button :disabled="!tasks.length" :title="tasks.length ? '' : '上传并提取后才会产生任务记录'" @click="taskDrawer = true">任务记录</el-button>
        <el-button type="primary" :loading="uploading" @click="input?.click()">选择文件</el-button>
      </div>
    </section>

    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <!-- 加载失败的说明留在列表内，这里只显示上传/删除等操作错误，避免同一句话出现两次。 -->
    <el-alert v-if="error && state !== 'error'" type="error" :closable="false" show-icon :title="error" class="page-alert" />

    <section class="panel list-panel">
      <div class="panel-pad">
        <div class="panelhead">
          <div>
            <h2>全部材料</h2>
            <p v-if="files.length">按上传时间排列；提取状态来自本地任务，不展示文件正文。</p>
          </div>
        </div>

        <el-skeleton v-if="state === 'loading'" :rows="5" animated />
        <div v-else-if="state === 'error'" class="state-error" role="alert">
          <p class="state-error-title">资料列表暂时无法读取</p>
          <p class="note">{{ error }}</p>
          <el-button @click="load">重新加载</el-button>
        </div>
        <div v-else-if="state === 'empty'" class="empty">
          <h2>还没有材料</h2>
          <p>从一份已有简历、项目记录或岗位要求开始；提取后的文本可以引用到简历里。</p>
          <el-button type="primary" @click="input?.click()">上传第一个文件</el-button>
        </div>

        <ul v-else class="file-list">
          <li v-for="row in files" :key="row.id" class="file-row">
            <div class="file-main">
              <strong>{{ row.filename }}</strong>
              <small>{{ formatDate(row.created_at) }} · {{ formatSize(row.size) }}</small>
            </div>
            <div class="file-flags">
              <span class="file-type">{{ typeLabel(row) }}</span>
              <span :class="textPill(row.text_status)">{{ textLabel(row.text_status) }}</span>
            </div>
            <div class="file-actions">
              <el-button v-if="row.filename.toLowerCase().endsWith('.pdf')" size="small" type="primary" plain @click="startOcr(row)">OCR 识别</el-button>
              <el-button v-if="row.filename.toLowerCase().endsWith('.pdf')" size="small" @click="viewText(row, 'ocr')">OCR 文本</el-button>
              <el-button size="small" :disabled="row.text_status === 'failed'" @click="viewText(row)">查看文本</el-button>
              <el-button size="small" type="danger" plain @click="removeFile(row)">删除</el-button>
            </div>
          </li>
        </ul>
      </div>
    </section>

    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="min(760px, 92vw)">
      <el-skeleton v-if="dialogLoading" :rows="6" animated />
      <template v-else>
        <el-alert v-if="dialogKind === 'ocr'" type="warning" :closable="false" show-icon title="OCR 结果仅供参考，请逐字校正后再用于简历" class="ocr-warning" />
        <el-alert v-if="dialogWarnings.length" type="warning" :closable="false" show-icon :title="`有 ${dialogWarnings.length} 行需要重点校对`" class="ocr-warning" />
        <el-input v-if="dialogKind === 'ocr'" v-model="dialogText" type="textarea" :rows="18" class="ocr-textarea" />
        <pre v-else class="text-body">{{ dialogText }}</pre>
        <p v-if="draftError" class="draft-error" role="alert">{{ draftError }}</p>
      </template>
      <template #footer>
        <el-button @click="dialogVisible = false">关闭</el-button>
        <el-button v-if="dialogKind === 'ocr' && !dialogLoading" type="primary" :loading="dialogSaving" @click="saveOcrText">保存校正</el-button>
        <el-button
          v-if="!dialogLoading && canGenerateResumeDraft(dialogTitle, dialogKind)"
          type="primary"
          plain
          :loading="draftLoading"
          @click="generateDraft"
        >
          生成简历草稿
        </el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="taskDrawer" title="最近任务" size="420px">
      <p class="drawer-hint">上传提取、AI 运行、PDF 渲染共用任务系统；这里只展示状态，不展示正文。</p>
      <el-empty v-if="!tasks.length" description="还没有任务记录。" />
      <ul v-else class="task-list">
        <li v-for="task in tasks" :key="task.id">
          <div>
            <strong>{{ kindLabel(task.kind) }}</strong>
            <small>{{ formatDate(task.created_at) }} · 尝试 {{ task.attempt }}{{ task.error_code ? ` · ${task.error_code}` : '' }}</small>
          </div>
          <el-tag :type="statusType(task.status)" effect="plain" size="small">{{ statusLabel(task.status) }}</el-tag>
        </li>
      </ul>
    </el-drawer>
  </section>
</template>

<style scoped>
/* 添加材料：虚线区仍是“投放”的隐喻，但不再用绿色底，改成浅灰工作台。 */
.upload-panel { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 16px; border-style: dashed; background: var(--surface); }
.upload-copy h2 { font-size: var(--font-size-section); }
.upload-copy p { margin-top: 8px; color: var(--muted); font-size: 13px; max-width: 68ch; }
.upload-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
/* 禁用态仍要可读：Element 默认禁用字色对比不足，这里改成次要文字色。 */
.upload-actions :deep(.el-button.is-disabled) { background: var(--soft); border-color: var(--control-line); color: var(--muted); }
.hidden-input { display: none; }

.notice { margin: 0 0 14px; padding: 9px 12px; border-radius: var(--radius-sm); background: var(--state-ok-bg); color: var(--positive); font-size: 13px; }
.page-alert { margin-bottom: 14px; }

/* 列表：文件名占主列，类型与提取状态一组，操作用次按钮；窄屏只换行，不横向滚动。 */
.file-list { list-style: none; margin: 0; padding: 0; }
.file-row {
  display: grid; grid-template-columns: minmax(0, 1fr) 168px auto;
  align-items: center; gap: 12px; padding: 14px 0; border-top: 1px solid var(--row-line);
}
.file-main { display: grid; gap: 3px; min-width: 0; }
.file-main strong { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.file-main small { color: var(--muted); font-size: 12px; }
.file-flags { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.file-type { color: var(--muted); font-size: 12px; min-width: 44px; }
.file-actions { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }

.state-error { display: grid; gap: 8px; justify-items: start; padding: 20px; border-radius: var(--radius-sm); background: var(--soft); }
.state-error-title { font-weight: 600; }
.drawer-hint { margin-bottom: 12px; color: var(--muted); font-size: 12.5px; line-height: 1.6; }
.task-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.task-list li { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 12px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.task-list strong { display: block; font-size: 13px; }
.task-list small { color: var(--muted); font-size: 12px; }

/* 提取正文：文档文字用界面字体，不用等宽字体制造“技术感”（规范 §3.2）。 */
.text-body {
  margin: 0; max-height: 60vh; overflow: auto; padding: 14px;
  border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--soft);
  white-space: pre-wrap; word-break: break-word;
  font-family: var(--font); font-size: 13px; line-height: 1.7;
}
.ocr-warning { margin-bottom: 10px; }
.draft-error { margin-top: 10px; color: var(--warn); font-size: 12.5px; line-height: 1.5; }
.ocr-textarea :deep(.el-textarea__inner) { font-family: var(--font); font-size: 13px; line-height: 1.7; }

@media (max-width: 900px) {
  .upload-panel { flex-direction: column; align-items: flex-start; }
  .file-row { grid-template-columns: minmax(0, 1fr) auto; }
  .file-actions { grid-column: 1 / -1; justify-content: flex-start; }
}
@media (max-width: 680px) {
  .page-head { flex-direction: column; align-items: flex-start; }
  .page-head h1 { font-size: var(--font-size-page-title-mobile); }
  .page-head .actions { justify-content: flex-start; }
  .file-row { grid-template-columns: 1fr; }
  .file-main strong { white-space: normal; overflow-wrap: anywhere; }
}
</style>
