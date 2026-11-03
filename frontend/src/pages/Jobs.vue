<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElButton, ElDialog, ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import {
  clampPage,
  companyLabel,
  compressJdImageFile,
  initialJdMode,
  pageCount,
  pageOfIndex,
  pageSlice,
  requirementPlaceholder,
  validateJdImageFile,
} from './jobsPage'

/**
 * 岗位与匹配页负责 Step 3 的人工确认流程。
 * 服务器保存版本与报告；页面只保存当前选择和交互状态。
 */
type State = 'loading' | 'empty' | 'error' | 'success'
type Requirement = { id?: string; category: string; text: string; weight: number; required: boolean; source_quote?: string | null; source?: string; position: number; confidence?: string; needs_review?: boolean }
// 员工字段 company / jd_image 由后端并行补齐；未就绪时按可选处理，页面降级为空而不是报错。
type JobVersion = { id: string; number: number; status: string; title: string; jd_text: string; jd_image?: string | null; requirements: Requirement[] }
type Job = { id: string; title: string; company?: string | null; versions: JobVersion[] }
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type SelectableResumeVersion = ResumeVersion & { resumeTitle: string }
type Evidence = { item_id: string; field: string; snippet: string; strength: string }
type MatchItem = { requirement_id: string; requirement_text: string; category: string; required: boolean; status: string; score: number | null; reason: string; evidence: Evidence[] }
type MatchReport = { id: string; created_at: string | null; resume_version_id: string; job_version_id: string; rule_version: string; overall_score: number | null; weighted_coverage: number; evidence_coverage: number; required_coverage: number; hard_status: string; confidence: number; summary: { unknown_count: number; requirement_count: number }; items: MatchItem[] }
// 版本历史来自 GET /jobs/{id}/versions；字段按可选处理，缺日期/计数时显示“未知”，不整块报错。
type VersionSummary = { id: string; number: number; status: string; title: string; jd_text?: string; jd_image?: string | null; requirements_count?: number; created_at?: string | null; confirmed_at?: string | null }
type RequirementDiff = { category?: string; text?: string; weight?: number; required?: boolean }
// diff 字段同样按可选处理：后端契约已冻结，但 UI 不应因少一个字段白屏。
type VersionDiff = {
  title?: { before?: string | null; after?: string | null }
  jd_text?: { before?: string | null; after?: string | null }
  requirements?: { added?: RequirementDiff[]; removed?: RequirementDiff[]; changed?: Array<{ before?: RequirementDiff; after?: RequirementDiff }> }
}

const router = useRouter()
const state = ref<State>('loading')
const error = ref('')
const jobs = ref<Job[]>([])
const resumes = ref<Resume[]>([])
const selectedJobVersionId = ref('')
const selectedResumeVersionId = ref('')
const title = ref('')
// 公司名存在岗位（Job）级：切版本不换公司，草稿可改，已确认只读展示。
const company = ref('')
const jdText = ref('')
// 文字与图片两份 JD 分开保存，切换模式不销毁另一份（契约 §2.2）。
const jdMode = ref<'text' | 'image'>('text')
const jdImage = ref('')
const imageBusy = ref(false)
const imageError = ref('')
const requirements = ref<Requirement[]>([])
const report = ref<MatchReport | null>(null)
const history = ref<MatchReport[]>([])
const saving = ref(false)
const running = ref(false)
const extracting = ref(false)
const aiNotice = ref('')
const versions = ref<VersionSummary[]>([])
const versionsState = ref<'idle' | 'loading' | 'error' | 'success'>('idle')
const versionsError = ref('')
const versionDiff = ref<VersionDiff | null>(null)
const versionBusy = ref(false)
const versionError = ref('')
const diffOpen = ref(false)
const diffState = ref<'idle' | 'loading' | 'error' | 'success'>('idle')
const diffError = ref('')
// 岗位搜索只过滤已加载的列表，不发新请求；按岗位名称或公司名称匹配，命中后回到第 1 页。
const jobQuery = ref('')
// 客户端分页：列表下方「上一页 / 第 x/y 页 / 共 n 个 / 下一页」，不改后端分页接口。
const pageIndex = ref(1)

// 新建岗位弹窗：标题必填，公司与 JD 文字选填；失败就地提示，不关闭弹窗。
const createOpen = ref(false)
const creating = ref(false)
const createError = ref('')
const createFormRef = ref<FormInstance>()
// 岗位内容与版本改为弹窗：点左栏「查看」打开；取消只关闭弹窗，不改内容。
const editorOpen = ref(false)
const createForm = reactive({ title: '', company: '', jd_text: '' })
const createRules: FormRules<typeof createForm> = {
  title: [{ required: true, message: '请输入岗位名称', trigger: 'blur' }],
}

const selectedJobVersion = computed(() => jobs.value.flatMap((job) => job.versions).find((version) => version.id === selectedJobVersionId.value))
const selectedJob = computed(() => jobs.value.find((job) => job.versions.some((version) => version.id === selectedJobVersionId.value)))
/** 搜索框为纯展示过滤：不改选中岗位，也不改写列表数据。 */
const visibleJobs = computed(() => {
  const query = jobQuery.value.trim().toLowerCase()
  if (!query) return jobs.value
  return jobs.value.filter((job) => job.title.toLowerCase().includes(query) || (job.company || '').toLowerCase().includes(query))
})
// 页码统一经 page 收敛：删除岗位或搜索后列表变短，也不会停在空白页。
const totalPages = computed(() => pageCount(visibleJobs.value.length))
const page = computed(() => clampPage(pageIndex.value, visibleJobs.value.length))
const pageJobs = computed(() => pageSlice(visibleJobs.value, page.value))

function goPage(next: number) {
  pageIndex.value = clampPage(next, visibleJobs.value.length)
}

// 搜索条件变了必须回第 1 页，否则用户会落在“结果只有 1 页但页码是 3”的空列表上。
watch(jobQuery, () => { pageIndex.value = 1 })

// 外部选中（版本历史、保存后重新加载、新建岗位）不在当前页时自动跳到它所在的页。
watch(selectedJobVersionId, (versionId) => {
  const index = visibleJobs.value.findIndex((job) => job.versions.some((version) => version.id === versionId))
  if (index >= 0) pageIndex.value = pageOfIndex(index)
})

// 接口失败时用内嵌版本兜底，至少还能切换/对比，不让整个岗位编辑器不可用。
const versionRows = computed<VersionSummary[]>(() => {
  if (versionsState.value === 'success' && versions.value.length) return versions.value
  const job = selectedJob.value
  if (!job) return []
  return job.versions.map((version) => ({
    id: version.id,
    number: version.number,
    status: version.status,
    title: version.title,
    jd_text: version.jd_text,
    requirements_count: version.requirements.length,
    created_at: null,
    confirmed_at: null,
  }))
})
const hasDraft = computed(() => versionRows.value.some((version) => version.status === 'draft'))
const previousVersion = computed(() => {
  const current = selectedJobVersion.value
  const job = selectedJob.value
  if (!current || !job) return null
  // 只用“当前岗位且加载成功”的版本列表；切换岗位的瞬间不能拿上一个岗位的版本算上一版。
  const list: Array<{ id: string; number: number }> = versionsState.value === 'success' && versions.value.length ? versions.value : job.versions
  return list.filter((version) => version.number < current.number).sort((a, b) => b.number - a.number)[0] ?? null
})
const selectedResumeVersion = computed(() => resumes.value.flatMap((resume) => resume.versions).find((version) => version.id === selectedResumeVersionId.value))
const canEdit = computed(() => selectedJobVersion.value?.status === 'draft')
const canMatch = computed(() => selectedJobVersion.value?.status === 'confirmed' && selectedResumeVersion.value?.status === 'confirmed' && !running.value)
const confirmedResumeVersions = computed<SelectableResumeVersion[]>(() => resumes.value.flatMap((resume) => resume.versions.filter((version) => version.status === 'confirmed').map((version) => ({ ...version, resumeTitle: resume.title }))))

