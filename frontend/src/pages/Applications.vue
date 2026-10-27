<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElDrawer, ElEmpty, ElInput, ElOption, ElRadioButton, ElRadioGroup, ElSelect, ElSkeleton, ElTag } from 'element-plus'
import { canEditCoverLetter, coverLetterErrorText, coverLetterPatch, latestCoverLetter, paragraphSources, type CoverLetter } from './coverLetter'
import { canEditInterviewPrep, evidenceCount, interviewPrepErrorText, interviewPrepPatch, parseWeaknesses, weaknessText, type InterviewPrep, type InterviewQuestion } from './interviewPrep'

/** 投递台：把“岗位版本 + 确认简历 + PDF”固化成投递记录，状态只追加历史。 */
type JobVersion = { id: string; number: number; status: string; title: string }
type Job = { id: string; title: string; versions: JobVersion[] }
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type DocumentRow = { id: string; resume_version_id: string; status: string; page_count: number | null }
type Event = { id: string; from_status: string | null; to_status: string; note: string | null; created_at: string }
type Application = {
  id: string
  job_id: string
  job_version_id: string
  resume_version_id: string
  document_id: string | null
  status: string
  applied_at: string | null
  channel: string | null
  notes: string | null
  created_at: string
  updated_at: string
  events: Event[]
}
type Stats = {
  sample_size: number
  small_sample: boolean
  current_counts: Record<string, number>
  reached_counts: Record<string, number>
  channels: Array<{ channel: string; total: number; in_progress: number; offer: number; rejected: number }>
  job_versions: Array<{ job_version_id: string; job: string; version: string; total: number; in_progress: number; offer: number; rejected: number }>
  resume_versions: Array<{ resume_version_id: string; title: string; version: string; total: number; in_progress: number; offer: number; rejected: number }>
  stage_durations: Array<{ stage: string; average_days: number; samples: number }>
  note: string
}

const STATUSES = [
  { value: 'pending', label: '待投递', type: 'info' },
  { value: 'applied', label: '已投递', type: 'primary' },
  { value: 'screening', label: '筛选中', type: 'warning' },
  { value: 'assessment', label: '笔试/测评', type: 'warning' },
  { value: 'interview', label: '面试', type: 'success' },
  { value: 'offer', label: 'Offer', type: 'success' },
  { value: 'rejected', label: '拒绝', type: 'danger' },
  { value: 'withdrawn', label: '主动终止', type: 'info' },
] as const
const FORWARD = ['pending', 'applied', 'screening', 'assessment', 'interview', 'offer']
const TERMINAL = ['rejected', 'withdrawn']
// STAR 固定四项，顺序即讲述顺序；空字段显示“待补充”，不替用户编经历。
const STAR_PARTS = [
  { key: 'situation', label: '情境' },
  { key: 'task', label: '任务' },
  { key: 'action', label: '行动' },
  { key: 'result', label: '结果' },
] as const

const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const notice = ref('')
const applications = ref<Application[]>([])
const jobs = ref<Job[]>([])
const resumes = ref<Resume[]>([])
const documents = ref<DocumentRow[]>([])
const jobVersionId = ref('')
const resumeVersionId = ref('')
const documentId = ref('')
const channel = ref('')
const notes = ref('')
const creating = ref(false)
const filter = ref('')
const expandedId = ref('')
const statusEdits = ref<Record<string, { status: string; note: string }>>({})
const stats = ref<Stats>()
const statsError = ref('')
const exporting = ref('')
// V1.5 FUT-11：求职信按投递懒加载，打开抽屉才请求，不拖慢投递列表。
const coverApp = ref<Application | null>(null)
const coverVisible = ref(false)
const coverState = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const coverError = ref('')
const coverNotice = ref('')
const coverLetter = ref<CoverLetter | null>(null)
const coverTitle = ref('')
const coverContent = ref('')
const coverGenerating = ref(false)
const coverSaving = ref(false)
// V1.5 FUT-12：面试准备同样按投递懒加载，只在打开抽屉时请求。
const prepApp = ref<Application | null>(null)
const prepVisible = ref(false)
const prepState = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const prepError = ref('')
const prepNotice = ref('')
const prep = ref<InterviewPrep | null>(null)
const prepQuestions = ref<InterviewQuestion[]>([])
const prepWeaknesses = ref('')
const prepGenerating = ref(false)
const prepSaving = ref(false)

const jobVersions = computed(() =>
  jobs.value.flatMap((job) => job.versions.filter((version) => version.status === 'confirmed').map((version) => ({ ...version, jobTitle: job.title }))),
)
const confirmedResumes = computed(() =>
  resumes.value.flatMap((resume) => resume.versions.filter((version) => version.status === 'confirmed').map((version) => ({ ...version, resumeTitle: resume.title }))),
)
const readyDocuments = computed(() => documents.value.filter((document) => document.status === 'ready' && (!resumeVersionId.value || document.resume_version_id === resumeVersionId.value)))
const filtered = computed(() => (filter.value ? applications.value.filter((application) => application.status === filter.value) : applications.value))
const counts = computed(() => Object.fromEntries(STATUSES.map((status) => [status.value, applications.value.filter((application) => application.status === status.value).length])))
// 编辑中的缺口以多行文本保存，计数要跟着输入实时变，不能再用服务端旧数组。
const prepWeaknessList = computed(() => parseWeaknesses(prepWeaknesses.value))

