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
/** 看板列定义：只决定展示分组，不参与状态机。 */
type Lane = { key: string; label: string; hint: string; statuses: string[] }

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
// 契约 §4.6 的展示映射：pending / applied+screening+assessment / interview / offer+rejected+withdrawn。
// 更新状态仍走 /api/applications/{id}/status，界面不提供任意跳转。
const LANES: Lane[] = [
  { key: 'pending', label: '待投递', hint: '材料就绪，还没投出', statuses: ['pending'] },
  { key: 'sent', label: '已投递', hint: '已投出，等回音', statuses: ['applied', 'screening', 'assessment'] },
  { key: 'interview', label: '面试中', hint: '进入面试环节', statuses: ['interview'] },
  { key: 'closed', label: '已结束', hint: 'Offer 与终止归档', statuses: ['offer', 'rejected', 'withdrawn'] },
]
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
// 看板只重排 filtered，不新增请求；筛选条清空时四列即全部记录。
const lanes = computed(() =>
  LANES.map((lane) => ({ ...lane, items: filtered.value.filter((application) => laneOf(application.status) === lane.key) })),
)
// 编辑中的缺口以多行文本保存，计数要跟着输入实时变，不能再用服务端旧数组。
const prepWeaknessList = computed(() => parseWeaknesses(prepWeaknesses.value))

