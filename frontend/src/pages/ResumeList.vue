<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElButton, ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu, ElInput, ElMessage, ElMessageBox } from 'element-plus'
import TemplatePicker from '../components/TemplatePicker.vue'

/**
 * 我的简历列表（原简历页的空态 + 简历列表）。
 *
 * 为什么把列表与编辑器拆成两个路由：编辑页是长表单工作台，日常入口应该先看“我有哪几份简历”；
 * 直接打开草稿会让用户每次都要先退出编辑。列表点击「编辑」才进入 /resumes/:id。
 *
 * 空态：保留原来的三步引导与新建简历；新增「上传简历」（只收 PDF），
 * 上传后按文件名命名草稿（后端 resume-draft 接受 title 覆盖），不自动确认。
 */
type ResumeItem = { item_type: string; data: Record<string, unknown> }
type ResumeVersion = {
  id: string
  number: number
  status: string
  title: string
  created_at: string
  updated_at?: string | null
  items: ResumeItem[]
}
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type TemplateOption = { template_id: string; name: string; description: string; version_id: string; number: number; layout: string }

const router = useRouter()
const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const resumes = ref<Resume[]>([])
const templates = ref<TemplateOption[]>([])
const title = ref('我的简历')
const uploading = ref(false)
const creating = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const pickerVisible = ref(false)
const pickerSelected = ref('')
const renameVisible = ref(false)
const renameTarget = ref<Resume | null>(null)
const renameTitle = ref('')
const busyId = ref('')

function latestVersion(resume: Resume): ResumeVersion | undefined {
  return resume.versions.reduce((latest: ResumeVersion | undefined, version) => (!latest || version.number > latest.number ? version : latest), undefined)
}

/** 列表时间取最新版本的 updated_at，旧数据没有时退回 created_at。 */
function lastModified(resume: Resume) {
  const version = latestVersion(resume)
  return version?.updated_at || version?.created_at || ''
}
function formatTime(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function versionLabel(resume: Resume) {
  const version = latestVersion(resume)
  if (!version) return ''
  return `V${version.number} · ${version.status === 'confirmed' ? '已确认' : '草稿'}`
}

/** 缩略图：用服务端模板 HTML 预览按 A4 比例缩放；模板取该版本 layout 里保存的选择。 */
function previewUrl(resume: Resume) {
  const version = latestVersion(resume)
  if (!version) return 'about:blank'
  const layout = version.items.find((item) => item.item_type === 'layout')
  const chosen = layout && typeof layout.data.template_version_id === 'string' ? layout.data.template_version_id : ''
  const query = chosen ? `?template_version_id=${encodeURIComponent(chosen)}` : ''
  return `/api/resume-versions/${version.id}/preview${query}`
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const [resumeResponse, templateResponse] = await Promise.all([fetch('/api/resumes'), fetch('/api/templates')])
    if (!resumeResponse.ok) throw new Error('简历列表加载失败，请检查网络后重试')
    resumes.value = await resumeResponse.json()
    templates.value = templateResponse.ok ? await templateResponse.json() : []
    state.value = resumes.value.length ? 'success' : 'empty'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '简历列表加载失败'
  }
}

/** 新建：先选模板，再建简历并把模板写进 layout 条目，最后进入编辑页。 */
function openCreate() {
  if (!templates.value.length) {
    ElMessage.warning('模板还没加载好，请稍后重试')
    return
  }
  pickerSelected.value = templates.value[0]?.version_id || ''
  pickerVisible.value = true
}