function statusMeta(value: string) {
  return STATUSES.find((status) => status.value === value) || { value, label: value, type: 'info' as const }
}
function jobTitle(application: Application) {
  const version = jobVersions.value.find((item) => item.id === application.job_version_id)
  return version ? `${version.jobTitle} · 版本 ${version.number}` : '岗位版本已不可用'
}
function resumeTitle(application: Application) {
  const version = confirmedResumes.value.find((item) => item.id === application.resume_version_id)
  return version ? `${version.resumeTitle} · 版本 ${version.number}` : '简历版本'
}
function formatDate(value: string | null) {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}
function allowedTargets(current: string) {
  if (TERMINAL.includes(current)) return []
  const index = FORWARD.indexOf(current)
  const forward = FORWARD.slice(index + 1).map((value) => ({ value, label: statusMeta(value).label }))
  const terminal = TERMINAL.map((value) => ({ value, label: statusMeta(value).label }))
  return [...forward, ...terminal]
}
function editFor(application: Application) {
  if (!statusEdits.value[application.id]) statusEdits.value[application.id] = { status: allowedTargets(application.status)[0]?.value || '', note: '' }
  return statusEdits.value[application.id]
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
    const [applicationResponse, jobResponse, resumeResponse, documentResponse] = await Promise.all([
      fetch('/api/applications'),
      fetch('/api/jobs'),
      fetch('/api/resumes'),
      fetch('/api/documents'),
    ])
    if (!applicationResponse.ok || !jobResponse.ok || !resumeResponse.ok || !documentResponse.ok) throw new Error('投递台加载失败，请检查网络后重试')
    applications.value = await applicationResponse.json()
    jobs.value = await jobResponse.json()
    resumes.value = await resumeResponse.json()
    documents.value = await documentResponse.json()
    state.value = applications.value.length ? 'success' : 'empty'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '投递台加载失败'
  }
}

async function create() {
  if (!jobVersionId.value || !resumeVersionId.value || creating.value) return
  creating.value = true
  error.value = ''
  notice.value = ''
  try {
    const response = await fetch('/api/applications', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        job_version_id: jobVersionId.value,
        resume_version_id: resumeVersionId.value,
        document_id: documentId.value || null,
        channel: channel.value || null,
        notes: notes.value || null,
      }),
    })
    if (!response.ok) throw new Error(await message(response, '创建投递失败'))
    notice.value = '已创建投递，状态为待投递'
    documentId.value = ''
    channel.value = ''
    notes.value = ''
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '创建投递失败'
  } finally {
    creating.value = false
  }
}

async function changeStatus(application: Application) {
  const edit = editFor(application)
  if (!edit.status) return
  try {
    const response = await fetch(`/api/applications/${application.id}/status`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ status: edit.status, note: edit.note || null }),
    })
    if (!response.ok) throw new Error(await message(response, '状态更新失败'))
    notice.value = `已更新为「${statusMeta(edit.status).label}」`
    statusEdits.value[application.id] = { status: '', note: '' }
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '状态更新失败'
  }
}

function resetResumeFilter() {
  documentId.value = ''
}

