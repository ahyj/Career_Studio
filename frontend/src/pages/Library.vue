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
    // 简历页已支持 resume_id/version_id 查询参数；带上版本直接打开新草稿，省去用户再选版本。
    await router.push({
      path: '/resumes',
      query: {
        resume_id: resumeId,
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

function textType(status: string) {
  if (status === 'succeeded') return 'success'
  if (status === 'failed') return 'danger'
  return 'info'
}

function textLabel(status: string) {
  return { succeeded: '已提取', failed: '提取失败', pending: '待提取' }[status] || status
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
        <p class="kicker">资料库</p>
        <h1>把原始材料放进来，提取成可引用的事实</h1>
        <p class="lede">支持 Markdown / DOCX / PDF；上传后本地提取文本，扫描 PDF 可走 OCR，原文件保存在本机存储，不发送给 AI。</p>
      </div>
      <el-tag v-if="files.length" effect="plain" round>{{ files.length }} 个文件</el-tag>
    </header>

    <section class="upload-panel">
      <div>
        <strong>上传材料</strong>
        <p>单个文件 ≤ 10 MB；扩展名、MIME 与文件结构都会校验。</p>
      </div>
      <input ref="input" class="hidden-input" type="file" accept=".md,.docx,.pdf" @change="onPick" />
      <div class="upload-actions">
        <el-button :disabled="!tasks.length" @click="taskDrawer = true">任务记录</el-button>
        <el-button type="primary" :loading="uploading" @click="input?.click()">选择文件</el-button>
      </div>
    </section>

    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" />

    <el-skeleton v-if="state === 'loading'" :rows="5" animated />
    <el-empty v-else-if="state === 'empty'" description="还没有上传材料。">
      <el-button type="primary" @click="input?.click()">上传第一个文件</el-button>
    </el-empty>

    <ul v-else class="file-list">
      <li v-for="row in files" :key="row.id" class="file-row">
        <span class="file-mark" :class="row.text_status" aria-hidden="true" />
        <div class="file-main">
          <strong>{{ row.filename }}</strong>
          <small>{{ row.mime_type }} · {{ formatSize(row.size) }} · {{ formatDate(row.created_at) }}</small>
        </div>
        <el-tag :type="textType(row.text_status)" effect="plain" size="small">{{ textLabel(row.text_status) }}</el-tag>
        <div class="file-actions">
          <el-button v-if="row.filename.toLowerCase().endsWith('.pdf')" size="small" type="primary" plain @click="startOcr(row)">OCR 识别</el-button>
          <el-button v-if="row.filename.toLowerCase().endsWith('.pdf')" size="small" @click="viewText(row, 'ocr')">OCR 文本</el-button>
          <el-button size="small" :disabled="row.text_status === 'failed'" @click="viewText(row)">查看文本</el-button>
          <el-button size="small" type="danger" plain @click="removeFile(row)">删除</el-button>
        </div>
      </li>
    </ul>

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
.library { max-width: 980px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 22px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: 0.14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(24px, 3vw, 32px); line-height: 1.3; color: #1f2d26; }
.lede { margin: 10px 0 0; color: #5d6d63; max-width: 46em; line-height: 1.6; }
.upload-panel { display: flex; align-items: center; justify-content: space-between; gap: 18px; padding: 18px 20px; border: 1px dashed #b9cbc0; border-radius: 10px; background: #f7fbf8; margin-bottom: 16px; }
.upload-panel strong { color: #22302a; }
.upload-panel p { margin: 4px 0 0; color: #7a8a80; font-size: 12.5px; }
.hidden-input { display: none; }
.upload-actions { display: flex; gap: 10px; }
.drawer-hint { margin: 0 0 12px; color: #7a8a80; font-size: 12.5px; line-height: 1.6; }
.task-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.task-list li { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 12px; border: 1px solid #e4eae5; border-radius: 8px; }
.task-list strong { display: block; font-size: 13px; color: #22302a; }
.task-list small { color: #7a8a80; font-size: 12px; }
.notice { margin: 0 0 12px; padding: 8px 10px; border-radius: 6px; background: #eaf5ee; color: #1f5a42; font-size: 13px; }
.file-list { list-style: none; margin: 14px 0 0; padding: 0; border-top: 1px solid #dbe3dc; }
.file-row { display: grid; grid-template-columns: 10px minmax(0, 1fr) auto auto; align-items: center; gap: 14px; padding: 13px 4px; border-bottom: 1px solid #e4eae5; }
.file-mark { width: 8px; height: 8px; border-radius: 50%; background: #a7b5ab; }
.file-mark.succeeded { background: #2f7d5b; }
.file-mark.failed { background: #b4552d; }
.file-main { display: grid; gap: 2px; min-width: 0; }
.file-actions { display: flex; gap: 8px; }
.file-main strong { color: #22302a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.file-main small { color: #7a8a80; font-size: 12px; }
.text-body { margin: 0; max-height: 60vh; overflow: auto; padding: 14px; border-radius: 6px; background: #f6f8f6; color: #2d3e34; white-space: pre-wrap; word-break: break-word; font-family: "Cascadia Code", Consolas, monospace; font-size: 12.5px; line-height: 1.6; }
.ocr-warning { margin-bottom: 10px; }
.draft-error { margin: 10px 0 0; color: #8e302d; font-size: 12.5px; line-height: 1.5; }
.ocr-textarea :deep(.el-textarea__inner) { font-family: "Cascadia Code", Consolas, monospace; font-size: 12.5px; line-height: 1.6; }
@media (max-width: 720px) { .page-head { flex-direction: column; } .upload-panel { flex-direction: column; align-items: flex-start; } .file-row { grid-template-columns: 10px minmax(0, 1fr) auto; } .file-actions { grid-column: 2 / -1; justify-self: end; } }
</style>
