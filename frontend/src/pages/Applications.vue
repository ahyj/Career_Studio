<script setup lang="ts">
/**
 * 投递跟踪：只读写 /api/applications，不再依赖 /api/jobs、/api/resumes、/api/documents。
 *
 * 为什么改成独立页面数据源：2026-11-04 用户要求投递记录直接写来源、公司名、岗位 JD、
 * 简历附件、打招呼语、自我介绍与投递情况，记一条投递不应先去建岗位/跑匹配。旧记录
 * 仍可能带 job/resume/PDF 引用，这里只做展示兜底，不额外发请求。
 *
 * 交互边界：状态更新仍走 POST /api/applications/{id}/status（服务端状态机只追加事件）；
 * 页面不提供求职信/面试准备抽屉（后端保留，本轮 UI 不需要）。
 */
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElDialog, ElInput, ElOption, ElRadioButton, ElRadioGroup, ElSelect, ElSkeleton } from 'element-plus'
// JD 图片压缩与校验复用独立工具：最长边 1600 / JPEG .85 / ≤800KB。
import { compressJdImageFile, validateJdImageFile } from './applicationAttachments'

type Event = { id: string; from_status: string | null; to_status: string; note: string | null; created_at: string }
/** 与后端 ApplicationOut 对齐：新字段必在，旧 job/resume 引用可空。 */
type Application = {
  id: string
  source: string | null
  company: string | null
  jd_mode: string
  jd_text: string
  jd_image: string
  resume_file_id: string | null
  greeting: string
  intro: string
  status: string
  applied_at: string | null
  channel: string | null
  notes: string | null
  job_id: string | null
  job_version_id: string | null
  resume_version_id: string | null
  document_id: string | null
  created_at: string
  updated_at: string
  events: Event[]
}
type StatusMeta = { value: string; label: string; tone: string }
type UploadedFile = { id: string; name: string }

/** 投递情况：用户可自由修改，不再有状态机顺序限制。 */
const STATUSES: StatusMeta[] = [
  { value: 'applied', label: '已投递', tone: 'pill info' },
  { value: 'interview_1', label: '一面', tone: 'pill warn' },
  { value: 'interview_2', label: '二面', tone: 'pill warn' },
  { value: 'interview_3', label: '三面', tone: 'pill warn' },
  { value: 'assessment', label: '笔试', tone: 'pill warn' },
  { value: 'offer_accepted', label: 'Offer · 已同意', tone: 'pill ok' },
  { value: 'offer_declined', label: 'Offer · 已拒绝', tone: 'pill' },
]
/** 旧记录状态只用于展示，不进入新下拉选项。 */
const LEGACY_LABELS: Record<string, string> = {
  pending: '待投递',
  screening: '筛选中',
  interview: '面试',
  offer: 'Offer',
  rejected: '已拒绝',
  withdrawn: '已撤回',
}
/** 岗位来源固定选项；下拉允许 filterable + allow-create，用户可写自己的渠道名。 */
const SOURCES = ['BOSS直聘', '智联招聘', '前程无忧', '拉勾', '猎聘', '内推', '官网', '其他']
/** 前端先拦一次，后端 upload 接口同样限制 10MB（MAX_UPLOAD_BYTES）。 */
const MAX_PDF_BYTES = 10 * 1024 * 1024

const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const notice = ref('')
const applications = ref<Application[]>([])
const filter = ref('')
// 详情改为弹窗：展示页只读，投递情况/备注等修改都在详情里完成。
const detailOpen = ref(false)
const detailTarget = ref<Application | null>(null)
const detailStatus = ref('')
const detailSaving = ref(false)
const previewOpen = ref(false)
const previewSrc = ref('')
const previewPdf = ref('')
// 备注可随时补充/修改（可选字段），不在新建时强制填写。
const noteOpen = ref(false)
const noteTarget = ref<Application | null>(null)
const noteText = ref('')
const noteSaving = ref(false)
// PDF 缩略图按需渲染；后端未更新/渲染失败时退化成 PDF 标记，避免破图。
const previewErrors = ref<Record<string, boolean>>({})