/** V1.5 FUT-10：独立只读统计；失败只影响统计卡片，不挡住投递列表。 */
/** V1.5 FUT-10：服务端生成 CSV/XLSX；fetch 拿 Blob 才能把 401/500 变成可读错误。 */
async function exportApplications(format: 'csv' | 'xlsx') {
  if (exporting.value) return
  exporting.value = format
  try {
    const response = await fetch(`/api/applications/export?format=${format}`, { method: 'POST' })
    if (!response.ok) throw new Error(await message(response, '导出失败'))
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `applications.${format}`
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (cause) {
    statsError.value = cause instanceof Error ? cause.message : '导出失败'
  } finally {
    exporting.value = ''
  }
}

async function loadStats() {
  try {
    const response = await fetch('/api/applications/stats')
    if (!response.ok) throw new Error(await message(response, '统计加载失败'))
    stats.value = await response.json()
    statsError.value = ''
  } catch (cause) {
    statsError.value = cause instanceof Error ? cause.message : '统计加载失败'
  }
}

/** 求职信：把服务端返回值灌进可编辑副本，草稿状态决定是否禁用输入。 */
function applyCoverLetter(letter: CoverLetter) {
  coverLetter.value = letter
  coverTitle.value = letter.title
  coverContent.value = letter.content
  coverState.value = 'success'
}

/** 打开抽屉并拉列表；无记录时进入 empty，由用户显式点“生成求职信”。 */
async function openCoverLetter(application: Application) {
  coverApp.value = application
  coverVisible.value = true
  coverState.value = 'loading'
  coverError.value = ''
  coverNotice.value = ''
  coverLetter.value = null
  try {
    const response = await fetch(`/api/applications/${application.id}/cover-letters`)
    if (!response.ok) throw new Error(await message(response, '求职信加载失败'))
    const list: CoverLetter[] = await response.json()
    const latest = latestCoverLetter(list)
    if (latest) applyCoverLetter(latest)
    else coverState.value = 'empty'
  } catch (cause) {
    coverState.value = 'error'
    coverError.value = coverLetterErrorText(cause instanceof Error ? cause.message : '求职信加载失败')
  }
}

/** 生成只产出 draft；失败保留当前抽屉内容，错误内联显示。 */
async function generateCoverLetter() {
  if (!coverApp.value || coverGenerating.value) return
  coverGenerating.value = true
  coverError.value = ''
  coverNotice.value = ''
  try {
    const response = await fetch(`/api/applications/${coverApp.value.id}/cover-letters`, { method: 'POST' })
    if (!response.ok) throw new Error(await message(response, '生成求职信失败'))
    applyCoverLetter(await response.json())
    coverNotice.value = '已生成草稿，可修改标题和正文后保存'
  } catch (cause) {
    coverError.value = coverLetterErrorText(cause instanceof Error ? cause.message : '生成求职信失败')
  } finally {
    coverGenerating.value = false
  }
}

/** 导出当前草稿为 Markdown；先 fetch 再 download，401/404 才能显示成错误。 */
async function exportCoverLetter() {
  if (!coverLetter.value) return
  try {
    const response = await fetch(`/api/cover-letters/${coverLetter.value.id}/export.md`)
    if (!response.ok) throw new Error(await message(response, '导出求职信失败'))
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'cover-letter.md'
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (cause) {
    coverError.value = cause instanceof Error ? cause.message : '导出求职信失败'
  }
}

/** 保存只 PATCH 改动字段；404/400 由后端 detail 透出，内联显示。 */
async function saveCoverLetter() {
  const letter = coverLetter.value
  if (!letter || coverSaving.value) return
  // 后端 title/content 最小长度 1；先在前端拦空值，避免把 400 当网络错误看。
  if (!coverTitle.value.trim() || !coverContent.value.trim()) {
    coverError.value = '标题和正文不能为空'
    return
  }
  const patch = coverLetterPatch(letter, coverTitle.value, coverContent.value)
  if (!Object.keys(patch).length) {
    coverNotice.value = '标题和正文都没有改动'
    return
  }
  coverSaving.value = true
  coverError.value = ''
  coverNotice.value = ''
  try {
    const response = await fetch(`/api/cover-letters/${letter.id}`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(patch),
    })
    if (!response.ok) throw new Error(await message(response, '保存求职信失败'))
    // 契约未承诺 PATCH 一定回包；不回包时用本地值合并，避免保存成功却报错。
    const updated: CoverLetter | null = await response.json().catch(() => null)
    applyCoverLetter(updated || { ...letter, title: coverTitle.value, content: coverContent.value })
    coverNotice.value = '已保存'
  } catch (cause) {
    coverError.value = coverLetterErrorText(cause instanceof Error ? cause.message : '保存求职信失败')
  } finally {
    coverSaving.value = false
  }
}

/** 面试准备：灌入可编辑副本；STAR/证据保持只读，只允许改问题文本与缺口清单。 */
function applyInterviewPrep(row: InterviewPrep) {
  prep.value = row
  prepQuestions.value = (row.questions || []).map((question) => ({
    question: question.question,
    evidence_ids: [...(question.evidence_ids || [])],
    star: {
      situation: question.star?.situation || '',
      task: question.star?.task || '',
      action: question.star?.action || '',
      result: question.star?.result || '',
    },
    need_fact: Boolean(question.need_fact),
    // 用户标注不是 AI 事实判断；旧数据缺字段时给待标注，不假装已准备。
    practice_status: question.practice_status || 'todo',
  }))
  prepWeaknesses.value = weaknessText(row.weaknesses || [])
  prepState.value = 'success'
}

/** 打开抽屉并拉历史；后端已按 created_at 倒序，直接取第一条，不再前端重排。 */
async function openInterviewPrep(application: Application) {
  prepApp.value = application
  prepVisible.value = true
  prepState.value = 'loading'
  prepError.value = ''
  prepNotice.value = ''
  prep.value = null
  try {
    const response = await fetch(`/api/applications/${application.id}/interview-preps`)
    if (!response.ok) throw new Error(await message(response, '面试准备加载失败'))
    const list: InterviewPrep[] = await response.json()
    if (list.length) applyInterviewPrep(list[0])
    else prepState.value = 'empty'
  } catch (cause) {
    prepState.value = 'error'
    prepError.value = interviewPrepErrorText(cause instanceof Error ? cause.message : '面试准备加载失败')
  }
}

/** 生成只产出 draft；失败保留抽屉当前内容，错误内联显示。 */
async function generateInterviewPrep() {
  if (!prepApp.value || prepGenerating.value) return
  prepGenerating.value = true
  prepError.value = ''
  prepNotice.value = ''
  try {
    const response = await fetch(`/api/applications/${prepApp.value.id}/interview-preps`, { method: 'POST' })
    if (!response.ok) throw new Error(await message(response, '生成面试准备失败'))
    applyInterviewPrep(await response.json())
    prepNotice.value = '已生成练习提纲，可修改问题与事实缺口后保存'
  } catch (cause) {
    prepError.value = interviewPrepErrorText(cause instanceof Error ? cause.message : '生成面试准备失败')
  } finally {
    prepGenerating.value = false
  }
}

/** 保存只 PATCH 改动字段；非 draft 直接拒绝，前端不提供确认动作。 */
async function saveInterviewPrep() {
  const row = prep.value
  if (!row || prepSaving.value || !canEditInterviewPrep(row.status)) return
  // 后端 question 最小长度 1；先拦空值，避免把 400 当网络错误看。
  if (prepQuestions.value.some((question) => !question.question.trim())) {
    prepError.value = '问题不能为空'
    return
  }
  const patch = interviewPrepPatch(row, prepQuestions.value, parseWeaknesses(prepWeaknesses.value))
  if (!Object.keys(patch).length) {
    prepNotice.value = '问题和事实缺口都没有改动'
    return
  }
  prepSaving.value = true
  prepError.value = ''
  prepNotice.value = ''
  try {
    const response = await fetch(`/api/interview-preps/${row.id}`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(patch),
    })
    if (!response.ok) throw new Error(await message(response, '保存面试准备失败'))
    // 契约未承诺 PATCH 一定回包；不回包时用本地值合并，避免保存成功却报错。
    const updated: InterviewPrep | null = await response.json().catch(() => null)
    applyInterviewPrep(updated || { ...row, questions: prepQuestions.value, weaknesses: parseWeaknesses(prepWeaknesses.value) })
    prepNotice.value = '已保存'
  } catch (cause) {
    prepError.value = interviewPrepErrorText(cause instanceof Error ? cause.message : '保存面试准备失败')
  } finally {
    prepSaving.value = false
  }
}