async function onPickerConfirm(templateVersionId: string) {
  pickerVisible.value = false
  if (!templateVersionId || creating.value) return
  creating.value = true
  try {
    const response = await fetch('/api/resumes', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ title: title.value.trim() || '我的简历' }),
    })
    if (!response.ok) throw new Error('创建简历失败，请检查网络后重试')
    const created: Resume = await response.json()
    const version = created.versions[0]
    if (!version) throw new Error('创建简历失败：没有返回初始版本')
    // 模板选择是版本条目（layout），创建时一并写入；否则刷新后会回到默认模板。
    const items = [
      { item_type: 'basics', data: { name: '' }, position: 0, visible: true },
      { item_type: 'layout', data: { section_order: [], template_version_id: templateVersionId }, position: 1, visible: true },
    ]
    const saved = await fetch(`/api/resume-versions/${version.id}/items`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ revision: version.revision, items }),
    })
    if (!saved.ok) throw new Error('创建简历失败：模板选择没有保存成功')
    await router.push(`/resumes/${created.id}`)
  } catch (cause) {
    ElMessage.error(cause instanceof Error ? cause.message : '创建简历失败')
  } finally {
    creating.value = false
  }
}

/** 从简历页上传 PDF：先上传文件，再让后端把提取文本结构化成草稿；名字用文件名。 */
async function onPickFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!/\.pdf$/i.test(file.name)) {
    ElMessage.warning('只支持 PDF 文件')
    return
  }
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.warning('PDF 不能超过 10 MB')
    return
  }
  uploading.value = true
  error.value = ''
  try {
    const buffer = await file.arrayBuffer()
    // 文件名放进 header 前做百分号编码：中文文件名直接放 HTTP header 会触发浏览器编码错误。
    const uploaded = await fetch('/api/files', {
      method: 'POST',
      headers: { 'x-filename': encodeURIComponent(file.name), 'content-type': 'application/octet-stream' },
      body: buffer,
    })
    if (!uploaded.ok) throw new Error('上传失败，请确认是有效的 PDF 文件')
    const fileRow: { id: string } = await uploaded.json()
    const name = file.name.replace(/\.pdf$/i, '')
    const draft = await fetch(`/api/files/${fileRow.id}/resume-draft?title=${encodeURIComponent(name)}`, { method: 'POST' })
    if (!draft.ok) {
      const body = await draft.json().catch(() => null)
      const code = typeof body?.detail?.code === 'string' ? body.detail.code : ''
      if (code === 'resume_text_empty' || code === 'resume_structure_empty') {
        throw new Error('这个 PDF 没有可提取的文字；扫描版可先到「资料库」上传并 OCR，再生成简历草稿')
      }
      throw new Error('PDF 解析失败，请稍后重试')
    }
    const result: { resume_id: string; item_count: number; warnings?: string[] } = await draft.json()
    await load()
    ElMessage.success(`已导入「${name}」，共 ${result.item_count} 条内容；请打开编辑核对`)
    if (result.resume_id) await router.push(`/resumes/${result.resume_id}`)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '上传简历失败'
  } finally {
    uploading.value = false
  }
}

function openEditor(resume: Resume) {
  void router.push(`/resumes/${resume.id}`)
}

/** 卡片右上角更多操作：复制一份草稿 / 重命名 / 软删除（删除前二次确认）。 */
async function onCardCommand(command: string, resume: Resume) {
  if (command === 'copy') await copyResume(resume)
  else if (command === 'rename') openRename(resume)
  else if (command === 'delete') await deleteResume(resume)
}

async function copyResume(resume: Resume) {
  if (busyId.value) return
  busyId.value = resume.id
  try {
    const response = await fetch(`/api/resumes/${resume.id}/copy`, { method: 'POST' })
    if (!response.ok) throw new Error('复制失败，请稍后重试')
    await load()
    ElMessage.success('已复制一份简历')
  } catch (cause) {
    ElMessage.error(cause instanceof Error ? cause.message : '复制失败')
  } finally {
    busyId.value = ''
  }
}

function openRename(resume: Resume) {
  renameTarget.value = resume
  renameTitle.value = resume.title
  renameVisible.value = true
}

async function submitRename() {
  const resume = renameTarget.value
  const title = renameTitle.value.trim()
  if (!resume || !title) {
    ElMessage.warning('简历名称不能为空')
    return
  }
  busyId.value = resume.id
  try {
    const response = await fetch(`/api/resumes/${resume.id}`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ title }),
    })
    if (!response.ok) throw new Error('重命名失败，请稍后重试')
    renameVisible.value = false
    await load()
    ElMessage.success('已重命名')
  } catch (cause) {
    ElMessage.error(cause instanceof Error ? cause.message : '重命名失败')
  } finally {
    busyId.value = ''
  }
}