/**
 * 报告里的“来源”取当前岗位版本里同一要求的 JD 引用。
 * 报告本身只带 requirement_id，所以只在报告属于当前版本时关联，避免张冠李戴。
 */
const requirementSource = computed(() => {
  const map = new Map<string, { quote: string; source: string }>()
  if (!report.value || report.value.job_version_id !== selectedJobVersionId.value) return map
  for (const item of requirements.value) {
    if (!item.id) continue
    map.set(item.id, { quote: item.source_quote || '', source: item.source || '' })
  }
  return map
})
const reportResumeLabel = computed(() => {
  const current = report.value
  if (!current) return ''
  for (const resume of resumes.value) {
    const version = resume.versions.find((item) => item.id === current.resume_version_id)
    if (version) return `${resume.title} · V${version.number}`
  }
  return '简历版本未知'
})
const reportScore = computed(() => (report.value?.overall_score === null || report.value?.overall_score === undefined ? '未知' : String(Math.round(report.value.overall_score * 100))))
// 报告头部用「公司 · 岗位名」；公司名来自岗位级字段，缺失时只显示岗位名。
const jobCompany = computed(() => (selectedJob.value?.company || '').trim())
const reportHeadline = computed(() => companyLabel(jobCompany.value, selectedJobVersion.value?.title))

function messageFrom(response: Response, fallback: string) {
  return response.json().then((body) => body?.detail?.message || body?.detail?.code || fallback).catch(() => fallback)
}

async function load(preferredVersionId?: string) {
  state.value = 'loading'
  error.value = ''
  try {
    const [jobsResponse, resumesResponse] = await Promise.all([fetch('/api/jobs'), fetch('/api/resumes')])
    if (!jobsResponse.ok) throw new Error(await messageFrom(jobsResponse, '岗位加载失败'))
    if (!resumesResponse.ok) throw new Error(await messageFrom(resumesResponse, '简历加载失败'))
    jobs.value = await jobsResponse.json()
    resumes.value = await resumesResponse.json()
    state.value = jobs.value.length ? 'success' : 'empty'
    if (jobs.value.length) {
      // 保存/新建版本后仍停在原版本；找不到指定版本时退回第一个岗位的最新版。
      const all = jobs.value.flatMap((job) => job.versions)
      selectJob(all.find((version) => version.id === preferredVersionId) || jobs.value[0].versions[0])
    }
    const confirmedResume = resumes.value.flatMap((resume) => resume.versions).find((version) => version.status === 'confirmed')
    if (confirmedResume) selectedResumeVersionId.value = confirmedResume.id
    await loadHistory()
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '加载失败'
  }
}

/** 用服务端当前版本回填编辑态；切换版本与取消弹窗都走这里，避免半截本地修改残留。 */
function resetEditorState() {
  const version = selectedJob.value?.versions.find((item) => item.id === selectedJobVersionId.value)
  if (!version) return
  title.value = version.title
  // 公司名是岗位级的：切版本沿用同一公司；未保存的草稿修改会在这里被服务端值覆盖。
  company.value = selectedJob.value?.company || ''
  jdText.value = version.jd_text
  jdImage.value = version.jd_image || ''
  jdMode.value = initialJdMode(version.jd_text, version.jd_image)
  imageError.value = ''
  requirements.value = version.requirements.map((item, index) => ({ ...item, position: index }))
}

function selectJob(version: JobVersion) {
  selectedJobVersionId.value = version.id
  resetEditorState()
  report.value = null
  versionDiff.value = null
  versionError.value = ''
  diffOpen.value = false
  diffState.value = 'idle'
  diffError.value = ''
  void loadVersions()
  void loadHistory()
}

/** 版本历史与 diff 只走服务端；不用本地缓存伪造历史。 */
async function loadVersions() {
  const job = selectedJob.value
  if (!job) {
    versions.value = []
    versionsState.value = 'idle'
    versionsError.value = ''
    return
  }
  versionsState.value = 'loading'
  versionsError.value = ''
  try {
    const response = await fetch(`/api/jobs/${job.id}/versions`)
    if (!response.ok) throw new Error(await messageFrom(response, '版本历史加载失败'))
    const data = await response.json()
    versions.value = Array.isArray(data) ? data : []
    versionsState.value = 'success'
  } catch (cause) {
    versions.value = []
    versionsState.value = 'error'
    versionsError.value = cause instanceof Error ? cause.message : '版本历史加载失败'
  }
}

function selectVersion(version: VersionSummary) {
  const full = selectedJob.value?.versions.find((item) => item.id === version.id)
  if (full) {
    selectJob(full)
    return
  }
  // 历史接口返回了 /api/jobs 尚未包含的版本（例如刚在别的窗口创建），重新拉取后再选中。
  void load(version.id)
}

async function createNewVersion() {
  const current = selectedJobVersion.value
  if (!selectedJob.value || !current || versionBusy.value) return
  versionBusy.value = true
  versionError.value = ''
  try {
    const response = await fetch(`/api/jobs/${selectedJob.value.id}/versions`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ from_version_id: current.id }),
    })
    if (!response.ok) throw new Error(await messageFrom(response, '新建版本失败'))
    const created = await response.json().catch(() => null)
    await load(created?.id || current.id)
    if (created?.id && selectedJobVersionId.value !== created.id) {
      versionError.value = '新草稿已创建，但岗位列表还没返回该版本，请刷新页面重试'
    }
  } catch (cause) {
    const message = cause instanceof Error ? cause.message : '新建版本失败'
    // 后端固定错误码：已有草稿时拒绝新建。翻译成可操作的中文，同时保留 code 方便排障。
    versionError.value = message.includes('job_version_draft_exists')
      ? '当前岗位已有草稿版本，请先编辑或确认它（job_version_draft_exists）'
      : message
  } finally {
    versionBusy.value = false
  }
}

function toggleDiff() {
  if (!previousVersion.value) return
  if (diffOpen.value) {
    diffOpen.value = false
    return
  }
  diffOpen.value = true
  void loadDiff()
}

async function loadDiff() {
  const current = selectedJobVersion.value
  const previous = previousVersion.value
  if (!current || !previous) return
  diffState.value = 'loading'
  diffError.value = ''
  versionDiff.value = null
  try {
    const response = await fetch(`/api/job-versions/${previous.id}/diff/${current.id}`)
    if (!response.ok) throw new Error(await messageFrom(response, '版本对比失败'))
    versionDiff.value = await response.json()
    diffState.value = 'success'
  } catch (cause) {
    diffState.value = 'error'
    diffError.value = cause instanceof Error ? cause.message : '版本对比失败'
  }
}

const diffAdded = computed(() => versionDiff.value?.requirements?.added ?? [])
const diffRemoved = computed(() => versionDiff.value?.requirements?.removed ?? [])
const diffChanged = computed(() => versionDiff.value?.requirements?.changed ?? [])

function statusText(status?: string) {
  return status === 'confirmed' ? '已确认' : status === 'draft' ? '草稿' : status || '—'
}

const CATEGORY_TEXT: Record<string, string> = { skill: '技能', experience: '经验', education: '学历', certificate: '证书', language: '语言', other: '其他' }
function categoryText(category?: string) {
  return category ? CATEGORY_TEXT[category] || category : '未分类'
}

// 要求分类按契约固定五项：技能 / 经验 / 学历 / 证书 / 其他。
const CATEGORY_OPTIONS = [
  { value: 'skill', label: '技能' },
  { value: 'experience', label: '经验' },
  { value: 'education', label: '学历' },
  { value: 'certificate', label: '证书' },
  { value: 'other', label: '其他' },
]
/**
 * 旧数据里可能有 language 等非契约分类：把当前值补成只读选项，
 * 否则下拉框显示空白，编辑旧岗位时分类会被静默改掉。
 */