onMounted(() => {
  void load()
  void loadStats()
})
</script>

<template>
  <section class="applications">
    <header class="page-head">
      <div>
        <p class="kicker">投递台</p>
        <h1>把定制版本和 PDF，落成一条可回看的投递记录</h1>
        <p class="lede">创建时固定引用岗位版本、确认简历与 PDF；之后主简历怎么改，都不影响这条记录。</p>
      </div>
      <el-tag v-if="applications.length" effect="plain" round>{{ applications.length }} 条投递</el-tag>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="6" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else>
      <section v-if="stats" class="stats-panel" aria-label="投递统计">
        <div class="stats-head">
          <div>
            <p class="kicker">V1.5 · 投递分析</p>
            <h2>漏斗、渠道与阶段耗时</h2>
          </div>
          <div class="stats-actions">
            <el-tag effect="plain" round>样本 {{ stats.sample_size }} 条</el-tag>
            <el-button size="small" :loading="exporting === 'csv'" @click="exportApplications('csv')">导出 CSV</el-button>
            <el-button size="small" :loading="exporting === 'xlsx'" @click="exportApplications('xlsx')">导出 XLSX</el-button>
          </div>
        </div>
        <el-alert v-if="stats.small_sample" type="warning" :closable="false" show-icon title="样本少于 5 条，以下比例只作记录，不解读为趋势。" class="stats-alert" />
        <div class="funnel">
          <div v-for="status in FORWARD" :key="status" class="funnel-step">
            <small>{{ statusMeta(status).label }}</small>
            <strong>{{ stats.reached_counts[status] || 0 }}</strong>
            <span>当前 {{ stats.current_counts[status] || 0 }}</span>
          </div>
        </div>
        <div class="stats-grid">
          <div class="stats-block">
            <h3>渠道</h3>
            <el-empty v-if="!stats.channels.length" description="暂无渠道数据" :image-size="48" />
            <ul v-else class="stats-list">
              <li v-for="row in stats.channels" :key="row.channel">
                <span>{{ row.channel }}</span><small>{{ row.total }} 条 · 进行中 {{ row.in_progress }}</small>
              </li>
            </ul>
          </div>
          <div class="stats-block">
            <h3>阶段平均耗时</h3>
            <el-empty v-if="!stats.stage_durations.length" description="还没有完整的阶段事件" :image-size="48" />
            <ul v-else class="stats-list">
              <li v-for="row in stats.stage_durations" :key="row.stage">
                <span>{{ row.stage.replace('->', ' → ') }}</span><small>{{ row.average_days }} 天 · {{ row.samples }} 条</small>
              </li>
            </ul>
          </div>
        </div>
        <div class="stats-grid">
          <div class="stats-block">
            <h3>按岗位版本</h3>
            <el-empty v-if="!stats.job_versions.length" description="暂无岗位版本数据" :image-size="48" />
            <ul v-else class="stats-list">
              <li v-for="row in stats.job_versions.slice(0, 5)" :key="row.job_version_id">
                <span>{{ row.job }} · {{ row.version }}</span><small>{{ row.total }} 条 · 进行中 {{ row.in_progress }}</small>
              </li>
            </ul>
          </div>
          <div class="stats-block">
            <h3>按简历版本</h3>
            <el-empty v-if="!stats.resume_versions.length" description="暂无简历版本数据" :image-size="48" />
            <ul v-else class="stats-list">
              <li v-for="row in stats.resume_versions.slice(0, 5)" :key="row.resume_version_id">
                <span>{{ row.title }} · {{ row.version }}</span><small>{{ row.total }} 条 · 进行中 {{ row.in_progress }}</small>
              </li>
            </ul>
          </div>
        </div>
        <p class="stats-note">{{ stats.note }}</p>
        <p v-if="statsError" class="stats-error">{{ statsError }}</p>
      </section>
      <div class="pipeline" role="group" aria-label="投递状态筛选">
        <button type="button" class="pipe-chip" :class="{ active: !filter }" @click="filter = ''">
          <span>全部</span><strong>{{ applications.length }}</strong>
        </button>
        <button
          v-for="status in STATUSES"
          :key="status.value"
          type="button"
          class="pipe-chip"
          :class="{ active: filter === status.value }"
          @click="filter = status.value"
        >
          <span>{{ status.label }}</span><strong>{{ counts[status.value] || 0 }}</strong>
        </button>
      </div>

      <div class="layout">
        <aside class="create-panel">
          <h2>新建投递</h2>
          <label class="field">岗位版本<el-select v-model="jobVersionId" placeholder="选择已确认岗位"><el-option v-for="version in jobVersions" :key="version.id" :label="`${version.jobTitle} · 版本 ${version.number}`" :value="version.id" /></el-select></label>
          <label class="field">简历版本<el-select v-model="resumeVersionId" placeholder="选择已确认简历" @change="resetResumeFilter"><el-option v-for="version in confirmedResumes" :key="version.id" :label="`${version.resumeTitle} · 版本 ${version.number}`" :value="version.id" /></el-select></label>
          <label class="field">PDF（可选）<el-select v-model="documentId" placeholder="不选则标记待补材料"><el-option v-for="document in readyDocuments" :key="document.id" :label="`${document.page_count ?? '?'} 页 · ${document.id.slice(0, 8)}`" :value="document.id" /></el-select></label>
          <label class="field">渠道<el-input v-model="channel" maxlength="120" placeholder="内推 / 官网 / 招聘平台" /></label>
          <label class="field">备注<el-input v-model="notes" type="textarea" :rows="2" maxlength="2000" placeholder="可选" /></label>
          <el-button type="primary" :loading="creating" :disabled="!jobVersionId || !resumeVersionId" @click="create">创建投递</el-button>
          <p class="hint">没有 PDF 也能创建，会显示“待补材料”；补 PDF 后重新生成再关联。</p>
        </aside>

        <section class="list-panel">
          <p v-if="notice" class="notice" role="status">{{ notice }}</p>
          <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" />
          <el-empty v-if="!filtered.length" description="还没有投递记录；先从左侧创建一条。" />

          <ul v-else class="app-list">
            <li v-for="application in filtered" :key="application.id" class="app-card">
              <div class="app-head">
                <div>
                  <strong>{{ jobTitle(application) }}</strong>
                  <small>{{ resumeTitle(application) }}</small>
                </div>
                <el-tag :type="statusMeta(application.status).type" effect="light">{{ statusMeta(application.status).label }}</el-tag>
              </div>
              <div class="app-meta">
                <span>投递：{{ formatDate(application.applied_at) }}</span>
                <span v-if="application.channel">渠道：{{ application.channel }}</span>
                <a v-if="application.document_id" :href="`/api/documents/${application.document_id}/pdf`">下载 PDF</a>
                <span v-else class="missing">待补材料</span>
                <button type="button" class="link" @click="openCoverLetter(application)">求职信</button>
                <button type="button" class="link" @click="openInterviewPrep(application)">面试准备</button>
                <button type="button" class="link" @click="expandedId = expandedId === application.id ? '' : application.id">
                  {{ expandedId === application.id ? '收起历史' : `历史 ${application.events.length}` }}
                </button>
              </div>
              <p v-if="application.notes" class="app-notes">{{ application.notes }}</p>

              <div v-if="allowedTargets(application.status).length" class="status-edit">
                <el-select v-model="editFor(application).status" size="small" placeholder="下一状态">
                  <el-option v-for="target in allowedTargets(application.status)" :key="target.value" :label="target.label" :value="target.value" />
                </el-select>
                <el-input v-model="editFor(application).note" size="small" maxlength="1000" placeholder="备注（可选）" />
                <el-button size="small" :disabled="!editFor(application).status" @click="changeStatus(application)">更新状态</el-button>
              </div>
              <p v-else class="terminal-note">该投递已进入终态，不再接受状态变更。</p>

              <ol v-if="expandedId === application.id" class="timeline">
                <li v-for="event in application.events" :key="event.id">
                  <span class="dot" aria-hidden="true" />
                  <div>
                    <strong>{{ event.from_status ? `${statusMeta(event.from_status).label} → ` : '' }}{{ statusMeta(event.to_status).label }}</strong>
                    <small>{{ formatDate(event.created_at) }}{{ event.note ? ` · ${event.note}` : '' }}</small>
                  </div>
                </li>
              </ol>
            </li>
          </ul>
        </section>
      </div>
    </template>

    <!-- 求职信抽屉：复用投递页，不新增路由；入口在每张投递卡片。 -->
    <el-drawer v-model="coverVisible" title="求职信" size="min(560px, 92vw)">
      <template v-if="coverApp">
        <p class="cover-sub">{{ jobTitle(coverApp) }}</p>
        <el-skeleton v-if="coverState === 'loading'" :rows="6" animated />
        <el-alert v-else-if="coverState === 'error'" type="error" :closable="false" show-icon :title="coverError">
          <el-button text type="primary" @click="openCoverLetter(coverApp)">重新加载</el-button>
        </el-alert>
        <div v-else-if="coverState === 'empty'" class="cover-empty">
          <el-empty description="这条投递还没有求职信" :image-size="72" />
          <el-button type="primary" :loading="coverGenerating" @click="generateCoverLetter">生成求职信</el-button>
          <p class="hint">只基于已确认简历与岗位要求起草；生成后仍是草稿，需你修改并保存。</p>
        </div>
        <template v-else-if="coverLetter">
          <div class="cover-head">
            <el-tag :type="canEditCoverLetter(coverLetter.status) ? 'warning' : 'info'" effect="plain">
              {{ coverLetter.status === 'draft' ? '草稿' : coverLetter.status }}
            </el-tag>
            <span v-if="!canEditCoverLetter(coverLetter.status)" class="hint">仅草稿可编辑，此版本只读。</span>
          </div>
          <label class="field">标题
            <el-input v-model="coverTitle" maxlength="200" :disabled="!canEditCoverLetter(coverLetter.status)" />
          </label>
          <label class="field">正文
            <el-input v-model="coverContent" type="textarea" :rows="12" class="cover-body" :disabled="!canEditCoverLetter(coverLetter.status)" />
          </label>
          <p v-if="coverError" class="cover-error" role="alert">{{ coverError }}</p>
          <p v-if="coverNotice" class="notice" role="status">{{ coverNotice }}</p>
          <section v-if="coverLetter.paragraphs?.length" class="cover-sources" aria-label="段落引用">
            <h3>段落引用</h3>
            <ol>
              <li v-for="(paragraph, index) in coverLetter.paragraphs" :key="index">
                <span class="cover-index">{{ index + 1 }}</span>
                <div>
                  <p class="cover-paragraph">{{ paragraph.text }}</p>
                  <small>引用条目 {{ paragraphSources(paragraph).items }} · 引用要求 {{ paragraphSources(paragraph).requirements }}</small>
                </div>
              </li>
            </ol>
            <p class="hint">引用编号在生成时固定，不可编辑；改正文不会自动重算引用。</p>
          </section>
        </template>
      </template>
      <template #footer>
        <el-button @click="coverVisible = false">关闭</el-button>
        <el-button v-if="coverLetter" @click="exportCoverLetter">导出 Markdown</el-button>
        <el-button v-if="coverLetter && canEditCoverLetter(coverLetter.status)" type="primary" :loading="coverSaving" @click="saveCoverLetter">保存</el-button>
      </template>
    </el-drawer>

    <!-- 面试准备抽屉：复用投递页，不新增路由；入口在每张投递卡片。 -->
    <el-drawer v-model="prepVisible" title="面试准备" size="min(620px, 94vw)">
      <template v-if="prepApp">
        <p class="prep-sub">{{ jobTitle(prepApp) }}</p>
        <el-skeleton v-if="prepState === 'loading'" :rows="8" animated />
        <el-alert v-else-if="prepState === 'error'" type="error" :closable="false" show-icon :title="prepError">
          <el-button text type="primary" @click="openInterviewPrep(prepApp)">重新加载</el-button>
        </el-alert>
        <div v-else-if="prepState === 'empty'" class="prep-empty">
          <el-empty description="这条投递还没有面试准备" :image-size="72" />
          <el-button type="primary" :loading="prepGenerating" @click="generateInterviewPrep">生成面试准备</el-button>
          <p class="hint">按投递固定的岗位版本与确认简历生成；只作准备提纲，不预测面试结果。</p>
          <p v-if="prepError" class="prep-error" role="alert">{{ prepError }}</p>
        </div>
        <template v-else-if="prep">
          <div class="prep-head">
            <el-tag :type="canEditInterviewPrep(prep.status) ? 'warning' : 'info'" effect="plain">
              {{ canEditInterviewPrep(prep.status) ? '草稿' : prep.status }}
            </el-tag>
            <span class="hint">{{ prepQuestions.length }} 个问题 · {{ prepWeaknessList.length }} 条事实缺口</span>
          </div>
          <p class="prep-note">STAR 提纲与证据来自生成时的事实快照，只读；问题文本和事实缺口可改。</p>
          <p v-if="!canEditInterviewPrep(prep.status)" class="hint">仅草稿可编辑，此版本只读。</p>

          <ol v-if="prepQuestions.length" class="prep-questions">
            <li v-for="(item, index) in prepQuestions" :key="index" class="prep-question" :class="{ 'needs-fact': item.need_fact }">
              <div class="prep-index" aria-hidden="true">{{ index + 1 }}</div>
              <div class="prep-body">
                <label class="field">
                  <span>问题</span>
                  <el-input
                    v-model="item.question"
                    type="textarea"
                    :autosize="{ minRows: 1, maxRows: 3 }"
                    maxlength="500"
                    :disabled="!canEditInterviewPrep(prep.status)"
                  />
                </label>
                <div class="prep-meta">
                  <el-radio-group v-model="item.practice_status" size="small" :disabled="!canEditInterviewPrep(prep.status)" aria-label="练习标注">
                    <el-radio-button value="todo">待标注</el-radio-button>
                    <el-radio-button value="cannot">不会</el-radio-button>
                    <el-radio-button value="need_fact">需补事实</el-radio-button>
                    <el-radio-button value="ready">已准备</el-radio-button>
                  </el-radio-group>
                  <el-tag v-if="item.need_fact" type="warning" effect="light" size="small">需补事实</el-tag>
                  <span class="prep-evidence">证据 {{ evidenceCount(item) }} 条</span>
                </div>
                <dl class="star">
                  <div v-for="part in STAR_PARTS" :key="part.key" class="star-row">
                    <dt>{{ part.label }}</dt>
                    <dd :class="{ 'star-empty': !item.star[part.key] }">{{ item.star[part.key] || '待补充' }}</dd>
                  </div>
                </dl>
              </div>
            </li>
          </ol>
          <p v-else class="hint">这份提纲没有问题。</p>

          <label class="field prep-weaknesses">
            <span>事实缺口（每行一条）</span>
            <el-input
              v-model="prepWeaknesses"
              type="textarea"
              :rows="4"
              maxlength="2000"
              :disabled="!canEditInterviewPrep(prep.status)"
              placeholder="例如：项目缺少量化结果"
            />
          </label>
          <p v-if="prepError" class="prep-error" role="alert">{{ prepError }}</p>
          <p v-if="prepNotice" class="notice" role="status">{{ prepNotice }}</p>
        </template>
      </template>
      <template #footer>
        <el-button @click="prepVisible = false">关闭</el-button>
        <el-button v-if="prep && canEditInterviewPrep(prep.status)" type="primary" :loading="prepSaving" @click="saveInterviewPrep">保存</el-button>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.applications { max-width: 1180px; }