async function deleteResume(resume: Resume) {
  try {
    await ElMessageBox.confirm(`删除「${resume.title || '未命名简历'}」后将进入回收站，可在回收站恢复。`, '删除简历', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  busyId.value = resume.id
  try {
    const response = await fetch(`/api/resumes/${resume.id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error('删除失败，请稍后重试')
    await load()
    ElMessage.success('简历已删除，可在回收站恢复')
  } catch (cause) {
    ElMessage.error(cause instanceof Error ? cause.message : '删除失败')
  } finally {
    busyId.value = ''
  }
}

onMounted(load)
</script>

<template>
  <section class="resume-list-page">
    <header class="page-head">
      <div>
        <h1>{{ state === 'empty' ? '把经历写成事实，让版式替你说话' : '我的简历' }}</h1>
        <p class="lede">
          {{
            state === 'empty'
              ? '选一套版式，把经历按模块填进去；右侧就是导出时的样子，确认之后版本只读、可复现。'
              : '这里保存多份简历与历史版本；点「编辑」进入编辑工作台，确认后的版本只读、可复现。'
          }}
        </p>
      </div>
      <div v-if="state === 'success'" class="actions">
        <el-button :loading="uploading" @click="fileInput?.click()">上传简历</el-button>
        <el-button type="primary" :loading="creating" @click="openCreate">新建简历</el-button>
      </div>
    </header>

    <input ref="fileInput" class="hidden-file" type="file" accept=".pdf,application/pdf" @change="onPickFile" />

    <p v-if="state === 'loading'" class="notice" role="status">正在加载简历…</p>
    <el-alert v-else-if="state === 'error'" class="page-error" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <div v-else-if="state === 'empty'" class="empty-card">
      <ol class="steps" aria-label="三步开始">
        <li class="step">
          <span class="step-no" aria-hidden="true">1</span>
          <div>
            <strong>选一套版式</strong>
            <p>多套模板共用同一份内容；之后随时能换，不改文字与排序。</p>
          </div>
        </li>
        <li class="step">
          <span class="step-no" aria-hidden="true">2</span>
          <div>
            <strong>按模块填内容</strong>
            <p>基础信息按字段添加；个人简介、工作经历等模块自己决定要不要。</p>
          </div>
        </li>
        <li class="step">
          <span class="step-no" aria-hidden="true">3</span>
          <div>
            <strong>核对并确认</strong>
            <p>确认是不可撤销的事实闸门；确认后才能生成 PDF 或导出 Word。</p>
          </div>
        </li>
      </ol>
      <div class="empty-form">
        <label class="empty-field">
          <span class="field-label">简历标题</span>
          <el-input v-model="title" maxlength="60" placeholder="例如 后端工程师-张明" aria-label="简历标题" @keyup.enter="openCreate" />
        </label>
        <div class="empty-actions">
          <el-button type="primary" size="large" :loading="creating" @click="openCreate">新建简历</el-button>
          <el-button size="large" :loading="uploading" @click="fileInput?.click()">上传简历</el-button>
        </div>
      </div>
      <p class="empty-foot">新建会先请你选模板；上传只支持 PDF，会按文件名创建一份未确认的草稿。</p>
    </div>

    <template v-else-if="state === 'success'">
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <div class="resume-grid">
        <article v-for="resume in resumes" :key="resume.id" class="resume-card">
          <el-dropdown class="card-menu" trigger="click" @command="onCardCommand($event, resume)">
            <button type="button" class="card-menu-btn" :disabled="busyId === resume.id" aria-label="更多简历操作">⋯</button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="copy">复制</el-dropdown-item>
                <el-dropdown-item command="rename">重命名</el-dropdown-item>
                <el-dropdown-item command="delete" divided><span class="menu-danger">删除</span></el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <div class="thumb" aria-hidden="true">
            <iframe :src="previewUrl(resume)" title="" tabindex="-1" loading="lazy" sandbox="" />
          </div>
          <div class="resume-meta">
            <h2>{{ resume.title || '未命名简历' }}</h2>
            <p class="muted">{{ versionLabel(resume) }} · 最后修改 {{ formatTime(lastModified(resume)) }}</p>
          </div>
          <el-button size="small" @click="openEditor(resume)">编辑</el-button>
        </article>
      </div>
      <p v-if="!resumes.length" class="muted">还没有简历。</p>
    </template>

    <!-- 重命名弹窗：确认后只改列表显示名。 -->
    <el-dialog v-model="renameVisible" title="重命名简历" width="min(420px, 92vw)">
      <el-input v-model="renameTitle" maxlength="200" placeholder="简历名称" @keyup.enter="submitRename" />
      <template #footer>
        <el-button @click="renameVisible = false">取消</el-button>
        <el-button type="primary" :loading="Boolean(busyId)" @click="submitRename">保存</el-button>
      </template>
    </el-dialog>

    <TemplatePicker
      v-model="pickerVisible"
      v-model:selected="pickerSelected"
      :templates="templates"
      title="选一套简历模板"
      confirm-text="用这套模板新建"
      @confirm="onPickerConfirm"
    />
  </section>
</template>

<style scoped>
.resume-list-page { min-height: 60vh; }
.hidden-file { display: none; }

/* ===== 空态：沿用原简历页的三步引导，新增「上传简历」入口 ===== */
.empty-card { padding: 32px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); max-width: 860px; }
.steps { display: grid; gap: 18px; margin: 0 0 28px; padding: 0; list-style: none; }
.step { display: flex; gap: 14px; }
.step-no { display: grid; place-items: center; flex: 0 0 28px; width: 28px; height: 28px; border: 1px solid var(--line); border-radius: 50%; color: var(--muted); font-size: 12px; }
.step strong { display: block; font-size: 15px; }
.step p { margin-top: 3px; color: var(--muted); font-size: 13px; }
.empty-form { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.empty-field { display: grid; gap: 6px; flex: 1 1 280px; max-width: 420px; }
.empty-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.empty-foot { margin-top: 14px; color: var(--muted); font-size: 12px; }

/* ===== 列表：缩略图 + 名称 + 最后修改 + 一个编辑按钮 ===== */
.resume-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 16px; }
.resume-card {
  position: relative;
  display: grid; grid-template-columns: 96px minmax(0, 1fr); grid-template-rows: auto auto;
  gap: 8px 14px; align-items: center;
  padding: 16px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface);
}

/* 右上角更多菜单：三个点，不抢「编辑」主按钮。 */
.card-menu {
  position: absolute;
  top: 8px;
  right: 10px;
  z-index: 1;
}

.card-menu-btn {
  width: 26px;
  height: 26px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}

.card-menu-btn:hover {
  background: var(--soft);
  color: var(--ink);
}

/* 菜单里的删除用红色，和普通操作区分。 */
.menu-danger {
  color: #8e302d;
}
.thumb {
  grid-row: 1 / span 2;
  width: 96px; height: 136px; overflow: hidden;
  border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface);
}
/* 96 / 794 ≈ 0.1209：iframe 里是完整 A4 页面，按比例缩成缩略图；禁用交互避免嵌套滚动。 */
.thumb iframe { width: 794px; height: 1123px; border: 0; transform: scale(0.1209); transform-origin: top left; pointer-events: none; }
.resume-meta { min-width: 0; align-self: start; }
.resume-meta h2 { font-size: 15px; overflow-wrap: anywhere; }
.resume-meta p { margin-top: 4px; font-size: 12px; }
.resume-card :deep(.el-button) { justify-self: start; }
.notice { margin-bottom: 14px; }

@media (max-width: 680px) {
  .empty-card { padding: 20px; }
  .empty-form { flex-direction: column; align-items: stretch; }
  .resume-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