// —— 新建弹窗状态：字段名与后端 CreateIn 一一对应，提交时只映射一次 ——
const createOpen = ref(false)
const creating = ref(false)
const formError = ref('')
const form = ref({ source: '', company: '', jdMode: 'text' as 'text' | 'image', jdText: '', jdImage: '', greeting: '', intro: '', notes: '', status: 'applied' })
const resumeFile = ref<UploadedFile | null>(null)
const uploadingResume = ref(false)
const compressing = ref(false)
const jdImageError = ref('')
const resumeInput = ref<HTMLInputElement | null>(null)
const jdImageInput = ref<HTMLInputElement | null>(null)

const filtered = computed(() => (filter.value ? applications.value.filter((application) => application.status === filter.value) : applications.value))
const counts = computed(() => Object.fromEntries(STATUSES.map((status) => [status.value, applications.value.filter((application) => application.status === status.value).length])))

function statusMeta(value: string): StatusMeta {
  return STATUSES.find((status) => status.value === value) || { value, label: LEGACY_LABELS[value] || value, tone: 'pill' }
}
/** 旧状态也要能在行内下拉里显示当前值，避免 select 显示原始英文。 */
function statusOptions(application: Application) {
  return application.status && !STATUSES.some((status) => status.value === application.status)
    ? [...STATUSES, statusMeta(application.status)]
    : STATUSES
}
/** 公司名是主标题；没填公司时用来源兜底，两条都没有才显示“未填写公司”，不留空标题。 */
function titleOf(application: Application): string {
  return (application.company || '').trim() || (application.source ? `${application.source} 投递` : '未填写公司')
}
/** 旧记录：创建于新字段之前，没有任何记录内容，只带岗位/简历/PDF 引用。 */
function isLegacy(application: Application): boolean {
  return !application.company && !application.source && !application.jd_text && !application.jd_image && !application.resume_file_id && !application.greeting && !application.intro
}
function jdSummary(text: string): string {
  const flat = text.replace(/\s+/g, ' ').trim()
  return flat.length > 60 ? `${flat.slice(0, 60)}…` : flat
}
function openDetail(application: Application) {
  detailTarget.value = application
  detailStatus.value = application.status
  detailOpen.value = true
}
function openImage(src: string, pdf = '') {
  previewSrc.value = src
  previewPdf.value = pdf
  previewOpen.value = true
}
function viewResume(fileId: string) {
  window.open(`/api/files/${fileId}/view`, '_blank', 'noopener')
}
function markPreviewError(fileId: string) {
  previewErrors.value[fileId] = true
}

function openNote(application: Application) {
  noteTarget.value = application
  noteText.value = application.notes || ''
  noteOpen.value = true
}

async function saveNote() {
  const application = noteTarget.value
  if (!application || noteSaving.value) return
  noteSaving.value = true
  try {
    const response = await fetch(`/api/applications/${application.id}`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ notes: noteText.value }),
    })
    if (!response.ok) throw new Error(await message(response, '备注保存失败'))
    noteOpen.value = false
    notice.value = '备注已保存'
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '备注保存失败'
  } finally {
    noteSaving.value = false
  }
}
async function message(response: Response, fallback: string) {
  try {
    const body = await response.json()
    return typeof body?.detail?.message === 'string' ? body.detail.message : fallback
  } catch {
    return fallback
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const response = await fetch('/api/applications')
    if (!response.ok) throw new Error(await message(response, '投递记录加载失败，请检查网络后重试'))
    applications.value = await response.json()
    state.value = applications.value.length ? 'success' : 'empty'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '投递记录加载失败'
  }
}

function openCreate() {
  formError.value = ''
  createOpen.value = true
}

/** 关闭后清空表单：下次打开是干净状态，避免把上一条的公司名/JD 带到新记录。 */
function resetForm() {
  form.value = { source: '', company: '', jdMode: 'text', jdText: '', jdImage: '', greeting: '', intro: '', notes: '', status: 'applied' }
  resumeFile.value = null
  formError.value = ''
  jdImageError.value = ''
}