.stats-panel { margin-bottom: 18px; padding: 18px; border: 1px solid #dfe8e1; border-radius: 12px; background: #fff; }
.stats-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.stats-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.stats-head h2 { margin: 2px 0 0; font-size: 18px; color: #1f2d26; }
.stats-alert { margin: 12px 0; }
.funnel { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; margin: 14px 0; }
.funnel-step { display: grid; gap: 3px; padding: 10px; border-radius: 8px; background: #f2f7f3; }
.funnel-step small { color: #61746a; font-size: 12px; }
.funnel-step strong { color: #1f5a42; font-size: 22px; line-height: 1; }
.funnel-step span { color: #8a9a90; font-size: 11px; }
.stats-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.stats-block h3 { margin: 0 0 8px; font-size: 14px; color: #33463b; }
.stats-list { display: grid; gap: 7px; margin: 0; padding: 0; list-style: none; }
.stats-list li { display: flex; justify-content: space-between; gap: 12px; padding-bottom: 6px; border-bottom: 1px solid #eef3ef; color: #3f5147; font-size: 13px; }
.stats-list small { color: #7a8a80; }
.stats-note { margin: 12px 0 0; color: #7a8a80; font-size: 12px; line-height: 1.5; }
.stats-error { margin: 8px 0 0; color: #8e302d; font-size: 12px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 22px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: 0.14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(24px, 3vw, 32px); line-height: 1.3; color: #1f2d26; max-width: 20em; }
.lede { margin: 10px 0 0; color: #5d6d63; max-width: 48em; line-height: 1.6; }
.pipeline { display: flex; gap: 8px; overflow-x: auto; padding-bottom: 8px; margin-bottom: 18px; }
.pipe-chip { display: inline-flex; align-items: center; gap: 8px; padding: 8px 12px; border: 1px solid #dbe3dc; border-radius: 999px; background: #fff; color: #52645a; cursor: pointer; white-space: nowrap; }
.pipe-chip strong { color: #28664f; }
.pipe-chip.active { border-color: #28664f; background: #eef6f1; color: #1f5a42; }
.pipe-chip:focus-visible { outline: 3px solid #9fbfae; outline-offset: 2px; }
.layout { display: grid; grid-template-columns: 320px minmax(0, 1fr); gap: 24px; align-items: start; }
.create-panel { display: grid; gap: 14px; padding: 20px; border: 1px solid #dbe3dc; border-radius: 10px; background: #fbfdfb; }
.create-panel h2 { margin: 0; font-size: 17px; color: #22302a; }
.field { display: grid; gap: 6px; font-size: 13px; color: #3f5147; font-weight: 600; }
.hint { margin: -4px 0 0; color: #7a8a80; font-size: 12px; line-height: 1.5; }
.list-panel { display: grid; gap: 12px; }
.notice { margin: 0; padding: 8px 10px; border-radius: 6px; background: #eaf5ee; color: #1f5a42; font-size: 13px; }
.app-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.app-card { padding: 16px; border: 1px solid #dbe3dc; border-radius: 10px; background: #fff; }
.app-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.app-head strong { display: block; color: #22302a; }
.app-head small { display: block; margin-top: 2px; color: #6a7a70; font-size: 12px; }
.app-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; margin-top: 10px; color: #52645a; font-size: 12.5px; }
.app-meta a { color: #28664f; }
.missing { color: #b4552d; }
.link { border: 0; padding: 0; background: none; color: #28664f; cursor: pointer; font-size: 12.5px; }
.link:focus-visible { outline: 2px solid #9fbfae; outline-offset: 2px; }
.app-notes { margin: 10px 0 0; color: #52645a; font-size: 13px; line-height: 1.5; }
.status-edit { display: grid; grid-template-columns: 160px minmax(0, 1fr) auto; gap: 8px; margin-top: 12px; }
.terminal-note { margin: 12px 0 0; color: #7a8a80; font-size: 12.5px; }
.timeline { list-style: none; margin: 14px 0 0; padding: 10px 0 0; border-top: 1px dashed #dbe3dc; display: grid; gap: 8px; }
.timeline li { display: flex; gap: 10px; align-items: flex-start; }
.dot { width: 7px; height: 7px; margin-top: 6px; border-radius: 50%; background: #9fbfae; flex: 0 0 auto; }
.timeline strong { display: block; font-size: 13px; color: #2d3e34; }
.timeline small { color: #7a8a80; font-size: 12px; }
/* 求职信抽屉：正文用衬线体，让“信”读起来像信，而不是又一块后台表单。 */
.cover-sub { margin: 0 0 14px; color: #6a7a70; font-size: 12.5px; overflow-wrap: anywhere; }
.cover-empty { display: grid; justify-items: center; gap: 10px; text-align: center; }
.cover-empty .hint { max-width: 24em; }
.cover-head { display: flex; align-items: center; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }
.cover-body :deep(.el-textarea__inner) { font-family: "Songti SC", "SimSun", Georgia, serif; font-size: 15px; line-height: 1.75; }
.cover-error { margin: 10px 0 0; padding: 8px 10px; border-radius: 6px; background: #fdecec; color: #8e302d; font-size: 13px; }
.cover-sources { margin-top: 18px; padding-top: 14px; border-top: 1px dashed #dbe3dc; }
.cover-sources h3 { margin: 0 0 10px; font-size: 14px; color: #33463b; }
.cover-sources ol { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.cover-sources li { display: flex; gap: 10px; align-items: flex-start; }
.cover-index { flex: 0 0 auto; width: 22px; height: 22px; border-radius: 50%; background: #eef6f1; color: #28664f; font-size: 12px; line-height: 22px; text-align: center; }
.cover-paragraph { margin: 0; color: #3f5147; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
.cover-sources small { display: block; margin-top: 4px; color: #7a8a80; font-size: 12px; }
/* 面试准备抽屉：像排练脚本，问题编号串成练习线；需补事实用暖黄标出。 */
.prep-sub { margin: 0 0 14px; color: #6a7a70; font-size: 12.5px; overflow-wrap: anywhere; }
.prep-empty { display: grid; justify-items: center; gap: 10px; text-align: center; }
.prep-empty .hint { max-width: 26em; }
.prep-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; flex-wrap: wrap; }
.prep-note { margin: 0 0 14px; color: #7a8a80; font-size: 12px; line-height: 1.6; }
.prep-questions { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.prep-question { display: grid; grid-template-columns: 26px minmax(0, 1fr); gap: 10px; padding: 14px 14px 14px 10px; border: 1px solid #dbe3dc; border-left: 3px solid #9fbfae; border-radius: 10px; background: #fbfdfb; }
.prep-question.needs-fact { border-left-color: #d99a4e; background: #fffaf0; }
.prep-index { width: 24px; height: 24px; border-radius: 50%; background: #eef6f1; color: #28664f; font-size: 12px; line-height: 24px; text-align: center; }
.prep-question.needs-fact .prep-index { background: #fdf0d9; color: #8a5a1f; }
.prep-body { min-width: 0; display: grid; gap: 8px; }
.prep-body .field span { font-size: 12px; color: #61746a; }
.prep-body :deep(.el-textarea__inner) { font-size: 13px; line-height: 1.6; }
.prep-meta { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.prep-meta :deep(.el-radio-group) { flex-wrap: wrap; }
.prep-evidence { color: #7a8a80; font-size: 12px; }
.star { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 12px; margin: 0; padding: 10px; border-radius: 8px; background: #f2f7f3; }
.star-row { display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 6px; align-items: start; }
.star dt { color: #28664f; font-size: 12px; font-weight: 600; }
.star dd { margin: 0; color: #3f5147; font-size: 12.5px; line-height: 1.55; overflow-wrap: anywhere; }
.star dd.star-empty { color: #9aa79f; }
.prep-weaknesses { margin-top: 16px; }
.prep-error { margin: 10px 0 0; padding: 8px 10px; border-radius: 6px; background: #fdecec; color: #8e302d; font-size: 13px; }
@media (max-width: 620px) { .star { grid-template-columns: 1fr; } .prep-question { grid-template-columns: 22px minmax(0, 1fr); padding: 12px 10px 12px 8px; } }
@media (max-width: 980px) { .layout { grid-template-columns: 1fr; } }
@media (max-width: 620px) { .page-head { flex-direction: column; } .status-edit { grid-template-columns: 1fr; } .funnel { grid-template-columns: repeat(3, minmax(0, 1fr)); } .stats-grid { grid-template-columns: 1fr; } }
</style>