function categoryOptions(current?: string) {
  if (!current || CATEGORY_OPTIONS.some((option) => option.value === current)) return CATEGORY_OPTIONS
  return [...CATEGORY_OPTIONS, { value: current, label: categoryText(current) }]
}

// 状态文案按规范用的三种说法；missing_evidence 与 unknown 语义不同，不能合并成一句话。
const STATUS_TEXT: Record<string, string> = { matched: '有证据', partial: '部分证据', unknown: '信息不足', missing_evidence: '缺少证据' }
const STATUS_TONE: Record<string, string> = { matched: 'ok', partial: 'warn', unknown: 'info', missing_evidence: 'warn' }
function matchStatusText(status?: string) {
  return (status && STATUS_TEXT[status]) || '未知状态'
}
function matchStatusTone(status?: string) {
  return (status && STATUS_TONE[status]) || 'info'
}

const HARD_TEXT: Record<string, string> = { passed: '通过', failed: '不通过', unknown: '未知' }
function hardText(status?: string) {
  return (status && HARD_TEXT[status]) || '未知'
}
function hardTone(status?: string) {
  return status === 'passed' ? 'ok' : status === 'failed' ? 'warn' : 'info'
}

// 来源字段由后端写入（ai / user）；未知值原样展示，方便排障。
const SOURCE_TEXT: Record<string, string> = { ai: 'AI 提取', user: '手动录入' }
function requirementQuote(itemId: string) {
  return requirementSource.value.get(itemId)?.quote || ''
}
function requirementOrigin(itemId: string) {
  const source = requirementSource.value.get(itemId)?.source
  return source ? SOURCE_TEXT[source] || source : '来源未标注'
}

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString('zh-CN')
}

function requirementCount(version: VersionSummary) {
  if (typeof version.requirements_count === 'number') return version.requirements_count
  const embedded = selectedJob.value?.versions.find((item) => item.id === version.id)
  return embedded ? embedded.requirements.length : '—'
}

function diffText(value?: string | null) {
  return value?.trim() ? value : '（空）'
}

function requirementMeta(item?: RequirementDiff) {
  if (!item) return '—'
  return `${categoryText(item.category)} · 权重 ${item.weight ?? '—'}${item.required ? ' · 必选' : ''}`
}

/** 只列出真正变化的字段，避免把“修改”写成一大段前后全文。 */
function changeMeta(before?: RequirementDiff, after?: RequirementDiff) {
  const from = before ?? {}
  const to = after ?? {}
  const changes: string[] = []
  if (from.category !== to.category) changes.push(`分类 ${categoryText(from.category)} → ${categoryText(to.category)}`)
  if (from.weight !== to.weight) changes.push(`权重 ${from.weight ?? '—'} → ${to.weight ?? '—'}`)
  if (Boolean(from.required) !== Boolean(to.required)) changes.push(`必选 ${from.required ? '是' : '否'} → ${to.required ? '是' : '否'}`)
  return changes.length ? changes.join('；') : '文本调整'
}

/** 打开新建弹窗：每次清空上次的报错，表单内容由关闭回调重置。 */
function openCreateDialog() {
  createError.value = ''
  createOpen.value = true
}

/** 关闭后重置表单与校验状态，避免下次打开看到上一次的输入或红框。 */
function resetCreateForm() {
  createFormRef.value?.resetFields()
  createForm.title = ''
  createForm.company = ''
  createForm.jd_text = ''
  createError.value = ''
}

/**
 * 创建岗位：POST 只带标题/公司/JD 文字，图片在创建后的编辑区补充（契约 §2.1）。
 * 成功：关闭弹窗、把服务端返回的岗位插到列表最前并选中它的第一版；失败：留在弹窗里就地提示。
 */
async function submitCreateJob() {
  if (!createFormRef.value || creating.value) return
  const valid = await createFormRef.value.validate().catch(() => false)
  if (!valid) return
  creating.value = true
  createError.value = ''
  try {
    const response = await fetch('/api/jobs', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ title: createForm.title.trim(), company: createForm.company.trim(), jd_text: createForm.jd_text }),
    })
    if (!response.ok) throw new Error(await messageFrom(response, '创建岗位失败'))
    const created: Job = await response.json()
    // 服务端列表顺序不确定，本地插到最前才能同时满足“回到第 1 页”和“选中新岗位”。
    jobs.value = [created, ...jobs.value.filter((job) => job.id !== created.id)]
    state.value = 'success'
    createOpen.value = false
    pageIndex.value = 1
    if (created.versions?.[0]) selectJob(created.versions[0])
  } catch (cause) {
    createError.value = cause instanceof Error ? cause.message : '创建岗位失败'
  } finally {
    creating.value = false
  }
}

/** 选图：先校验类型/体积，再交给 canvas 压缩，失败只提示不落库（压缩依赖浏览器，见 jobsPage.ts）。 */
async function onPickJdImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  // 清空 value：同一张图重选也要触发 change。
  input.value = ''
  if (!file || !canEdit.value) return
  const invalid = validateJdImageFile(file)
  if (invalid) {
    imageError.value = invalid
    return
  }
  imageError.value = ''
  imageBusy.value = true
  try {
    jdImage.value = await compressJdImageFile(file)
  } catch (cause) {
    imageError.value = cause instanceof Error ? cause.message : '图片处理失败，请换一张截图'
  } finally {
    imageBusy.value = false
  }
}

/** 移除图片只清本地状态；点「确认岗位」提交空串后服务端才会清空。 */
function removeJdImage() {
  jdImage.value = ''
  imageError.value = ''
  jdMode.value = 'text'
}

/** 打开岗位内容弹窗：先选中该岗位第一版，编辑态在弹窗里完成。
 * 如果点击的就是当前已选岗位，不重复 selectJob——否则会把右侧匹配报告清空。 */
function openEditor(job: Job) {
  if (!job.versions.length) return
  if (!job.versions.some((version) => version.id === selectedJobVersionId.value)) {
    selectJob(job.versions[0])
  }
  editorOpen.value = true
}

/** 取消 = 不改内容直接关闭；关闭后由 @closed 用服务端值回填，丢弃未保存修改。 */
function cancelEditor() {
  editorOpen.value = false
}

/** 「确认岗位」一次性完成保存 + 确认：弹窗里不再有单独的保存草稿入口。 */
async function confirmFromEditor() {
  const version = selectedJobVersion.value
  if (!version || !requirements.value.length || !canEdit.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    // 公司名与 JD 图片始终提交当前值：None 语义由后端处理，这里传空串表示用户清空。
    const versionResponse = await fetch(`/api/job-versions/${version.id}`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ title: title.value, jd_text: jdText.value, company: company.value.trim(), jd_image: jdImage.value }),
    })
    if (!versionResponse.ok) throw new Error(await messageFrom(versionResponse, '岗位保存失败'))
    const requirementsResponse = await fetch(`/api/job-versions/${version.id}/requirements`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ requirements: requirements.value.map((item, index) => ({ category: item.category, text: item.text, weight: item.weight, required: item.required, source_quote: item.source_quote, source: item.source || 'user', position: index })) }),
    })
    if (!requirementsResponse.ok) throw new Error(await messageFrom(requirementsResponse, '要求保存失败'))
    const confirmResponse = await fetch(`/api/job-versions/${version.id}/confirm`, { method: 'POST' })
    if (!confirmResponse.ok) throw new Error(await messageFrom(confirmResponse, '岗位确认失败'))
    // 确认成功后刷新并关闭弹窗；失败保留弹窗内容，方便就地修正。
    await load(version.id)
    editorOpen.value = false
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '确认失败'
  } finally {
    saving.value = false
  }
}