async function create() {
  if (creating.value) return
  formError.value = ''
  // 来源下拉可清空（clearable 会把值置空），这里统一兜成空串再 trim，避免 undefined.trim 报错。
  const company = (form.value.company || '').trim()
  const source = (form.value.source || '').trim()
  if (!source && !company) {
    formError.value = '来源和公司名至少填一个'
    return
  }
  // 图片模式没图就提交会被后端退回文字模式，结果是一条没有 JD 的记录；这里先拦下。
  if (form.value.jdMode === 'image' && !form.value.jdImage) {
    formError.value = '请先上传 JD 图片，或切回文字模式'
    return
  }
  creating.value = true
  notice.value = ''
  try {
    const response = await fetch('/api/applications', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        source: source || null,
        company: company || null,
        jd_mode: form.value.jdMode,
        jd_text: form.value.jdMode === 'text' ? form.value.jdText : '',
        jd_image: form.value.jdMode === 'image' ? form.value.jdImage : '',
        resume_file_id: resumeFile.value?.id || null,
        greeting: form.value.greeting,
        intro: form.value.intro,
        notes: form.value.notes,
        status: form.value.status,
      }),
    })
    if (!response.ok) throw new Error(await message(response, '创建投递失败'))
    notice.value = `已记录「${company || source}」的投递，当前状态：${statusMeta(form.value.status).label}`
    createOpen.value = false
    resetForm()
    filter.value = ''
    await load()
  } catch (cause) {
    formError.value = cause instanceof Error ? cause.message : '创建投递失败'
  } finally {
    creating.value = false
  }
}

/** 上传简历 PDF：文件名按 encodeURIComponent 放进 x-filename，避免中文 header 报错。 */
async function onPickResume(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!/\.pdf$/i.test(file.name)) {
    formError.value = '简历附件只支持 PDF'
    return
  }
  if (file.size > MAX_PDF_BYTES) {
    formError.value = 'PDF 不能超过 10 MB'
    return
  }
  uploadingResume.value = true
  formError.value = ''
  try {
    const buffer = await file.arrayBuffer()
    const response = await fetch('/api/files', {
      method: 'POST',
      headers: { 'x-filename': encodeURIComponent(file.name), 'content-type': 'application/octet-stream' },
      body: buffer,
    })
    if (!response.ok) throw new Error('上传失败，请确认是有效的 PDF 文件')
    const row: { id: string } = await response.json()
    resumeFile.value = { id: row.id, name: file.name }
  } catch (cause) {
    formError.value = cause instanceof Error ? cause.message : '上传简历失败'
  } finally {
    uploadingResume.value = false
  }
}

/** 上传 JD 图片：只接受图片类型，前端 canvas 压缩后再存 data URL（图片只能用户上传）。 */
async function onPickJdImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  const reason = validateJdImageFile(file)
  if (reason) {
    jdImageError.value = reason
    return
  }
  compressing.value = true
  jdImageError.value = ''
  try {
    form.value.jdImage = await compressJdImageFile(file)
  } catch (cause) {
    jdImageError.value = cause instanceof Error ? cause.message : '图片压缩失败，请换一张截图'
  } finally {
    compressing.value = false
  }
}

