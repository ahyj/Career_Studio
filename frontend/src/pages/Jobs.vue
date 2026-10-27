<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

/**
 * 岗位与匹配页负责 Step 3 的人工确认流程。
 * 服务器保存版本与报告；页面只保存当前选择和交互状态。
 */
type State = 'loading' | 'empty' | 'error' | 'success'
type Requirement = { id?: string; category: string; text: string; weight: number; required: boolean; source_quote?: string | null; source?: string; position: number; confidence?: string; needs_review?: boolean }
type JobVersion = { id: string; number: number; status: string; title: string; jd_text: string; requirements: Requirement[] }
type Job = { id: string; title: string; versions: JobVersion[] }
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type SelectableResumeVersion = ResumeVersion & { resumeTitle: string }
type Evidence = { item_id: string; field: string; snippet: string; strength: string }
type MatchItem = { requirement_id: string; requirement_text: string; category: string; required: boolean; status: string; score: number | null; reason: string; evidence: Evidence[] }
type MatchReport = { id: string; created_at: string | null; resume_version_id: string; job_version_id: string; rule_version: string; overall_score: number | null; weighted_coverage: number; evidence_coverage: number; required_coverage: number; hard_status: string; confidence: number; summary: { unknown_count: number; requirement_count: number }; items: MatchItem[] }
// 版本历史来自 GET /jobs/{id}/versions；字段按可选处理，缺日期/计数时显示“未知”，不整块报错。
type VersionSummary = { id: string; number: number; status: string; title: string; jd_text?: string; requirements_count?: number; created_at?: string | null; confirmed_at?: string | null }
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
const jdText = ref('')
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

const selectedJobVersion = computed(() => jobs.value.flatMap((job) => job.versions).find((version) => version.id === selectedJobVersionId.value))
const selectedJob = computed(() => jobs.value.find((job) => job.versions.some((version) => version.id === selectedJobVersionId.value)))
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

function selectJob(version: JobVersion) {
  selectedJobVersionId.value = version.id
  title.value = version.title
  jdText.value = version.jd_text
  requirements.value = version.requirements.map((item, index) => ({ ...item, position: index }))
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

const CATEGORY_TEXT: Record<string, string> = { skill: '技能', experience: '经验', education: '学历', language: '语言', other: '其他' }
function categoryText(category?: string) {
  return category ? CATEGORY_TEXT[category] || category : '未分类'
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
  return `${categoryText(item.category)} · 权重 ${item.weight ?? '—'}${item.required ? ' · 硬性' : ''}`
}

/** 只列出真正变化的字段，避免把“修改”写成一大段前后全文。 */
function changeMeta(before?: RequirementDiff, after?: RequirementDiff) {
  const from = before ?? {}
  const to = after ?? {}
  const changes: string[] = []
  if (from.category !== to.category) changes.push(`分类 ${categoryText(from.category)} → ${categoryText(to.category)}`)
  if (from.weight !== to.weight) changes.push(`权重 ${from.weight ?? '—'} → ${to.weight ?? '—'}`)
  if (Boolean(from.required) !== Boolean(to.required)) changes.push(`硬性 ${from.required ? '是' : '否'} → ${to.required ? '是' : '否'}`)
  return changes.length ? changes.join('；') : '文本调整'
}

async function createJob() {
  saving.value = true
  error.value = ''
  try {
    const response = await fetch('/api/jobs', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ title: '新岗位', jd_text: '' }) })
    if (!response.ok) throw new Error(await messageFrom(response, '创建岗位失败'))
    const job: Job = await response.json()
    jobs.value.unshift(job)
    state.value = 'success'
    selectJob(job.versions[0])
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '创建岗位失败'
  } finally {
    saving.value = false
  }
}