function statusMeta(value: string) {
  return STATUSES.find((status) => status.value === value) || { value, label: value, type: 'info' as const }
}
/** 未知状态归入「已结束」，避免记录在四列看板上消失。 */
function laneOf(status: string) {
  const lane = LANES.find((item) => item.statuses.includes(status))
  return lane ? lane.key : 'closed'
}
/** 状态标签只决定展示色；状态含义始终由文字表达，不靠颜色单独传递。 */
function statusPill(value: string) {
  if (value === 'interview' || value === 'offer') return 'pill ok'
  if (value === 'screening' || value === 'assessment') return 'pill warn'
  if (value === 'pending' || value === 'applied') return 'pill info'
  return 'pill'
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
/** 关键日期：有投递时间用它，没有就用创建时间，并写明是哪一种。 */
function keyDate(application: Application) {
  return application.applied_at ? `投递 ${formatDate(application.applied_at)}` : `创建 ${formatDate(application.created_at)}`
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
        <h1>投递跟踪</h1>
        <p class="lede">记录每一次推进，也保留当时投出的那一版。看板只做分组展示，状态更新仍走服务端校验。</p>
      </div>
      <div class="actions">
        <span v-if="applications.length" class="pill">{{ applications.length }} 条投递</span>
      </div>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="6" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" class="page-alert" />

      <div class="toolbar" role="group" aria-label="按投递状态筛选">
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

      <section v-if="state === 'empty'" class="panel panel-pad empty-lane">
        <h2>还没有投递记录</h2>
        <p>在下方「记录一条投递」里固定岗位版本、确认简历与 PDF；之后每一次推进都会追加历史。</p>
      </section>

      <div v-else class="kanban">
        <section v-for="lane in lanes" :key="lane.key" class="lane" :aria-labelledby="`lane-${lane.key}`">
          <div class="lanehead">
            <div>
              <h2 :id="`lane-${lane.key}`">{{ lane.label }}</h2>
              <p>{{ lane.hint }}</p>
            </div>
            <span class="lane-count num">{{ lane.items.length }}</span>
          </div>
          <ul v-if="lane.items.length" class="lane-body">
            <li v-for="application in lane.items" :key="application.id" class="app-card">
              <div class="app-head">
                <h3>{{ jobTitle(application) }}</h3>
                <span :class="statusPill(application.status)">{{ statusMeta(application.status).label }}</span>
              </div>
              <p class="app-version">{{ resumeTitle(application) }}</p>
              <dl class="app-facts">
                <div><dt>关键日期</dt><dd>{{ keyDate(application) }}</dd></div>
                <div v-if="application.channel"><dt>渠道</dt><dd>{{ application.channel }}</dd></div>
                <div>
                  <dt>材料</dt>
                  <dd>
                    <a v-if="application.document_id" :href="`/api/documents/${application.document_id}/pdf`">下载 PDF</a>
                    <span v-else class="missing">待补材料</span>
                  </dd>
                </div>
              </dl>
              <p v-if="application.notes" class="app-notes">{{ application.notes }}</p>
              <div class="app-links">
                <button type="button" class="link" @click="openCoverLetter(application)">求职信</button>
                <button type="button" class="link" @click="openInterviewPrep(application)">面试准备</button>
                <button type="button" class="link" @click="expandedId = expandedId === application.id ? '' : application.id">
                  {{ expandedId === application.id ? '收起历史' : `历史 ${application.events.length}` }}
                </button>
              </div>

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
          <p v-else class="lane-empty">没有记录</p>
        </section>
      </div>

      <section class="panel create-panel" aria-labelledby="create-heading">
        <div class="panel-pad">
          <div class="panelhead">
            <div>
              <h2 id="create-heading">记录一条投递</h2>
              <p>创建时固定引用岗位版本、确认简历与 PDF；之后主简历怎么改，都不影响这条记录。</p>
            </div>
          </div>
          <div class="create-grid">
            <label class="field">
              <span class="field-label">岗位版本</span>
              <el-select v-model="jobVersionId" placeholder="选择已确认岗位">
                <el-option v-for="version in jobVersions" :key="version.id" :label="`${version.jobTitle} · 版本 ${version.number}`" :value="version.id" />
              </el-select>
            </label>
            <label class="field">
              <span class="field-label">简历版本</span>
              <el-select v-model="resumeVersionId" placeholder="选择已确认简历" @change="resetResumeFilter">
                <el-option v-for="version in confirmedResumes" :key="version.id" :label="`${version.resumeTitle} · 版本 ${version.number}`" :value="version.id" />
              </el-select>
            </label>
            <label class="field">
              <span class="field-label">PDF（可选）</span>
              <el-select v-model="documentId" placeholder="不选则标记待补材料">
                <el-option v-for="document in readyDocuments" :key="document.id" :label="`${document.page_count ?? '?'} 页 · ${document.id.slice(0, 8)}`" :value="document.id" />
              </el-select>
            </label>
            <label class="field">
              <span class="field-label">渠道</span>
              <el-input v-model="channel" maxlength="120" placeholder="内推 / 官网 / 招聘平台" />
            </label>
            <label class="field field-wide">
              <span class="field-label">备注（可选）</span>
              <el-input v-model="notes" type="textarea" :rows="2" maxlength="2000" placeholder="例如：内推人、面试轮次安排" />
            </label>
          </div>
          <div class="create-actions">
            <el-button
              type="primary"
              :loading="creating"
              :disabled="!jobVersionId || !resumeVersionId"
              :title="!jobVersionId || !resumeVersionId ? '先选择岗位版本与简历版本' : ''"
              @click="create"
            >创建投递</el-button>
            <p class="field-hint">没有 PDF 也能创建，会显示“待补材料”；补 PDF 后重新生成再关联。</p>
          </div>
        </div>
      </section>

      <section v-if="stats" class="panel stats-panel" aria-label="投递统计">
        <div class="panel-pad">
          <div class="panelhead">
            <div>
              <h2>投递统计</h2>
              <p>漏斗、渠道与阶段平均耗时；样本不足时只作记录。</p>
            </div>
            <div class="stats-actions">
              <span class="pill">样本 {{ stats.sample_size }} 条</span>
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
          <p v-if="statsError" class="stats-error" role="alert">{{ statsError }}</p>
        </div>
      </section>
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
          <p class="field-hint">只基于已确认简历与岗位要求起草；生成后仍是草稿，需你修改并保存。</p>
        </div>
        <template v-else-if="coverLetter">
          <div class="cover-head">
            <el-tag :type="canEditCoverLetter(coverLetter.status) ? 'warning' : 'info'" effect="plain">
              {{ coverLetter.status === 'draft' ? '草稿' : coverLetter.status }}
            </el-tag>
            <span v-if="!canEditCoverLetter(coverLetter.status)" class="field-hint">仅草稿可编辑，此版本只读。</span>
          </div>
          <label class="field">
            <span class="field-label">标题</span>
            <el-input v-model="coverTitle" maxlength="200" :disabled="!canEditCoverLetter(coverLetter.status)" />
          </label>
          <label class="field">
            <span class="field-label">正文</span>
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
            <p class="field-hint">引用编号在生成时固定，不可编辑；改正文不会自动重算引用。</p>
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
          <p class="field-hint">按投递固定的岗位版本与确认简历生成；只作准备提纲，不预测面试结果。</p>
          <p v-if="prepError" class="prep-error" role="alert">{{ prepError }}</p>
        </div>
        <template v-else-if="prep">
          <div class="prep-head">
            <el-tag :type="canEditInterviewPrep(prep.status) ? 'warning' : 'info'" effect="plain">
              {{ canEditInterviewPrep(prep.status) ? '草稿' : prep.status }}
            </el-tag>
            <span class="field-hint">{{ prepQuestions.length }} 个问题 · {{ prepWeaknessList.length }} 条事实缺口</span>
          </div>
          <p class="prep-note">STAR 提纲与证据来自生成时的事实快照，只读；问题文本和事实缺口可改。</p>
          <p v-if="!canEditInterviewPrep(prep.status)" class="field-hint">仅草稿可编辑，此版本只读。</p>

          <ol v-if="prepQuestions.length" class="prep-questions">
            <li v-for="(item, index) in prepQuestions" :key="index" class="prep-question" :class="{ 'needs-fact': item.need_fact }">
              <div class="prep-index" aria-hidden="true">{{ index + 1 }}</div>
              <div class="prep-body">
                <label class="field">
                  <span class="field-label">问题</span>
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
          <p v-else class="field-hint">这份提纲没有问题。</p>

          <label class="field prep-weaknesses">
            <span class="field-label">事实缺口（每行一条）</span>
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
/* 看板：四列在桌面铺满内容区，列本身是浅灰工作台，卡片是白纸面。 */
.kanban { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; align-items: start; }
.lane { padding: 14px; border-radius: var(--radius); background: var(--soft); min-height: 420px; }
.lanehead { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; padding: 2px 3px 14px; }
.lanehead h2 { font-size: var(--font-size-section); }
.lanehead p { margin-top: 3px; color: var(--muted); font-size: 12px; }
.lane-count { color: var(--muted); font-size: 12px; }
.lane-body { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.lane-empty { margin: 0; padding: 22px 12px; border: 1px dashed var(--control-line); border-radius: var(--radius-sm); color: var(--muted); font-size: 12px; text-align: center; }

/* 卡片：公司/岗位在上，关键日期与固定版本用定义列表读起来像账本条目。 */
.app-card { padding: 16px 14px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); }
.app-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
.app-head h3 { font-size: 14px; line-height: 1.45; overflow-wrap: anywhere; }
.app-version { margin-top: 4px; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.app-facts { display: grid; gap: 6px; margin: 12px 0 0; }
.app-facts > div { display: grid; grid-template-columns: 52px minmax(0, 1fr); gap: 8px; }
.app-facts dt { color: var(--muted); font-size: 12px; }
.app-facts dd { margin: 0; font-size: 12.5px; overflow-wrap: anywhere; }
.app-facts a { color: var(--accent); }
.app-facts a:hover { text-decoration: underline; text-underline-offset: 3px; }
.missing { color: var(--warn); }
.app-notes { margin-top: 10px; color: var(--muted); font-size: 12.5px; line-height: 1.55; overflow-wrap: anywhere; }
.app-links { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 12px; }
.app-links .link { font-size: 12.5px; }
.app-links .link:hover { color: var(--ink); }

/* 更新入口：下拉 + 备注 + 按钮；窄列时整行堆叠，不做横向滚动。 */
.status-edit { display: grid; grid-template-columns: 1fr; gap: 6px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--row-line); }
.status-edit :deep(.el-select), .status-edit :deep(.el-input) { width: 100%; }
.status-edit :deep(.el-button) { width: 100%; }
.terminal-note { margin: 12px 0 0; padding-top: 12px; border-top: 1px solid var(--row-line); color: var(--muted); font-size: 12px; }

/* 历史：追加式时间线，点始终在中性结构色上，不用状态色。 */
.timeline { list-style: none; margin: 14px 0 0; padding: 10px 0 0; border-top: 1px solid var(--row-line); display: grid; gap: 8px; }
.timeline li { display: flex; gap: 10px; align-items: flex-start; }
.dot { width: 7px; height: 7px; margin-top: 6px; flex: 0 0 auto; border-radius: 50%; background: var(--control-line); }
.timeline strong { display: block; font-size: 12.5px; font-weight: 600; }
.timeline small { color: var(--muted); font-size: 12px; }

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
.empty-lane h2 { font-size: var(--font-size-section); }
.empty-lane p { margin-top: 8px; color: var(--muted); }

/* 新建投递：页面下方独立面板，字段三列，窄屏降列，不挤占看板宽度。 */
.create-panel { margin-top: 20px; }
.create-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px 16px; }
.create-grid .field-wide { grid-column: 1 / -1; }
.create-grid :deep(.el-select), .create-grid :deep(.el-input) { width: 100%; }
.create-actions { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin-top: 16px; }
.create-actions .field-hint { flex: 1 1 240px; }
/* 禁用态仍要可读：Element 默认禁用字色落在浅灰底上对比不足，这里统一改成次要文字色。 */
.create-actions :deep(.el-button.is-disabled),
.status-edit :deep(.el-button.is-disabled) { background: var(--soft); border-color: var(--control-line); color: var(--muted); }

/* 统计：与看板同语言的面板，数值用墨色、说明用次要文字。 */
.stats-panel { margin-top: 20px; }
.stats-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.stats-alert { margin-bottom: 14px; }
.funnel { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; margin-bottom: 20px; }
.funnel-step { display: grid; gap: 3px; padding: 12px; border-radius: var(--radius-sm); background: var(--soft); }
.funnel-step small { color: var(--muted); font-size: 12px; }
.funnel-step strong { font-size: 22px; font-weight: 600; line-height: 1.2; }
.funnel-step span { color: var(--muted); font-size: 12px; }
.stats-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px 24px; }
.stats-block h3 { margin-bottom: 10px; }
.stats-list { display: grid; gap: 7px; margin: 0; padding: 0; list-style: none; }
.stats-list li { display: flex; justify-content: space-between; gap: 12px; padding-bottom: 6px; border-bottom: 1px solid var(--row-line); font-size: 13px; }
.stats-list small { color: var(--muted); white-space: nowrap; }
.stats-note { margin-top: 16px; color: var(--muted); font-size: 12px; line-height: 1.6; }
.stats-error { margin-top: 8px; color: var(--warn); font-size: 12px; }