/** 投递情况直接改：选完即保存，不做状态机限制，也没有单独的“更新状态”步骤。 */
async function saveDetailStatus() {
  const application = detailTarget.value
  const next = detailStatus.value
  if (!application || !next || next === application.status || detailSaving.value) return
  detailSaving.value = true
  error.value = ''
  try {
    // 用 POST 兼容旧/新路由；新后端已取消状态机顺序限制。
    const response = await fetch(`/api/applications/${application.id}/status`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ status: next, note: null }),
    })
    if (!response.ok) throw new Error(await message(response, '投递情况更新失败'))
    notice.value = `投递情况已改为「${statusMeta(next).label}」`
    detailOpen.value = false
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '投递情况更新失败'
  } finally {
    detailSaving.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="applications">
    <header class="page-head">
      <div>
        <h1>投递跟踪</h1>
        <p class="lede">记录来源、公司名、岗位 JD、打招呼语与简历附件；投递情况可随时自由修改，不限制顺序。</p>
      </div>
      <div class="actions">
        <span v-if="applications.length" class="pill">{{ applications.length }} 条投递</span>
        <el-button type="primary" @click="openCreate">新建投递</el-button>
      </div>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="5" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" class="page-alert" />

      <div class="toolbar" role="group" aria-label="按投递情况筛选">
        <button type="button" class="chip" :class="{ active: !filter }" @click="filter = ''">
          全部 <strong>{{ applications.length }}</strong>
        </button>
        <button
          v-for="status in STATUSES"
          :key="status.value"
          type="button"
          class="chip"
          :class="{ active: filter === status.value }"
          @click="filter = status.value"
        >
          {{ status.label }} <strong>{{ counts[status.value] || 0 }}</strong>
        </button>
      </div>

      <section v-if="state === 'empty'" class="panel panel-pad empty-state">
        <h2>还没有投递记录</h2>
        <p>直接写来源、公司名和岗位 JD 就能记一条投递；简历 PDF 可以之后补传。</p>
        <el-button type="primary" @click="openCreate">新建投递</el-button>
      </section>

      <template v-else>
        <ul class="app-list">
          <li v-for="application in filtered" :key="application.id" class="app-card">
            <div class="app-top">
              <button type="button" class="app-title" @click="openDetail(application)">
                <span class="app-company">{{ titleOf(application) }}</span>
                <span v-if="isLegacy(application)" class="pill">旧记录</span>
              </button>
              <span :class="statusMeta(application.status).tone">{{ statusMeta(application.status).label }}</span>
            </div>
            <p class="app-sub">{{ application.source || '未填来源' }}</p>

            <dl class="app-facts">
              <div><dt>来源</dt><dd>{{ application.source || '—' }}</dd></div>
              <div>
                <dt>简历附件</dt>
                <dd v-if="application.resume_file_id">
                  <button type="button" class="thumb-btn" aria-label="查看简历内容" title="查看简历内容" @click="viewResume(application.resume_file_id)">
                    <img v-if="!previewErrors[application.resume_file_id]" class="resume-thumb" :src="`/api/files/${application.resume_file_id}/preview.png`" alt="简历附件首图" loading="lazy" @error="markPreviewError(application.resume_file_id)" />
                    <span v-else class="pdf-badge">PDF<br />查看</span>
                  </button>
                </dd>
                <dd v-else-if="application.document_id"><a class="dl" :href="`/api/documents/${application.document_id}/pdf`">下载 PDF（旧记录）</a></dd>
                <dd v-else><span class="muted">未上传</span></dd>
              </div>
              <div>
                <dt>岗位 JD</dt>
                <dd>
                  <button v-if="application.jd_mode === 'image' && application.jd_image" type="button" class="thumb-btn" aria-label="查看岗位 JD 图片" @click="openImage(application.jd_image)">
                    <img class="jd-thumb" :src="application.jd_image" alt="岗位 JD 截图缩略图" loading="lazy" />
                  </button>
                  <span v-else-if="application.jd_text">{{ jdSummary(application.jd_text) }}</span>
                  <span v-else class="muted">未填写</span>
                </dd>
              </div>
            </dl>

            <p v-if="application.notes" class="app-notes">备注：{{ application.notes }}</p>

            <div class="app-links">
              <button type="button" class="link" @click="openNote(application)">{{ application.notes ? '修改备注' : '添加备注' }}</button>
              <button type="button" class="link" @click="openDetail(application)">查看详情</button>
            </div>
          </li>
        </ul>
        <p v-if="!filtered.length" class="filter-empty">没有符合当前筛选的记录。</p>
      </template>
    </template>

    <el-dialog v-model="createOpen" title="新建投递" width="min(680px, 92vw)" :close-on-click-modal="false" @closed="resetForm">
      <div class="create-grid">
        <label class="field">
          <span class="field-label">来源</span>
          <el-select v-model="form.source" placeholder="选择岗位来源" filterable allow-create default-first-option clearable>
            <el-option v-for="item in SOURCES" :key="item" :label="item" :value="item" />
          </el-select>
        </label>
        <label class="field">
          <span class="field-label">公司名</span>
          <el-input v-model="form.company" maxlength="200" placeholder="例如：星海科技" />
        </label>

        <div class="field field-wide">
          <span class="field-label">岗位 JD（文字或图片，二选一）</span>
          <el-radio-group v-model="form.jdMode" size="small" aria-label="岗位 JD 录入方式">
            <el-radio-button value="text">文字</el-radio-button>
            <el-radio-button value="image">图片</el-radio-button>
          </el-radio-group>
          <el-input
            v-if="form.jdMode === 'text'"
            v-model="form.jdText"
            type="textarea"
            :rows="4"
            maxlength="200000"
            placeholder="粘贴岗位 JD 原文"
          />
          <div v-else class="image-field">
            <input ref="jdImageInput" class="file-input" type="file" accept="image/jpeg,image/png,image/webp" @change="onPickJdImage" />
            <div class="upload-row">
              <el-button size="small" :loading="compressing" @click="jdImageInput?.click()">{{ form.jdImage ? '重新选择图片' : '上传 JD 图片' }}</el-button>
              <span class="field-hint">只接受 JPG / PNG / WebP，自动压缩到最长边 1600、≤800KB</span>
            </div>
            <figure v-if="form.jdImage" class="jd-preview">
              <img :src="form.jdImage" alt="JD 图片预览" />
              <button type="button" class="link" @click="form.jdImage = ''">移除图片</button>
            </figure>
            <p v-if="jdImageError" class="form-error" role="alert">{{ jdImageError }}</p>
          </div>
        </div>

        <div class="field field-wide">
          <span class="field-label">简历附件（仅 PDF）</span>
          <input ref="resumeInput" class="file-input" type="file" accept=".pdf,application/pdf" @change="onPickResume" />
          <div class="upload-row">
            <el-button size="small" :loading="uploadingResume" @click="resumeInput?.click()">{{ resumeFile ? '重新选择 PDF' : '上传简历 PDF' }}</el-button>
            <span v-if="resumeFile" class="file-name">
              {{ resumeFile.name }}
              <button type="button" class="link" @click="resumeFile = null">移除</button>
            </span>
            <span v-else class="field-hint">上传后存在资料库，投递记录只引用这个 PDF</span>
          </div>
        </div>

        <label class="field field-wide">
          <span class="field-label">打招呼语</span>
          <el-input v-model="form.greeting" type="textarea" :rows="2" maxlength="4000" placeholder="例如：您好，看到贵司在招后端工程师，我有 5 年 Python 服务端经验…" />
        </label>
        <label class="field field-wide">
          <span class="field-label">自我介绍</span>
          <el-input v-model="form.intro" type="textarea" :rows="3" maxlength="8000" placeholder="一两句话说明与岗位的匹配点" />
        </label>
        <label class="field field-wide">
          <span class="field-label">备注（可选）</span>
          <el-input v-model="form.notes" type="textarea" :rows="2" maxlength="2000" placeholder="例如：内推人、跟进时间、面试反馈等" />
        </label>
        <label class="field">
          <span class="field-label">投递情况</span>
          <el-select v-model="form.status">
            <el-option v-for="item in STATUSES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </label>
      </div>

      <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      <template #footer>
        <div class="dialog-actions">
          <el-button @click="createOpen = false">取消</el-button>
          <el-button type="primary" :loading="creating" @click="create">创建投递</el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 图片查看：JD 截图/简历 PDF 首图共用；简历另给原始 PDF 链接。 -->
    <el-dialog v-model="previewOpen" title="查看图片" width="min(760px, 94vw)">
      <img v-if="previewSrc" class="preview-full" :src="previewSrc" alt="投递相关图片" />
      <div v-if="previewPdf" class="preview-actions">
        <a class="dl" :href="previewPdf" target="_blank" rel="noopener">打开原始 PDF</a>
      </div>
    </el-dialog>

    <!-- 备注可选：卡片上的「添加/修改备注」随时打开。 -->
    <el-dialog v-model="noteOpen" title="投递备注" width="min(480px, 92vw)">
      <el-input v-model="noteText" type="textarea" :rows="4" maxlength="2000" placeholder="例如：内推人、跟进时间、面试反馈等（可留空）" />
      <template #footer>
        <el-button @click="noteOpen = false">取消</el-button>
        <el-button type="primary" :loading="noteSaving" @click="saveNote">保存备注</el-button>
      </template>
    </el-dialog>

    <!-- 详情弹窗：展示页只读，投递情况在这里修改；下载 PDF 也放在这里。 -->
    <el-dialog v-model="detailOpen" title="投递详情" width="min(760px, 94vw)">
      <template v-if="detailTarget">
        <div class="detail-head">
          <div>
            <h3>{{ titleOf(detailTarget) }}</h3>
            <p class="muted">{{ detailTarget.source || '未填来源' }}</p>
          </div>
          <div class="detail-status">
            <el-select v-model="detailStatus" size="small" aria-label="修改投递情况">
              <el-option v-for="status in statusOptions(detailTarget)" :key="status.value" :label="status.label" :value="status.value" />
            </el-select>
            <el-button size="small" :loading="detailSaving" :disabled="detailStatus === detailTarget.status" @click="saveDetailStatus">保存投递情况</el-button>
          </div>
        </div>

        <div class="detail-grid">
          <section>
            <h4>岗位 JD</h4>
            <p v-if="detailTarget.jd_text" class="detail-text">{{ detailTarget.jd_text }}</p>
            <button v-else-if="detailTarget.jd_image" type="button" class="thumb-btn" @click="openImage(detailTarget.jd_image)">
              <img class="jd-full" :src="detailTarget.jd_image" alt="岗位 JD 截图" />
            </button>
            <p v-else class="muted">未填写。</p>
          </section>
          <section>
            <h4>打招呼语</h4>
            <p class="detail-text">{{ detailTarget.greeting || '未填写' }}</p>
          </section>
          <section>
            <h4>自我介绍</h4>
            <p class="detail-text">{{ detailTarget.intro || '未填写' }}</p>
          </section>
          <section>
            <h4>简历附件</h4>
            <div v-if="detailTarget.resume_file_id" class="detail-actions">
              <button type="button" class="thumb-btn" @click="viewResume(detailTarget.resume_file_id)">
                <img v-if="!previewErrors[detailTarget.resume_file_id]" class="resume-thumb" :src="`/api/files/${detailTarget.resume_file_id}/preview.png`" alt="简历附件首图" @error="markPreviewError(detailTarget.resume_file_id)" />
                <span v-else class="pdf-badge">PDF<br />查看</span>
              </button>
              <div class="detail-actions-col">
                <button type="button" class="link" @click="viewResume(detailTarget.resume_file_id)">查看简历</button>
                <a class="link" :href="`/api/files/${detailTarget.resume_file_id}/download`">下载 PDF</a>
              </div>
            </div>
            <a v-else-if="detailTarget.document_id" class="dl" :href="`/api/documents/${detailTarget.document_id}/pdf`">下载 PDF（旧记录）</a>
            <p v-else class="muted">未上传</p>
          </section>
          <section>
            <h4>备注</h4>
            <p class="detail-text">{{ detailTarget.notes || '未填写' }}</p>
          </section>
        </div>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
/* 列表：单列账本式记录，桌面一行四列事实；不再做四列看板，避免同一条记录被拆到不同列。 */
.app-list { display: grid; gap: 12px; margin: 0; padding: 0; list-style: none; }
.app-card {
  padding: 18px 20px; border: 1px solid var(--line); border-radius: var(--radius);
  background: var(--surface);
}
.app-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
/* 标题本身就是展开按钮：整块可点，键盘也能 focus，不额外加装饰性图标。 */
.app-title {
  display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap;
  border: 0; background: none; padding: 0; text-align: left; color: var(--ink);
}
.app-title:hover .app-company { text-decoration: underline; text-underline-offset: 4px; }
.app-company { font-size: 15px; font-weight: 600; line-height: 1.45; overflow-wrap: anywhere; }
.app-sub { margin-top: 5px; color: var(--muted); font-size: 12.5px; }
.app-sub .sep { margin: 0 6px; }

/* 事实区：来源 / 简历附件 / JD 摘要；窄屏降成单列，不横向滚动。 */
.app-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px 18px; margin: 14px 0 0; }
.app-facts dt { color: var(--muted); font-size: 12px; }
.app-facts dd { margin: 3px 0 0; font-size: 13px; line-height: 1.55; overflow-wrap: anywhere; }
.app-facts .dl { color: var(--accent); }
.app-facts .dl:hover { text-decoration: underline; text-underline-offset: 3px; }
.muted { color: var(--muted); }
.thumb-btn { display: block; padding: 0; border: 0; background: none; cursor: pointer; }
.thumb-btn:hover { opacity: .86; }
.jd-thumb, .resume-thumb { width: 96px; max-height: 64px; object-fit: cover; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.resume-thumb { width: 76px; max-height: 100px; object-fit: contain; background: var(--soft); }
.pdf-badge { display: grid; width: 76px; min-height: 90px; place-items: center; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--soft); color: var(--muted); font-size: 12px; line-height: 1.35; }
.preview-full { display: block; max-width: 100%; max-height: 72vh; margin: 0 auto; object-fit: contain; }
.preview-actions { margin-top: 12px; text-align: center; }
.app-notes { margin-top: 12px; color: var(--muted); font-size: 12.5px; line-height: 1.55; overflow-wrap: anywhere; }