async function saveJob() {
  if (!selectedJobVersion.value || !canEdit.value) return
  saving.value = true
  error.value = ''
  try {
    const versionResponse = await fetch(`/api/job-versions/${selectedJobVersion.value.id}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ title: title.value, jd_text: jdText.value }) })
    if (!versionResponse.ok) throw new Error(await messageFrom(versionResponse, '岗位保存失败'))
    const requirementsResponse = await fetch(`/api/job-versions/${selectedJobVersion.value.id}/requirements`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ requirements: requirements.value.map((item, index) => ({ category: item.category, text: item.text, weight: item.weight, required: item.required, source_quote: item.source_quote, source: item.source || 'user', position: index })) }) })
    if (!requirementsResponse.ok) throw new Error(await messageFrom(requirementsResponse, '要求保存失败'))
    // 保存后仍停留在当前版本，避免多岗位时被重置回第一个岗位。
    await load(selectedJobVersionId.value)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function confirmJob() {
  if (!selectedJobVersion.value || !requirements.value.length || !canEdit.value) return
  saving.value = true
  error.value = ''
  try {
    const response = await fetch(`/api/job-versions/${selectedJobVersion.value.id}/confirm`, { method: 'POST' })
    if (!response.ok) throw new Error(await messageFrom(response, '岗位确认失败'))
    // 确认后保持当前版本，方便直接看只读状态。
    await load(selectedJobVersionId.value)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '岗位确认失败'
  } finally {
    saving.value = false
  }
}

/**
 * 删除当前岗位（软删除进回收站）。
 * 成功后重新拉取列表，避免页面停在一个已经不存在的岗位上继续编辑。
 */
async function deleteJob() {
  const job = selectedJob.value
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
  // 服务端抽取出自已保存的 JD；本地有未保存修改时先要求保存，避免抽到旧文本。
  if (jdText.value !== selectedJobVersion.value.jd_text) {
    error.value = 'JD 有未保存修改，请先点“保存草稿”再 AI 提取'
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
    aiNotice.value = `AI 提取 ${data.requirements.length} 条，新增 ${added} 条；请逐条审核/编辑后保存草稿。${extras.length ? ` ${extras.join('；')}` : ''}`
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
  void router.push({ path: '/resumes', query: { resume_id: resume.id, version_id: versionId, item_id: itemId }, hash: `#item-${itemId}` })
}

onMounted(load)
</script>

<template>
  <section class="page">
    <header class="page-header">
      <div><p class="eyebrow">STEP 3 · MATCHING</p><h2>岗位与匹配</h2><p class="intro">把岗位要求确认成可解释的规则报告。</p></div>
      <button class="primary" :disabled="saving" @click="createJob">新建岗位</button>
    </header>

    <div v-if="state === 'loading'" class="notice">加载岗位与简历...</div>
    <div v-else-if="state === 'error'" class="notice error" role="alert">{{ error }} <button @click="load">重试</button></div>
    <div v-else-if="state === 'empty'" class="empty"><h3>还没有岗位</h3><p>先建立一条岗位 JD，再添加至少一条要求。</p><button class="primary" @click="createJob">创建第一条岗位</button></div>
    <div v-else class="workspace">
      <aside class="jobs-list" aria-label="岗位版本列表">
        <div class="list-heading"><span>岗位</span><span>{{ jobs.length }}</span></div>
        <button v-for="job in jobs" :key="job.id" class="job-entry" :class="{ active: job.versions[0]?.id === selectedJobVersionId }" @click="selectJob(job.versions[0])">
          <strong>{{ job.title }}</strong><small>V{{ job.versions[0]?.number }} · {{ job.versions[0]?.status === 'confirmed' ? '已确认' : '草稿' }}</small>
        </button>
      </aside>

      <div class="content">
        <div v-if="error" class="notice error" role="alert">{{ error }}</div>
        <section v-if="selectedJobVersion" class="panel editor">
          <div class="section-heading"><div><p class="eyebrow">岗位版本 V{{ selectedJobVersion.number }}</p><h3>{{ selectedJobVersion.status === 'confirmed' ? '已确认岗位' : '编辑岗位要求' }}</h3></div><span class="status" :class="selectedJobVersion.status">{{ selectedJobVersion.status === 'confirmed' ? '已确认' : '草稿' }}</span></div>
          <label>岗位名称<input v-model="title" :disabled="!canEdit" /></label>
          <label>JD 原文<textarea v-model="jdText" rows="4" :disabled="!canEdit" /></label>
          <div class="requirements-heading"><h4>结构化要求</h4><div class="requirement-actions"><button class="text-button" :disabled="!canEdit || extracting || !jdText.trim()" @click="extractRequirements">{{ extracting ? '提取中…' : 'AI 提取要求' }}</button><button class="text-button" :disabled="!canEdit" @click="addRequirement">添加要求</button></div></div>
          <p v-if="aiNotice" class="ai-notice" role="status">{{ aiNotice }}</p>
          <div v-if="!requirements.length" class="subtle">暂无要求。至少添加一条后才能确认岗位。</div>
          <div v-for="(requirement, index) in requirements" :key="requirement.id || index" class="requirement-row">
            <input v-model="requirement.text" :disabled="!canEdit" aria-label="要求文本" placeholder="例如：熟悉 Python" />
            <select v-model="requirement.category" :disabled="!canEdit" aria-label="要求分类"><option value="skill">技能</option><option value="experience">经验</option><option value="education">学历</option><option value="language">语言</option><option value="other">其他</option></select>
            <input v-model.number="requirement.weight" type="number" min="1" max="5" :disabled="!canEdit" aria-label="要求权重" />
            <label class="required"><input v-model="requirement.required" type="checkbox" :disabled="!canEdit" />硬性</label>
            <span v-if="requirement.needs_review" class="review-flag" title="AI 认为该条需要人工确认">需复核</span>
            <button class="icon-button" :disabled="!canEdit" aria-label="删除要求" @click="removeRequirement(index)">删除</button>
          </div>
          <p v-if="requirements.some((item) => item.source_quote)" class="subtle">每条要求保留 JD 原文引用，便于回看来源。</p>
          <div class="actions"><button class="danger" :disabled="saving" @click="deleteJob">删除岗位</button><button :disabled="!canEdit || saving" @click="saveJob">保存草稿</button><button class="primary" :disabled="!canEdit || saving || !requirements.length" @click="confirmJob">确认岗位</button></div>
        </section>

        <section class="panel versions">
          <div class="section-heading">
            <div><p class="eyebrow">版本历史</p><h3>V{{ selectedJobVersion?.number }} · {{ statusText(selectedJobVersion?.status) }}</h3></div>
            <div class="version-actions">
              <button class="text-button" :disabled="versionBusy || !selectedJobVersion" @click="createNewVersion">{{ versionBusy ? '处理中…' : '基于当前版本新建草稿' }}</button>
              <button class="text-button" :disabled="!previousVersion || diffState === 'loading' || versionBusy" :title="!previousVersion ? '当前版本之前没有其他版本' : `与 V${previousVersion.number} 对比`" @click="toggleDiff">{{ diffOpen ? '收起对比' : '与上一版对比' }}</button>
            </div>
          </div>
          <p v-if="versionError" class="notice error inline" role="alert">{{ versionError }}</p>
          <p v-if="hasDraft" class="subtle">当前岗位已有草稿；新建会被后端拒绝，请先编辑或确认该草稿。</p>
          <p v-if="versionsState === 'error'" class="notice error inline" role="alert">版本历史加载失败：{{ versionsError }} <button @click="loadVersions">重试</button></p>
          <p v-if="!versionRows.length" class="subtle">还没有版本记录。</p>
          <div v-else class="version-list">
            <button v-for="version in versionRows" :key="version.id" class="version-row" :class="{ current: version.id === selectedJobVersionId }" @click="selectVersion(version)">
              <span class="version-number">V{{ version.number }}</span>
              <span class="version-status" :class="version.status">{{ statusText(version.status) }}</span>
              <span class="version-meta">{{ requirementCount(version) }} 条要求</span>
              <span class="version-meta">{{ version.created_at ? `创建 ${formatDate(version.created_at)}` : '创建时间未知' }}</span>
              <span class="version-meta">{{ version.confirmed_at ? `确认 ${formatDate(version.confirmed_at)}` : version.status === 'confirmed' ? '已确认（时间未知）' : '未确认' }}</span>
            </button>
          </div>
          <p v-if="!previousVersion" class="subtle">这是当前岗位的第一版，没有可对比的上一版。</p>
          <div v-if="diffOpen" class="version-diff" aria-live="polite">
            <div v-if="diffState === 'loading'" class="subtle">正在对比…</div>
            <div v-else-if="diffState === 'error'" class="notice error inline" role="alert">对比失败：{{ diffError }} <button @click="loadDiff">重试</button></div>
            <template v-else-if="versionDiff">
              <div class="diff-block">
                <h4>标题</h4>
                <p class="diff-line"><span>{{ diffText(versionDiff.title?.before) }}</span><b>→</b><span>{{ diffText(versionDiff.title?.after) }}</span></p>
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
                    <h5>新增 <span>{{ diffAdded.length }}</span></h5>
                    <ul v-if="diffAdded.length"><li v-for="(item, index) in diffAdded" :key="`added-${index}`">{{ item.text || '（空）' }}<small>{{ requirementMeta(item) }}</small></li></ul>
                    <p v-else class="subtle">无</p>
                  </div>
                  <div>
                    <h5>删除 <span>{{ diffRemoved.length }}</span></h5>
                    <ul v-if="diffRemoved.length"><li v-for="(item, index) in diffRemoved" :key="`removed-${index}`">{{ item.text || '（空）' }}<small>{{ requirementMeta(item) }}</small></li></ul>
                    <p v-else class="subtle">无</p>
                  </div>
                  <div>
                    <h5>修改 <span>{{ diffChanged.length }}</span></h5>
                    <ul v-if="diffChanged.length"><li v-for="(item, index) in diffChanged" :key="`changed-${index}`"><span>{{ item.before?.text || '（空）' }} → {{ item.after?.text || '（空）' }}</span><small>{{ changeMeta(item.before, item.after) }}</small></li></ul>
                    <p v-else class="subtle">无</p>
                  </div>
                </div>
              </div>
              <p v-if="!diffAdded.length && !diffRemoved.length && !diffChanged.length && diffText(versionDiff.title?.before) === diffText(versionDiff.title?.after) && diffText(versionDiff.jd_text?.before) === diffText(versionDiff.jd_text?.after)" class="subtle">两版内容一致。</p>
            </template>
          </div>
        </section>

        <section class="panel match-panel">
          <div class="section-heading"><div><p class="eyebrow">DETERMINISTIC REPORT</p><h3>生成匹配报告</h3></div><span v-if="running" class="status running">计算中</span></div>
          <label>选择已确认简历<select v-model="selectedResumeVersionId"><option value="" disabled>请选择版本</option><option v-for="resume in confirmedResumeVersions" :key="resume.id" :value="resume.id">{{ resume.resumeTitle }} · V{{ resume.number }}</option></select></label>
          <p v-if="!selectedResumeVersion" class="subtle">暂无已确认简历，先在简历页确认一个版本。</p>
          <button class="primary" :disabled="!canMatch" @click="runMatch">{{ running ? '计算中...' : '生成匹配报告' }}</button>
        </section>

        <section v-if="report" class="panel report" aria-live="polite">
          <div class="section-heading"><div><p class="eyebrow">{{ report.rule_version }}</p><h3>匹配报告</h3></div><strong class="score">{{ report.overall_score === null ? '未知' : Math.round(report.overall_score * 100) }}<small>/100</small></strong></div>
          <div class="metrics"><span>已评估 {{ percent(report.weighted_coverage) }}</span><span>证据覆盖 {{ percent(report.evidence_coverage) }}</span><span>硬性 {{ percent(report.required_coverage) }}</span><span>未知 {{ report.summary.unknown_count }} 条</span></div>
          <article v-for="item in report.items" :key="item.requirement_id" class="match-item" :class="item.status">
            <div class="item-heading"><strong>{{ item.requirement_text }}</strong><span>{{ item.status === 'matched' ? '已匹配' : item.status === 'partial' ? '部分匹配' : item.status === 'unknown' ? '未知' : '缺少证据' }}</span></div>
            <p>{{ item.reason }}</p>
            <details v-if="item.evidence.length"><summary>查看证据（{{ item.evidence.length }}）</summary><button v-for="evidence in item.evidence" :key="evidence.item_id" class="evidence" @click="locateEvidence(evidence.item_id, report!.resume_version_id)">定位到简历条目 · {{ evidence.field }}<span>{{ evidence.snippet }}</span></button></details>
          </article>
        </section>

        <section class="panel history"><div class="section-heading"><h3>匹配历史</h3><span class="subtle">追加保存，不覆盖旧报告</span></div><p v-if="!history.length" class="subtle">还没有报告。</p><button v-for="item in history" :key="item.id" class="history-row" @click="report = item"><span>{{ item.overall_score === null ? '未知' : `${Math.round(item.overall_score * 100)} 分` }}</span><span>{{ item.created_at ? new Date(item.created_at).toLocaleDateString() : '时间未知' }}</span><span>{{ item.rule_version }}</span></button></section>
      </div>
    </div>
  </section>
</template>

<style scoped>
.page{max-width:1240px;margin:0 auto}.page-header,.section-heading,.requirements-heading,.actions,.list-heading,.item-heading,.metrics{display:flex;align-items:center;justify-content:space-between;gap:16px}.page-header{margin-bottom:28px}.eyebrow{margin:0 0 6px;color:#28664f;font-size:11px;letter-spacing:.12em}.page h2{margin:0;font-size:30px}.intro{margin:8px 0 0;color:#6b7c71}.workspace{display:grid;grid-template-columns:220px minmax(0,1fr);gap:20px;align-items:start}.jobs-list,.panel,.empty{background:#fff;border:1px solid #d8e0da;border-radius:8px}.jobs-list{padding:12px}.list-heading{padding:8px 10px;color:#607168;font-size:12px}.job-entry{display:grid;gap:4px;width:100%;padding:12px 10px;text-align:left;background:transparent;border:0;border-left:3px solid transparent;color:#26332d;cursor:pointer}.job-entry.active{border-left-color:#28664f;background:#eef6f0}.job-entry small{color:#75847b}.content{display:grid;gap:16px;min-width:0}.panel{padding:24px}.editor label,.match-panel label{display:grid;gap:7px;margin-top:16px;color:#52645a;font-size:13px}.editor input,.editor textarea,.editor select,.match-panel select{width:100%;padding:10px;border:1px solid #bdc9c0;border-radius:4px;background:#fff;color:#26332d;font:inherit}.editor input:disabled,.editor textarea:disabled,.editor select:disabled{background:#f2f5f2;color:#87958c}.editor h3,.match-panel h3,.report h3,.history h3{margin:0}.requirements-heading{margin-top:24px}.requirements-heading h4{margin:0}.text-button{border:0;background:transparent;color:#28664f;cursor:pointer}.requirement-row{display:grid;grid-template-columns:minmax(0,1fr) 120px 72px 64px 44px;align-items:center;gap:8px;margin-top:8px}.required{display:flex!important;align-items:center;gap:4px!important;margin:0!important;white-space:nowrap}.required input{width:auto}.icon-button{padding:8px 4px;border:0;background:transparent;color:#b6433f;cursor:pointer}.actions{justify-content:flex-end;margin-top:20px}button{padding:9px 14px;border:1px solid #bdc9c0;border-radius:4px;background:#fff;color:#26332d;cursor:pointer;font:inherit}button:disabled{cursor:not-allowed;opacity:.48}.primary{border-color:#28664f;background:#28664f;color:#fff}.actions .danger{border-color:#e3b8b4;color:#8e302d}.notice,.empty{padding:24px}.notice{background:#fff;border:1px solid #d8e0da;border-radius:8px}.notice.error{border-color:#e3b8b4;color:#8e302d}.notice button{margin-left:8px}.empty{text-align:center}.empty h3{margin-top:0}.status{padding:4px 8px;border-radius:4px;background:#edf1ee;color:#52645a;font-size:12px}.status.confirmed{background:#e4f2e8;color:#28664f}.status.draft{background:#fff5d9;color:#7d5c00}.status.running{background:#e8effa;color:#315e9a}.subtle{color:#75847b;font-size:13px}.score{color:#28664f;font-size:32px}.score small{font-size:14px;color:#75847b}.metrics{justify-content:flex-start;flex-wrap:wrap;margin:18px 0;padding:12px;background:#f4f7f3;color:#52645a;font-size:13px}.match-item{margin-top:10px;padding:14px;border-left:4px solid #bdc9c0;background:#f8faf8}.match-item.matched{border-left-color:#28664f}.match-item.partial{border-left-color:#d2a72c}.match-item.unknown{border-left-color:#82928a}.match-item.missing_evidence{border-left-color:#b6433f}.item-heading span{font-size:12px;color:#607168}.match-item p{margin:8px 0;color:#52645a}.match-item summary{color:#28664f;cursor:pointer}.evidence{display:grid;width:100%;margin-top:8px;text-align:left;background:#fff}.evidence span{color:#75847b;font-size:12px;white-space:normal}.history-row{display:grid;grid-template-columns:90px 1fr 100px;width:100%;margin-top:8px;text-align:left;background:#f8faf8}.history-row span:nth-child(1){color:#28664f;font-weight:600}@media(max-width:900px){.workspace{grid-template-columns:1fr}.jobs-list{display:flex;gap:4px;overflow:auto}.list-heading{display:none}.job-entry{min-width:160px}.requirement-row{grid-template-columns:1fr 100px 60px 60px 44px}}@media(max-width:560px){.page h2{font-size:25px}.page-header{align-items:flex-start}.panel{padding:16px}.requirement-row{grid-template-columns:1fr 1fr}.requirement-row input:first-child{grid-column:1/-1}.required{justify-content:flex-start}.actions{flex-wrap:wrap}.history-row{grid-template-columns:1fr 1fr}.history-row span:last-child{grid-column:1/-1}}
.requirement-actions{display:flex;align-items:center;gap:12px}.ai-notice{margin:8px 0 0;padding:8px 10px;border-radius:6px;background:#eef6f0;color:#1f5a42;font-size:12.5px;line-height:1.5}.review-flag{padding:2px 6px;border-radius:999px;background:#fff4d6;color:#7d5c00;font-size:11px;white-space:nowrap}
.version-actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.version-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;margin-top:12px}.version-row{display:grid;gap:2px;padding:10px;text-align:left;background:#f8faf8}.version-row.current{border-color:#28664f;background:#eef6f0;box-shadow:inset 3px 0 0 #28664f}.version-number{font-weight:600;color:#22302a}.version-status{font-size:12px;color:#607168}.version-status.confirmed{color:#28664f}.version-status.draft{color:#7d5c00}.version-meta{font-size:11.5px;color:#75847b;line-height:1.4}.version-diff{margin-top:16px;padding-top:16px;border-top:1px dashed #d8e0da;color:#40564a;font-size:13px;line-height:1.7}.notice.inline{margin:12px 0 0;padding:12px 14px}.diff-block{margin-top:12px}.diff-block h4{margin:0 0 6px;font-size:13px;color:#3f5147}.diff-block h5{display:flex;justify-content:space-between;gap:8px;margin:0 0 6px;font-size:12.5px;color:#3f5147}.diff-line{display:flex;flex-wrap:wrap;gap:8px;margin:0;color:#52645a;font-size:13px}.diff-line b{color:#28664f}.diff-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.diff-columns pre{margin:0;padding:10px;border-radius:4px;background:#f4f7f3;color:#3f5147;font-size:12px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere;max-height:200px;overflow:auto}.diff-requirements{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.diff-requirements>div{padding:10px;border:1px solid #e1e8e2;border-radius:6px;background:#fff}.diff-requirements ul{display:grid;gap:6px;margin:0;padding:0;list-style:none}.diff-requirements li{color:#3f5147;font-size:12.5px;line-height:1.5;overflow-wrap:anywhere}.diff-requirements li small{display:block;color:#7a8a80;font-size:11.5px}@media(max-width:760px){.diff-columns,.diff-requirements{grid-template-columns:1fr}}
</style>