/**
 * 删除当前岗位（软删除进回收站）。
 * 成功后重新拉取列表，避免页面停在一个已经不存在的岗位上继续编辑。
 */
async function deleteJob(job: Job | undefined = selectedJob.value) {
  if (!job || saving.value) return
  try {
    await ElMessageBox.confirm(`删除「${job.title || '未命名岗位'}」后将进入回收站，可在回收站恢复。`, '删除岗位', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  saving.value = true
  error.value = ''
  try {
    const response = await fetch(`/api/jobs/${job.id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error(await messageFrom(response, '删除岗位失败'))
    ElMessage.success('岗位已删除，可在回收站恢复')
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除岗位失败'
  } finally {
    saving.value = false
  }
}

function addRequirement() {
  requirements.value.push({ category: 'skill', text: '', weight: 1, required: false, position: requirements.value.length })
}

function removeRequirement(index: number) {
  requirements.value.splice(index, 1)
}

/** WF-02：只把 AI 候选追加到草稿供人工审核，不自动保存/确认。 */
async function extractRequirements() {
  if (!selectedJobVersion.value || !canEdit.value || extracting.value) return
  // 图片 JD 服务端没有可抽取的文本，明确拦住并给两条出路，不发请求。
  if (jdMode.value === 'image') {
    error.value = '图片 JD 暂不支持自动提取要求，请切到文字模式或手工添加要求'
    return
  }
  // 服务端抽取出自已保存的 JD；本地有未保存修改时先要求确认岗位（确认时会一并保存）。
  if (jdText.value !== selectedJobVersion.value.jd_text) {
    error.value = 'JD 有未保存修改，请先点“确认岗位”（确认时会保存）再 AI 提取'
    return
  }
  extracting.value = true
  error.value = ''
  aiNotice.value = ''
  try {
    const response = await fetch(`/api/job-versions/${selectedJobVersion.value.id}/extract-requirements`, { method: 'POST' })
    if (!response.ok) throw new Error(await messageFrom(response, 'AI 提取失败'))
    const data = await response.json()
    const existing = new Set(requirements.value.map((item) => item.text.trim()))
    let added = 0
    for (const candidate of data.requirements) {
      if (existing.has(candidate.text.trim())) continue
      requirements.value.push({ ...candidate, source: 'ai', position: requirements.value.length })
      existing.add(candidate.text.trim())
      added += 1
    }
    const extras = [...(data.warnings || []), ...(data.ambiguities || [])]
    aiNotice.value = `AI 提取 ${data.requirements.length} 条，新增 ${added} 条；请逐条审核/编辑后点「确认岗位」保存并确认。${extras.length ? ` ${extras.join('；')}` : ''}`
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'AI 提取失败'
  } finally {
    extracting.value = false
  }
}

async function runMatch() {
  if (!canMatch.value || !selectedResumeVersion.value || !selectedJobVersion.value) return
  running.value = true
  error.value = ''
  report.value = null
  try {
    const response = await fetch('/api/matches', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ resume_version_id: selectedResumeVersion.value.id, job_version_id: selectedJobVersion.value.id }) })
    if (!response.ok) throw new Error(await messageFrom(response, '匹配失败'))
    report.value = await response.json()
    await loadHistory()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '匹配失败'
  } finally {
    running.value = false
  }
}

async function loadHistory() {
  const query = selectedJobVersionId.value ? `?job_version_id=${selectedJobVersionId.value}` : ''
  const response = await fetch(`/api/matches${query}`)
  if (response.ok) history.value = await response.json()
}

function percent(value: number | null) {
  return value === null ? '未知' : `${Math.round(value * 100)}%`
}

function locateEvidence(itemId: string, versionId: string) {
  const resume = resumes.value.find((candidate) => candidate.versions.some((version) => version.id === versionId))
  if (!resume) return
  void router.push({ path: `/resumes/${resume.id}`, query: { version_id: versionId, item_id: itemId }, hash: `#item-${itemId}` })
}

onMounted(load)
</script>

<template>
  <section class="jobs">
    <header class="page-head">
      <div>
        <h1>岗位与匹配</h1>
        <p class="lede">先把岗位要求确认成可核对的条目，再生成确定性匹配报告。分数、覆盖率与证据只来自后端结果。</p>
      </div>
      <div class="actions">
        <button class="btn primary" @click="openCreateDialog">新建岗位</button>
      </div>
    </header>

    <p v-if="state === 'loading'" class="notice" role="status">正在加载岗位与简历…</p>
    <div v-else-if="state === 'error'" class="notice error" role="alert">
      {{ error }}
      <button class="link" @click="load()">重新加载</button>
    </div>
    <div v-else-if="state === 'empty'" class="empty panel">
      <h2>还没有岗位</h2>
      <p>先建立一条岗位 JD，再添加至少一条要求，确认后即可生成匹配报告。</p>
      <button class="btn primary" @click="openCreateDialog">创建第一条岗位</button>
    </div>

    <div v-else class="job-layout">
      <aside class="job-list panel" aria-label="岗位列表">
        <div class="job-search">
          <label class="field">
            <span class="field-label">搜索岗位</span>
            <input v-model="jobQuery" type="search" placeholder="按岗位名称或公司筛选" />
          </label>
        </div>
        <div class="list-heading">
          <span>岗位</span>
          <span class="num">{{ visibleJobs.length }} / {{ jobs.length }}</span>
        </div>
        <div class="job-items">
          <div
            v-for="job in pageJobs"
            :key="job.id"
            class="jobitem"
            role="button"
            tabindex="0"
            :class="{ selected: job.versions.some((version) => version.id === selectedJobVersionId) }"
            @click="selectJob(job.versions[0])"
            @keydown.enter.prevent="selectJob(job.versions[0])"
            @keydown.space.prevent="selectJob(job.versions[0])"
          >
            <strong>{{ job.title || '未命名岗位' }}</strong>
            <small v-if="job.company" class="jobitem-company">{{ job.company }}</small>
            <small>V{{ job.versions[0]?.number }} · {{ statusText(job.versions[0]?.status) }} · {{ job.versions[0]?.requirements.length ?? 0 }} 条要求</small>
            <span class="jobitem-actions">
              <button type="button" class="link" @click.stop="openEditor(job)">查看</button>
              <button type="button" class="link danger" :disabled="saving" @click.stop="deleteJob(job)">删除</button>
            </span>
          </div>
          <p v-if="!visibleJobs.length" class="job-empty muted">没有匹配的岗位。</p>
        </div>
        <!-- 客户端分页：每页 8 条，列表不再长列滚动；搜索回第 1 页，选中项自动跳页。 -->
        <div v-if="visibleJobs.length" class="job-pager" role="group" aria-label="岗位列表分页">
          <button class="link" :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
          <span class="muted num">第 {{ page }}/{{ totalPages }} 页</span>
          <span class="muted num">共 {{ visibleJobs.length }} 个</span>
          <button class="link" :disabled="page >= totalPages" @click="goPage(page + 1)">下一页</button>
        </div>
      </aside>

      <div class="job-main">
        <div v-if="error" class="notice error" role="alert">{{ error }}</div>

        <!-- 岗位内容与版本改为弹窗：点左栏「查看」打开；页面主体只保留匹配报告与历史。 -->
        <el-dialog
          v-model="editorOpen"
          title="岗位内容与版本"
          width="min(980px, 94vw)"
          top="4vh"
          class="jobs-editor"
          @closed="resetEditorState"
        >
          <section v-if="selectedJobVersion" class="tool-block">
            <div class="panelhead">
              <div>
                <h3>V{{ selectedJobVersion.number }} · {{ canEdit ? '编辑岗位要求' : '已确认岗位' }}</h3>
                <p>确认后版本不可变；修改请基于当前版本新建草稿。</p>
              </div>
            </div>

            <div class="editor">
              <label class="field">
                <span class="field-label">岗位名称</span>
                <input v-model="title" maxlength="200" :disabled="!canEdit" />
              </label>
              <!-- 公司名挂在岗位级：草稿可改，已确认只读展示；空值不显示占位公司。 -->
              <div class="field">
                <span class="field-label">公司名称</span>
                <input v-if="canEdit" v-model="company" maxlength="200" placeholder="选填，例如：示例科技" />
                <p v-else class="readonly">{{ jobCompany || '未填写公司名称' }}</p>
              </div>
              <div class="field">
                <div class="jd-head">
                  <span class="field-label">JD 原文</span>
                  <!-- 模式切换只换编辑视图，文字与图片两份内容都保留。 -->
                  <div class="mode-switch" role="group" aria-label="JD 原文输入方式">
                    <button type="button" class="mode" :class="{ active: jdMode === 'text' }" :aria-pressed="jdMode === 'text'" @click="jdMode = 'text'">文字</button>
                    <button type="button" class="mode" :class="{ active: jdMode === 'image' }" :aria-pressed="jdMode === 'image'" @click="jdMode = 'image'">图片</button>
                  </div>
                </div>
                <template v-if="jdMode === 'text'">
                  <textarea v-model="jdText" rows="5" :disabled="!canEdit" placeholder="把 JD 原文整段粘贴进来；也可以切到图片模式上传截图。" />
                </template>
                <template v-else>
                  <div v-if="jdImage" class="jd-image">
                    <img :src="jdImage" alt="JD 截图预览" class="jd-preview" />
                    <div v-if="canEdit" class="row jd-image-actions">
                      <label class="btn small file-btn">
                        {{ imageBusy ? '正在压缩…' : '更换图片' }}
                        <input type="file" accept="image/jpeg,image/png,image/webp" :disabled="imageBusy" @change="onPickJdImage" />
                      </label>
                      <button class="link danger" :disabled="imageBusy" @click="removeJdImage">移除图片</button>
                    </div>
                  </div>
                  <div v-else-if="canEdit" class="jd-drop">
                    <span>{{ imageBusy ? '正在压缩图片…' : '选择 JPG / PNG / WebP 截图' }}</span>
                    <small class="muted">最长边压到 1600 像素、JPEG 质量 0.85，最终不超过 800KB；图片只用于人工对照，不参与匹配计算。</small>
                    <input type="file" accept="image/jpeg,image/png,image/webp" :disabled="imageBusy" @change="onPickJdImage" />
                  </div>
                  <p v-else class="readonly">未上传 JD 截图。</p>
                  <p v-if="imageError" class="notice error" role="alert">{{ imageError }}</p>
                  <p class="muted small">图片 JD 暂不支持自动提取要求，请切到文字模式或手工添加要求。</p>
                </template>
              </div>
            </div>

            <div class="req-heading">
              <h3>结构化要求</h3>
              <div class="row">
                <button
                  class="btn small"
                  :disabled="!canEdit || extracting || !jdText.trim() || jdMode === 'image'"
                  :title="jdMode === 'image' ? '图片 JD 暂不支持自动提取要求，请切到文字模式' : !jdText.trim() ? '先填写 JD 文字后才能提取' : '从已保存的 JD 文字里提取要求'"
                  @click="extractRequirements"
                >
                  {{ extracting ? '提取中…' : 'AI 提取要求' }}
                </button>
                <button class="btn small" :disabled="!canEdit" @click="addRequirement">添加要求</button>
              </div>
            </div>

            <!-- 说明卡只讲怎么写，不自动造数据；空态也指向这里，避免用户只看到一片空白。 -->
            <section class="guide" aria-label="怎样写一条要求">
              <h3>一条要求 = 一行能核对的话</h3>
              <p class="muted">把 JD 拆成可以逐条判断“有证据 / 信息不足”的句子，一行一条，不要写成整段。</p>
              <ul class="guide-examples">
                <li><span class="guide-cat">技能</span>熟练使用 Python 与 SQL 做数据处理</li>
                <li><span class="guide-cat">经验</span>5 年以上后端开发经验</li>
                <li><span class="guide-cat">学历</span>本科及以上，计算机相关专业</li>
                <li><span class="guide-cat">证书</span>持有 CET-6 或同等英语证书</li>
                <li><span class="guide-cat">其他</span>可接受每周到岗 4 天</li>
              </ul>
              <p class="muted">权重 1–3：3 最重要。「必选」是硬性要求，缺证据会直接写进硬性结论。至少 1 条要求才能确认岗位；匹配报告按这些条目逐条给证据。</p>
            </section>

            <p v-if="aiNotice" class="notice info" role="status">{{ aiNotice }}</p>
            <p v-if="!requirements.length" class="muted">还没有要求，点「添加要求」按上面的例子逐条写。</p>

            <div v-else class="req-table">
              <div class="req-row req-cols" aria-hidden="true">
                <span>要求文本</span><span>分类</span><span>权重</span><span>必选</span><span>操作</span>
              </div>
              <div v-for="(requirement, index) in requirements" :key="requirement.id || index" class="req-row">
                <input v-model="requirement.text" class="req-text" :disabled="!canEdit" aria-label="要求文本" :placeholder="requirementPlaceholder(requirement.category)" />
                <select v-model="requirement.category" class="req-cat" :disabled="!canEdit" aria-label="要求分类">
                  <option v-for="option in categoryOptions(requirement.category)" :key="option.value" :value="option.value">{{ option.label }}</option>
                </select>
                <input v-model.number="requirement.weight" class="req-weight" type="number" min="1" max="3" step="1" :disabled="!canEdit" aria-label="要求权重 1 到 3" />
                <label class="check req-flag" title="必选 = 硬性要求，缺证据会直接影响硬性结论"><input v-model="requirement.required" type="checkbox" :disabled="!canEdit" />必选</label>
                <button class="link danger req-del" :disabled="!canEdit" aria-label="删除要求" @click="removeRequirement(index)">删除</button>
                <span v-if="requirement.needs_review" class="pill warn req-review">该条需人工复核</span>
              </div>
            </div>
            <p v-if="requirements.some((item) => item.source_quote)" class="muted note-inline">每条要求保留 JD 原文引用，便于回看来源。</p>
            <p v-if="!requirements.length" class="muted note-inline">至少一条要求才能确认岗位（按钮暂不可用）。</p>
          </section>

          <section class="tool-block">
            <div class="panelhead">
              <div>
                <h3>版本历史</h3>
                <p>当前 V{{ selectedJobVersion?.number }} · {{ statusText(selectedJobVersion?.status) }}</p>
              </div>
              <div class="row">
                <button class="btn small" :disabled="versionBusy || !selectedJobVersion" @click="createNewVersion">
                  {{ versionBusy ? '处理中…' : '基于当前版本新建草稿' }}
                </button>
                <button
                  class="btn small"
                  :disabled="!previousVersion || diffState === 'loading' || versionBusy"
                  :title="!previousVersion ? '当前版本之前没有其他版本，无可对比内容' : `与 V${previousVersion.number} 对比`"
                  @click="toggleDiff"
                >
                  {{ diffOpen ? '收起对比' : '与上一版对比' }}
                </button>
              </div>
            </div>
            <p v-if="versionError" class="notice error" role="alert">{{ versionError }}</p>
            <p v-if="hasDraft" class="muted">当前岗位已有草稿；新建会被后端拒绝，请先编辑或确认该草稿。</p>
            <p v-if="versionsState === 'error'" class="notice error" role="alert">
              版本历史加载失败：{{ versionsError }}
              <button class="link" @click="loadVersions">重试</button>
            </p>
            <p v-if="!versionRows.length" class="muted">还没有版本记录。</p>
            <div v-else class="version-list">
              <button
                v-for="version in versionRows"
                :key="version.id"
                class="version-row"
                :class="{ current: version.id === selectedJobVersionId }"
                @click="selectVersion(version)"
              >
                <span class="version-number">V{{ version.number }}</span>
                <span class="pill" :class="version.status === 'confirmed' ? 'ok' : 'warn'">{{ statusText(version.status) }}</span>
                <span class="muted">{{ requirementCount(version) }} 条要求</span>
                <span class="muted">{{ version.created_at ? `创建 ${formatDate(version.created_at)}` : '创建时间未知' }}</span>
                <span class="muted">{{ version.confirmed_at ? `确认 ${formatDate(version.confirmed_at)}` : version.status === 'confirmed' ? '已确认（时间未知）' : '未确认' }}</span>
              </button>
            </div>
            <p v-if="!previousVersion" class="muted">这是当前岗位的第一版，没有可对比的上一版。</p>

            <div v-if="diffOpen" class="version-diff" aria-live="polite">
              <p v-if="diffState === 'loading'" class="muted">正在对比…</p>
              <p v-else-if="diffState === 'error'" class="notice error" role="alert">
                对比失败：{{ diffError }}
                <button class="link" @click="loadDiff">重试</button>
              </p>
              <template v-else-if="versionDiff">
                <div class="diff-block">
                  <h4>标题</h4>
                  <p class="diff-line"><span>{{ diffText(versionDiff.title?.before) }}</span><span aria-hidden="true">→</span><span>{{ diffText(versionDiff.title?.after) }}</span></p>
                </div>
                <div class="diff-block">
                  <h4>JD 原文</h4>
                  <div class="diff-columns">
                    <pre>{{ diffText(versionDiff.jd_text?.before) }}</pre>
                    <pre>{{ diffText(versionDiff.jd_text?.after) }}</pre>
                  </div>
                </div>
                <div class="diff-block">
                  <h4>要求变化</h4>
                  <div class="diff-requirements">
                    <div>
                      <h5>新增 <span class="num">{{ diffAdded.length }}</span></h5>
                      <ul v-if="diffAdded.length"><li v-for="(item, index) in diffAdded" :key="`added-${index}`">{{ item.text || '（空）' }}<small>{{ requirementMeta(item) }}</small></li></ul>
                      <p v-else class="muted">无</p>
                    </div>
                    <div>
                      <h5>删除 <span class="num">{{ diffRemoved.length }}</span></h5>
                      <ul v-if="diffRemoved.length"><li v-for="(item, index) in diffRemoved" :key="`removed-${index}`">{{ item.text || '（空）' }}<small>{{ requirementMeta(item) }}</small></li></ul>
                      <p v-else class="muted">无</p>
                    </div>
                    <div>
                      <h5>修改 <span class="num">{{ diffChanged.length }}</span></h5>
                      <ul v-if="diffChanged.length"><li v-for="(item, index) in diffChanged" :key="`changed-${index}`"><span>{{ item.before?.text || '（空）' }} → {{ item.after?.text || '（空）' }}</span><small>{{ changeMeta(item.before, item.after) }}</small></li></ul>
                      <p v-else class="muted">无</p>
                    </div>
                  </div>
                </div>
                <p v-if="!diffAdded.length && !diffRemoved.length && !diffChanged.length && diffText(versionDiff.title?.before) === diffText(versionDiff.title?.after) && diffText(versionDiff.jd_text?.before) === diffText(versionDiff.jd_text?.after)" class="muted">两版内容一致。</p>
              </template>
            </div>
          </section>

          <!-- 弹窗只留「确认岗位 / 取消」：取消不改内容直接关闭，确认会先保存再确认。 -->
          <template #footer>
            <div class="editor-footer">
              <p v-if="!canEdit" class="muted">已确认版本只读；需要修改请先在版本历史里新建草稿。</p>
              <p v-else-if="!requirements.length" class="muted">至少一条要求才能确认岗位。</p>
              <span class="editor-footer-spacer" aria-hidden="true"></span>
              <el-button :disabled="saving" @click="cancelEditor">取消</el-button>
              <el-button
                type="primary"
                :disabled="!canEdit || saving || !requirements.length"
                :loading="saving"
                :title="!canEdit ? '已确认版本只读' : !requirements.length ? '至少一条要求才能确认岗位' : undefined"
                @click="confirmFromEditor"
              >
                确认岗位
              </el-button>
            </div>
          </template>
        </el-dialog>

        <section class="panel matchbar">
          <label class="field matchbar-field">
            <span class="field-label">对照的已确认简历</span>
            <select v-model="selectedResumeVersionId">
              <option value="" disabled>请选择版本</option>
              <option v-for="resume in confirmedResumeVersions" :key="resume.id" :value="resume.id">{{ resume.resumeTitle }} · V{{ resume.number }}</option>
            </select>
            <span v-if="!confirmedResumeVersions.length" class="field-hint">暂无已确认简历，先到「我的简历」确认一个版本。</span>
            <span v-else-if="!canMatch && !running" class="field-hint">{{ selectedJobVersion?.status === 'confirmed' ? '选择一份已确认简历后才能生成。' : '当前岗位版本未确认，先确认岗位要求。' }}</span>
          </label>
          <div class="row matchbar-actions">
            <span v-if="running" class="pill info">计算中</span>
            <button class="btn primary" :disabled="!canMatch" @click="runMatch">{{ running ? '计算中…' : '生成匹配报告' }}</button>
          </div>
        </section>

        <section v-if="report" class="panel report" aria-live="polite">
          <header class="report-head">
            <div>
              <h2>{{ reportHeadline }}</h2>
              <p class="muted">{{ reportResumeLabel }}</p>
              <p class="muted small">{{ report.created_at ? `生成于 ${formatDate(report.created_at)}` : '生成时间未知' }} · 规则 {{ report.rule_version }}</p>
            </div>
            <span class="pill" :class="hardTone(report.hard_status)">硬性{{ hardText(report.hard_status) }}</span>
          </header>

          <div class="report-summary">
            <div>
              <span class="muted">匹配分数</span>
              <strong class="num">{{ reportScore }}<small v-if="report.overall_score !== null">/100</small></strong>
              <p class="muted">只计算可评估的要求；未知不计入分母</p>
            </div>
            <div>
              <span class="muted">要求覆盖率</span>
              <strong class="num">{{ percent(report.weighted_coverage) }}</strong>
              <p class="muted">已评估要求占全部要求的权重比</p>
            </div>
            <div>
              <span class="muted">待补充信息</span>
              <strong class="num">{{ report.summary.unknown_count }}<small> 条</small></strong>
              <p class="muted">信息不足，不代表不匹配</p>
            </div>
          </div>

          <ul class="report-meta">
            <li>证据覆盖 <span class="num">{{ percent(report.evidence_coverage) }}</span></li>
            <li>硬性要求覆盖 <span class="num">{{ percent(report.required_coverage) }}</span></li>
            <li>要求共 <span class="num">{{ report.summary.requirement_count }}</span> 条</li>
          </ul>

          <div class="evidence-list">
            <article v-for="item in report.items" :key="item.requirement_id" class="evidence-row">
              <div class="evidence-head">
                <h3>{{ item.requirement_text }}</h3>
                <span class="pill" :class="matchStatusTone(item.status)">{{ matchStatusText(item.status) }}</span>
              </div>
              <blockquote v-if="requirementQuote(item.requirement_id)" class="quote">{{ requirementQuote(item.requirement_id) }}</blockquote>
              <p class="muted small">来源：{{ requirementOrigin(item.requirement_id) }} · {{ categoryText(item.category) }} · {{ item.required ? '硬性要求' : '非硬性要求' }}</p>
              <p class="reason">{{ item.reason }}</p>
              <details v-if="item.evidence.length">
                <summary>查看经历（{{ item.evidence.length }}）</summary>
                <ul class="evidence-items">
                  <li v-for="evidence in item.evidence" :key="evidence.item_id">
                    <span class="muted">{{ evidence.field }}</span>
                    <span class="snippet">{{ evidence.snippet }}</span>
                    <button class="link" @click="locateEvidence(evidence.item_id, report!.resume_version_id)">定位到简历条目</button>
                  </li>
                </ul>
              </details>
              <p v-else class="muted small">这条没有引用到简历条目；补上真实经历后重新生成报告即可。</p>
            </article>
          </div>
        </section>

        <section class="panel history">
          <div class="panelhead">
            <div>
              <h2>匹配历史</h2>
              <p>追加保存，不覆盖旧报告</p>
            </div>
          </div>
          <p v-if="!history.length" class="muted">还没有报告。</p>
          <button v-for="item in history" :key="item.id" class="history-row" @click="report = item">
            <span class="num">{{ item.overall_score === null ? '未知' : `${Math.round(item.overall_score * 100)} 分` }}</span>
            <span class="muted">{{ item.created_at ? formatDate(item.created_at) : '时间未知' }}</span>
            <span class="muted">{{ item.rule_version }}</span>
          </button>
        </section>
      </div>
    </div>

    <!-- 新建岗位弹窗：只收标题/公司/JD 文字；图片与结构化要求创建后在编辑区补。 -->
    <el-dialog
      v-model="createOpen"
      title="新建岗位"
      width="min(520px, 92vw)"
      :close-on-click-modal="!creating"
      @closed="resetCreateForm"
    >
      <el-form ref="createFormRef" :model="createForm" :rules="createRules" label-position="top" @submit.prevent="submitCreateJob">
        <el-form-item label="岗位名称" prop="title">
          <el-input v-model="createForm.title" maxlength="200" placeholder="例如：后端开发工程师" @keyup.enter="submitCreateJob" />
        </el-form-item>
        <el-form-item label="公司名称">
          <el-input v-model="createForm.company" maxlength="200" placeholder="选填，例如：示例科技" />
        </el-form-item>
        <el-form-item label="JD 原文">
          <el-input
            v-model="createForm.jd_text"
            type="textarea"
            :rows="6"
            placeholder="选填，直接粘贴 JD 文字；图片可以创建后在「岗位内容与版本」里补充。"
          />
        </el-form-item>
      </el-form>
      <p v-if="createError" class="notice error" role="alert">{{ createError }}</p>
      <template #footer>
        <el-button :disabled="creating" @click="createOpen = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreateJob">{{ creating ? '创建中…' : '创建岗位' }}</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
/* 双栏：左侧 290px 岗位列表固定观感，右侧报告占满剩余宽度（规范 §5.3、§7）。 */
.job-layout { display: grid; grid-template-columns: 290px minmax(0, 1fr); gap: 20px; align-items: start; }

/* ===== 左栏岗位列表 ===== */
.job-list { padding: 16px 0 8px; }
.job-search { padding: 0 16px 14px; border-bottom: 1px solid var(--line); }
.job-search input,
.editor input,
.editor textarea,
.editor select,
.matchbar select {
  width: 100%;
  min-height: 36px;
  padding: 7px 10px;
  border: 1px solid var(--control-line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
}
.editor textarea { min-height: 96px; resize: vertical; }
.job-search input:disabled,
.editor input:disabled,
.editor textarea:disabled,
.editor select:disabled { background: var(--soft); color: var(--muted); }
.list-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px 8px; color: var(--muted); font-size: 12px; }
.job-items { display: grid; }
.jobitem {
  display: grid; gap: 4px; width: 100%; padding: 13px 16px;
  border: 0; border-left: 2px solid transparent; background: transparent;
  text-align: left; color: var(--ink); cursor: pointer;
  border-bottom: 1px solid var(--row-line);
  transition: background .16s ease;
}
.jobitem:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.jobitem:hover { background: var(--soft); }
.jobitem.selected { background: var(--soft); border-left-color: var(--ink); font-weight: 600; }
.jobitem strong { font-weight: inherit; overflow-wrap: anywhere; }
.jobitem small { color: var(--muted); font-size: 12px; font-weight: 400; }
/* 列表项操作：查看打开岗位内容弹窗，删除仍保留确认；点击按钮不触发整项选中。 */
.jobitem-actions { display: flex; gap: 12px; margin-top: 2px; font-weight: 400; font-size: 12px; }
.jobitem-actions .link { font-size: 12px; }
.job-empty { padding: 16px; }
/* 分页条：每页 8 条后由它承接翻页，列表本身不再长列滚动。 */
.job-pager {
  display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
  gap: 8px; padding: 12px 16px; border-top: 1px solid var(--line); font-size: 12px;
}
.job-main { display: grid; gap: 20px; min-width: 0; }

/* ===== 岗位内容弹窗（原内嵌折叠区改到这里） ===== */
.jobs-editor :deep(.el-dialog__body) { max-height: 74vh; overflow: auto; padding-top: 4px; }
.editor-footer { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.editor-footer p { margin-right: auto; font-size: 12px; }
.editor-footer-spacer { flex: 1 1 auto; }

/* ===== 折叠区：岗位内容与版本 ===== */
.tools-summary {
  display: flex; align-items: center; gap: 12px;
  padding: 16px 24px; cursor: pointer; list-style: none;
}
.tools-summary::-webkit-details-marker { display: none; }
.tools-summary h2 { white-space: nowrap; }
.tools-note { font-size: 13px; }
.tools-summary .pill { margin-left: auto; }
/* 折叠提示：summary 的默认三角已移除，用文字说明当前可展开/收起。 */
.chevron { color: var(--muted); font-size: 12px; white-space: nowrap; }
.chevron::before { content: "展开"; }
.tools[open] .chevron::before { content: "收起"; }
.link:disabled { color: var(--muted); cursor: not-allowed; text-decoration: none; }
.tools[open] .tools-summary { border-bottom: 1px solid var(--line); }
.tool-block { padding: 24px; }
.tool-block + .tool-block { border-top: 1px solid var(--line); }
.editor { display: grid; gap: 16px; }
/* 已确认版本的只读展示：与输入框同高，视觉上不跳动。 */
.readonly { margin: 0; padding: 7px 10px; border-radius: var(--radius-sm); background: var(--soft); color: var(--muted); font-size: 13px; }
/* JD 文字/图片切换：只换编辑视图，两份内容都保留。 */
.jd-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
.mode-switch { display: inline-flex; overflow: hidden; border: 1px solid var(--control-line); border-radius: var(--radius-sm); }
.mode { border: 0; padding: 4px 12px; background: var(--surface); font-size: 13px; color: var(--ink); }
.mode + .mode { border-left: 1px solid var(--control-line); }
.mode.active { background: var(--ink); color: #fff; }
.jd-image { display: grid; gap: 10px; }
.jd-preview {
  display: block; max-width: 100%; max-height: 360px;
  border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--soft);
}
.jd-image-actions { flex-wrap: wrap; }
/* 文件选择：按钮/投放区自己画外观，原生 input 透明盖在上面，键盘仍可聚焦。 */
.file-btn, .jd-drop { position: relative; }
.file-btn input[type="file"],
.jd-drop input[type="file"] {
  position: absolute; inset: 0; width: 100%; height: 100%; margin: 0;
  opacity: 0; cursor: pointer;
}
.file-btn:focus-within, .jd-drop:focus-within { outline: 2px solid var(--accent); outline-offset: 3px; }
.jd-drop {
  display: grid; gap: 4px; padding: 18px 16px; text-align: center;
  border: 1px dashed var(--control-line); border-radius: var(--radius-sm); background: var(--surface);
}
.jd-drop small { font-size: 12px; line-height: 1.5; }
/* 要求引导卡：讲清“写什么、怎么算分”，不自动生成数据。 */
.guide { display: grid; gap: 8px; margin: 4px 0 14px; padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--ground); }
.guide h3 { font-size: 13px; }
.guide p { font-size: 13px; line-height: 1.6; }
.guide-examples { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; font-size: 13px; }
.guide-examples li { display: flex; align-items: baseline; gap: 8px; overflow-wrap: anywhere; }
.guide-cat { flex: 0 0 auto; min-width: 32px; color: var(--muted); font-size: 12px; }
.req-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 20px 0 10px; }
.req-row { display: grid; grid-template-columns: minmax(0, 1fr) 110px 76px 72px 56px; align-items: center; gap: 8px; padding: 6px 0; }
/* 面板头可能带按钮组：窄屏允许换行，否则“版本历史”会被挤成两行。 */
.tool-block .panelhead { flex-wrap: wrap; }
.tool-block .panelhead .row { flex-wrap: wrap; }
.req-cols { color: var(--muted); font-size: 12px; padding: 0 0 6px; }
.check { display: flex; align-items: center; gap: 6px; }
.check input { width: auto; min-height: 0; }
.req-review { grid-column: 1 / -1; justify-self: start; }
.tools-actions { margin-top: 18px; flex-wrap: wrap; }
.danger { color: #8e302d; }
.note-inline { margin-top: 10px; font-size: 12px; }
.version-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 8px; margin-top: 12px; }
.version-row {
  display: grid; gap: 3px; padding: 12px; text-align: left;
  border: 1px solid var(--line); border-radius: var(--radius-sm);
  background: var(--surface); color: var(--ink); font-size: 12px;
}
.version-row:hover { background: var(--soft); }
.version-row.current { border-color: var(--ink); box-shadow: inset 2px 0 0 var(--ink); }
.version-number { font-size: 14px; font-weight: 600; }
.version-row .pill { justify-self: start; }
.version-diff { margin-top: 18px; padding-top: 18px; border-top: 1px solid var(--line); }
.diff-block { margin-top: 14px; }
.diff-block h4 { margin-bottom: 6px; color: var(--muted); font-size: 12px; font-weight: 400; }
.diff-block h5 { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; font-size: 12px; }
.diff-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; color: var(--muted); font-size: 13px; }
.diff-columns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.diff-columns pre,
.diff-requirements { font-size: 12px; }
.diff-columns pre {
  margin: 0; padding: 10px; max-height: 200px; overflow: auto;
  border-radius: var(--radius-sm); background: var(--soft);
  white-space: pre-wrap; overflow-wrap: anywhere;
}
.diff-requirements { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.diff-requirements > div { padding: 10px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.diff-requirements ul { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
.diff-requirements li { overflow-wrap: anywhere; }
.diff-requirements li small { display: block; color: var(--muted); }

/* ===== 生成匹配条 ===== */
.matchbar { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; padding: 20px 24px; flex-wrap: wrap; }
.matchbar-field { flex: 1 1 320px; }
.matchbar-actions { padding-bottom: 2px; }

/* ===== 报告 ===== */
.report-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; padding: 24px; border-bottom: 1px solid var(--line); }
.report-head h2 { font-size: 20px; }
.report-head p { margin-top: 4px; font-size: 13px; }
.report-summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 20px; padding: 22px 24px; border-bottom: 1px solid var(--line); }
.report-summary > div { display: grid; gap: 2px; align-content: start; }
.report-summary span { font-size: 12px; }
.report-summary strong { font-size: 28px; font-weight: 400; line-height: 1.2; }
.report-summary strong small { font-size: 14px; color: var(--muted); }
.report-summary p { font-size: 12px; line-height: 1.5; }
.report-meta { display: flex; flex-wrap: wrap; gap: 4px 20px; margin: 0; padding: 12px 24px; border-bottom: 1px solid var(--line); font-size: 12px; color: var(--muted); list-style: none; }
.evidence-row { padding: 20px 24px; border-bottom: 1px solid var(--line); }
.evidence-row:last-child { border-bottom: 0; }
.evidence-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.evidence-head h3 { font-size: 14px; overflow-wrap: anywhere; }
.reason { margin-top: 8px; font-size: 13px; }
.quote { margin: 10px 0 0; padding: 12px 15px; border-left: 2px solid var(--line); border-radius: var(--radius-sm); background: var(--ground); font-size: 13px; }
.evidence-row details { margin-top: 10px; }
.evidence-row summary { cursor: pointer; color: var(--accent); font-size: 13px; }
.evidence-items { display: grid; gap: 8px; margin: 10px 0 0; padding: 0; list-style: none; }
.evidence-items li { display: grid; gap: 4px; padding: 10px 12px; border-radius: var(--radius-sm); background: var(--soft); font-size: 13px; }
.snippet { overflow-wrap: anywhere; }
.history-row {
  display: grid; grid-template-columns: 90px 130px minmax(0, 1fr); gap: 12px;
  width: 100%; padding: 11px 24px; border: 0; border-top: 1px solid var(--row-line);
  background: transparent; text-align: left; font-size: 13px; color: var(--ink);
}
.history-row:hover { background: var(--soft); }
.history-row .num { font-weight: 600; }
.history .panelhead { margin-bottom: 0; }

/* ===== 页面内提示（保留 .notice 类名，全站统一语义） ===== */
.notice { padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); font-size: 13px; }
.notice.error { border-color: #e8c9c5; background: #fdf1f0; color: #8e302d; }
.notice.info { background: var(--state-info-bg); border-color: transparent; color: var(--accent); }
.notice .link { margin-left: 8px; color: inherit; text-decoration: underline; text-underline-offset: 3px; }

@media (max-width: 1150px) {
  .job-layout { grid-template-columns: 240px minmax(0, 1fr); }
  /* 收窄后摘要行放不下说明文字，先隐藏说明，只保留标题/状态/展开提示。 */
  .tools-note { display: none; }
}

/* ≤900px：单栏上下排布，岗位列表改成两列网格：分页后最多 8 条，
   横向滚动的长条会裁切标题，也让下方分页条难被发现。 */
@media (max-width: 900px) {
  .job-layout { grid-template-columns: minmax(0, 1fr); }
  .job-items { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .jobitem { min-width: 0; border-bottom: 1px solid var(--row-line); border-right: 1px solid var(--row-line); }
  .jobitem:nth-child(2n) { border-right: 0; }
  .job-search { border-bottom: 1px solid var(--line); }
  .report-summary { gap: 14px; padding: 18px 20px; }
  .report-summary strong { font-size: 24px; }
  .diff-requirements { grid-template-columns: minmax(0, 1fr); }
  .req-row { grid-template-columns: minmax(0, 1fr) 96px 68px 64px 48px; font-size: 13px; }
}

@media (max-width: 680px) {
  .report-head, .evidence-row, .tool-block { padding: 20px 16px; }
  .report-summary { grid-template-columns: minmax(0, 1fr); }
  .report-meta { padding: 12px 16px; }
  .tools-summary { padding: 14px 16px; flex-wrap: wrap; }
  .matchbar { padding: 16px; }
  .diff-columns { grid-template-columns: minmax(0, 1fr); }
  .history-row { grid-template-columns: 80px minmax(0, 1fr); padding: 11px 16px; }
  .history-row > :last-child { display: none; }
  .job-items { grid-template-columns: minmax(0, 1fr); }
  .jobitem { border-right: 0; }
  .req-cols { display: none; }
  /* 窄屏要求行：文本独占一行，分类/权重/必选/删除 四个控件排成一行。 */
  .req-row { grid-template-columns: minmax(0, 1fr) 74px 58px 44px; gap: 6px; }
  .req-text { grid-column: 1 / -1; }
  .req-weight { padding: 7px 6px; }
  .req-flag { white-space: nowrap; }
  .req-del { justify-self: end; }
}
</style>