/* 卡片操作放右下：添加备注 / 查看详情并排，不再往下展开详情。 */
.app-links { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 4px 18px; margin-top: 12px; }
.app-links .link { font-size: 12.5px; }
.app-links .link:hover { color: var(--ink); }

/* 详情弹窗：标题 + 投递情况修改在同一行，下面三列事实。 */
.detail-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.detail-head h3 { margin: 0; font-size: 16px; }
.detail-head p { margin: 4px 0 0; font-size: 12.5px; }
.detail-status { display: flex; align-items: center; gap: 8px; flex: 0 0 auto; }
.detail-status :deep(.el-select) { width: 150px; }
.detail-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px 20px; }
.detail-grid h4 { margin-bottom: 6px; color: var(--muted); font-size: 12px; font-weight: 400; }
.detail-text { margin: 0; font-size: 13px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.jd-full { display: block; max-width: 100%; margin-top: 4px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.detail-actions { display: flex; align-items: flex-start; gap: 10px; flex-wrap: wrap; }
.detail-actions-col { display: grid; gap: 8px; align-content: start; }
.detail-actions-col .link { font-size: 12.5px; text-align: left; }

/* 筛选条：只改变展示；计数在本机数据里算，不请求接口。 */
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
.chip {
  display: inline-flex; align-items: center; gap: 8px; min-height: 34px; padding: 5px 11px;
  border: 1px solid var(--control-line); border-radius: var(--radius-sm);
  background: var(--surface); color: var(--muted); font-size: 13px;
  transition: background .16s ease, border-color .16s ease;
}
.chip:hover { background: var(--soft); }
.chip strong { color: var(--ink); font-weight: 600; }
.chip.active { border-color: var(--ink); color: var(--ink); background: var(--soft); }

.notice { margin: 0 0 14px; padding: 9px 12px; border-radius: var(--radius-sm); background: var(--state-ok-bg); color: var(--positive); font-size: 13px; }
.page-alert { margin-bottom: 14px; }
.empty-state h2 { font-size: var(--font-size-section); }
.empty-state p { margin: 8px 0 14px; color: var(--muted); }
.filter-empty { padding: 24px 4px; color: var(--muted); font-size: 13px; }

/* 新建弹窗：两列字段，JD/附件/长文本跨列；≤900 单列。 */
.create-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 16px; }
.create-grid .field-wide { grid-column: 1 / -1; }
.create-grid :deep(.el-select), .create-grid :deep(.el-input) { width: 100%; }
.create-grid :deep(.el-radio-group) { margin-bottom: 2px; }
.file-input { display: none; }
.upload-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.file-name { font-size: 13px; overflow-wrap: anywhere; }
.image-field { display: grid; gap: 8px; }
.jd-preview { display: grid; gap: 6px; justify-items: start; margin: 2px 0 0; }
.jd-preview img { max-width: 100%; max-height: 220px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.form-error { margin-top: 12px; padding: 9px 12px; border-radius: var(--radius-sm); background: var(--state-warn-bg); color: var(--warn); font-size: 13px; }
.dialog-actions { display: flex; justify-content: flex-end; gap: 10px; }

/* 断点：≤1150 事实两列；≤900 单列（详情、弹窗表单一起降列）。 */
@media (max-width: 1150px) {
  .app-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .detail-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 900px) {
  .app-facts { grid-template-columns: 1fr; }
  .detail-grid { grid-template-columns: 1fr; }
  .detail-head { flex-direction: column; }
  .create-grid { grid-template-columns: 1fr; }
  .app-top { flex-direction: column; align-items: flex-start; gap: 6px; }
}
@media (max-width: 680px) {
  /* 手机主标题 24px（规范 §3.2）；标题区上下排列，避免长标题挤压操作按钮。 */
  .page-head { flex-direction: column; align-items: flex-start; }
  .page-head h1 { font-size: var(--font-size-page-title-mobile); }
  .page-head .actions { justify-content: flex-start; }
  .app-card { padding: 16px 14px; }
  .jd-thumb { width: 100%; max-height: 160px; }
}
</style>