/* 求职信抽屉：正文用衬线体，让“信”读起来像信，而不是又一块后台表单。 */
.cover-sub, .prep-sub { margin-bottom: 14px; color: var(--muted); font-size: 12.5px; overflow-wrap: anywhere; }
.cover-empty, .prep-empty { display: grid; justify-items: center; gap: 10px; text-align: center; }
.cover-empty .field-hint, .prep-empty .field-hint { max-width: 26em; }
.cover-head, .prep-head { display: flex; align-items: center; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }
.cover-body :deep(.el-textarea__inner) { font-family: "Songti SC", "SimSun", Georgia, serif; font-size: 15px; line-height: 1.75; }
.cover-error, .prep-error { margin-top: 10px; padding: 9px 12px; border-radius: var(--radius-sm); background: var(--state-warn-bg); color: var(--warn); font-size: 13px; }
.cover-sources { margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--line); }
.cover-sources h3 { margin-bottom: 10px; }
.cover-sources ol { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.cover-sources li { display: flex; gap: 10px; align-items: flex-start; }
.cover-index { flex: 0 0 auto; width: 22px; height: 22px; border-radius: 50%; background: var(--soft); color: var(--muted); font-size: 12px; line-height: 22px; text-align: center; }
.cover-paragraph { margin: 0; color: var(--ink); font-family: "Songti SC", "SimSun", Georgia, serif; font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
.cover-sources small { display: block; margin-top: 4px; color: var(--muted); font-size: 12px; }

/* 面试准备抽屉：编号串成练习线；需补事实用提醒底色，不只靠颜色。 */
.prep-note { margin-bottom: 14px; color: var(--muted); font-size: 12px; line-height: 1.6; }
.prep-questions { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
.prep-question { display: grid; grid-template-columns: 26px minmax(0, 1fr); gap: 10px; padding: 14px 14px 14px 10px; border: 1px solid var(--line); border-left: 3px solid var(--control-line); border-radius: 8px; background: var(--surface); }
.prep-question.needs-fact { border-left-color: var(--warn); background: var(--state-warn-bg); }
.prep-index { width: 24px; height: 24px; border-radius: 50%; background: var(--soft); color: var(--muted); font-size: 12px; line-height: 24px; text-align: center; }
.prep-question.needs-fact .prep-index { background: var(--surface); color: var(--warn); }
.prep-body { min-width: 0; display: grid; gap: 8px; }
.prep-body :deep(.el-textarea__inner) { font-size: 13px; line-height: 1.6; }
.prep-meta { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.prep-meta :deep(.el-radio-group) { flex-wrap: wrap; }
.prep-evidence { color: var(--muted); font-size: 12px; }
.star { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 12px; margin: 0; padding: 10px; border-radius: var(--radius-sm); background: var(--soft); }
.star-row { display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 6px; align-items: start; }
.star dt { color: var(--muted); font-size: 12px; }
.star dd { margin: 0; font-size: 12.5px; line-height: 1.55; overflow-wrap: anywhere; }
.star dd.star-empty { color: #8d9298; }
.prep-weaknesses { margin-top: 16px; }

/* 断点：>900 四列；≤900 两列；≤680 单列堆叠，列标题与数量保留。 */
@media (max-width: 1150px) {
  .create-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  /* 1024 下四列各约 180px：收紧内边距，状态标签换到标题下一行，长中文标题才不挤成竖排。 */
  .kanban { gap: 12px; }
  .lane { padding: 10px; }
  .app-card { padding: 14px 11px; }
  .app-head { flex-direction: column; align-items: flex-start; gap: 6px; }
  .app-facts > div { grid-template-columns: 48px minmax(0, 1fr); gap: 6px; }
  .app-facts dt { font-size: 11.5px; white-space: nowrap; }
  .app-links { gap: 4px 10px; }
}
@media (max-width: 900px) {
  .kanban { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .lane { min-height: 0; }
  .funnel { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .stats-grid { grid-template-columns: 1fr; }
}
@media (max-width: 680px) {
  .kanban { grid-template-columns: 1fr; }
  .create-grid { grid-template-columns: 1fr; }
  .funnel { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .star { grid-template-columns: 1fr; }
  .prep-question { grid-template-columns: 22px minmax(0, 1fr); padding: 12px 10px 12px 8px; }
  /* 手机主标题 24px（规范 §3.2）；页面标题区改为上下排列，避免长标题挤压数量标签。 */
  .page-head { flex-direction: column; align-items: flex-start; }
  .page-head h1 { font-size: var(--font-size-page-title-mobile); }
  .page-head .actions { justify-content: flex-start; }
  .panelhead { flex-direction: column; align-items: flex-start; }
}
</style>
