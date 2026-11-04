<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ElAlert,
  ElButton,
  ElCheckbox,
  ElCheckboxGroup,
  ElDialog,
  ElEmpty,
  ElInput,
  ElMessage,
  ElOption,
  ElSelect,
  ElSkeleton,
  ElTag,
} from 'element-plus'
import { alignMatchItems, summarizeData, summarizeDiffSide } from './compare'
import { buildProfileAnswers, normalizeProfileQuestions, type ProfileQuestion } from './profileQuestions'

/**
 * 对比页（V1.1 · FUT-04）：只读地把 2–3 份匹配报告放在一起看，
 * 并顺带提供简历版本条目 diff 与匹配报告 Markdown/PDF 导出。
 * 不重算分数、不写回任何报告；所有数字直接来自后端历史报告。
 */
type MatchItem = {
  requirement_id?: string
  requirement_text: string
  category?: string
  required?: boolean
  status: string
  score?: number | null
  reason?: string
}
type MatchReport = {
  id: string
  created_at?: string | null
  resume_version_id: string
  job_version_id: string
  rule_version?: string
  overall_score?: number | null
  weighted_coverage?: number | null
  evidence_coverage?: number | null
  required_coverage?: number | null
  hard_status?: string | null
  confidence?: number | null
  summary?: { unknown_count?: number; requirement_count?: number } | null
  items?: MatchItem[] | null
}
type CompareResponse = { matches?: MatchReport[]; metrics?: unknown; note?: string | null }
type JobVersion = { id: string; number: number; status: string; title: string }
type Job = { id: string; title: string; versions: JobVersion[] }
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type ResumeVersionOption = ResumeVersion & { resumeTitle: string }
type ResumeDiffItem = { id: string; item_type: string; data?: unknown }
type ResumeDiffChange = { id: string; item_type: string; before?: unknown; after?: unknown }
type ResumeDiff = {
  added?: ResumeDiffItem[]
  removed?: ResumeDiffItem[]
  changed?: ResumeDiffChange[]
}

const HARD_LABELS: Record<string, string> = { passed: '通过', failed: '不通过', unknown: '未知' }
const STATUS_LABELS: Record<string, string> = {
  matched: '有证据',
  partial: '部分证据',
  unknown: '信息不足',
  missing_evidence: '缺少证据',
}
const CATEGORY_LABELS: Record<string, string> = {
  skill: '技能',
  experience: '经验',
  education: '学历',
  language: '语言',
  other: '其他',
}

const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const matches = ref<MatchReport[]>([])
const jobs = ref<Job[]>([])
const resumes = ref<Resume[]>([])

const selectedIds = ref<string[]>([])
const comparing = ref(false)
const compareState = ref<'idle' | 'loading' | 'error' | 'success'>('idle')
const compareError = ref('')
const compareNote = ref('')
const compared = ref<MatchReport[]>([])
const aiSummary = ref<{ summary: string; priorities?: Array<{ match_id: string; reason: string }>; caveats?: string[] } | null>(null)
const aiLoading = ref(false)
const aiError = ref('')

const resumeLeftId = ref('')
const resumeRightId = ref('')
const resumeDiffState = ref<'idle' | 'loading' | 'error' | 'success'>('idle')
const resumeDiffError = ref('')
const resumeDiff = ref<ResumeDiff | null>(null)

const router = useRouter()
// V1.5 FUT-13：补全资料弹窗。按报告懒加载问题，提交只生成简历草稿，不自动确认。
const profileVisible = ref(false)
const profileMatch = ref<MatchReport | null>(null)
const profileState = ref<'idle' | 'loading' | 'error' | 'empty' | 'ready'>('idle')
const profileError = ref('')
const profileQuestions = ref<ProfileQuestion[]>([])
const profileTexts = ref<Record<string, string>>({})
const profileSubmitting = ref(false)
const profileSubmitError = ref('')
// 至少一条非空答案才允许提交；按钮禁用与提交守卫共用这一份计算结果。
const profileAnswers = computed(() => buildProfileAnswers(profileQuestions.value, profileTexts.value))
const profileCanSubmit = computed(() => !profileSubmitting.value && profileAnswers.value.length > 0)

const jobVersionMap = computed(() => {
  const map = new Map<string, { jobTitle: string; number: number }>()
  for (const job of jobs.value) {
    for (const version of job.versions) map.set(version.id, { jobTitle: job.title, number: version.number })
  }
  return map
})

const resumeVersionMap = computed(() => {
  const map = new Map<string, { resumeTitle: string; number: number }>()
  for (const resume of resumes.value) {
    for (const version of resume.versions) map.set(version.id, { resumeTitle: resume.title, number: version.number })
  }
  return map
})

const allResumeVersions = computed<ResumeVersionOption[]>(() =>
  resumes.value.flatMap((resume) => resume.versions.map((version) => ({ ...version, resumeTitle: resume.title }))),
)

/** 报告列表只依赖 matches；岗位/简历标题取不到时退回短 id，不让页面报错。 */
function jobVersionShort(report: MatchReport) {
  const info = jobVersionMap.value.get(report.job_version_id)
  return info ? `${info.jobTitle} · V${info.number}` : `岗位 ${report.job_version_id.slice(0, 8)}`
}

function resumeVersionShort(report: MatchReport) {
  const info = resumeVersionMap.value.get(report.resume_version_id)
  return info ? `${info.resumeTitle} · V${info.number}` : `简历 ${report.resume_version_id.slice(0, 8)}`
}

function matchLabel(report: MatchReport) {
  return `${jobVersionShort(report)} / ${resumeVersionShort(report)}`
}

/** 表头同时带岗位与简历版本：同一岗位可能有多份简历报告，只写岗位会重名。 */
function columnLabel(report: MatchReport) {
  return `${jobVersionShort(report)} · ${resumeVersionShort(report)}`
}

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function percent(value?: number | null) {
  return value === null || value === undefined ? '未知' : `${Math.round(value * 100)}%`
}

function scoreText(value?: number | null) {
  return value === null || value === undefined ? '未知' : String(Math.round(value * 100))
}

function hardLabel(value?: string | null) {
  return value ? HARD_LABELS[value] || value : '未知'
}

function statusLabel(value?: string) {
  return value ? STATUS_LABELS[value] || value : '—'
}

function statusType(value?: string): 'success' | 'warning' | 'info' | 'danger' {
  if (value === 'matched') return 'success'
  if (value === 'partial') return 'warning'
  if (value === 'missing_evidence') return 'danger'
  return 'info'
}

function categoryLabel(value?: string) {
  return value ? CATEGORY_LABELS[value] || value : '—'
}

/** 读取后端统一错误体的 detail.code/message；同时有两者时把 code 一并展示，方便排障。 */
async function apiError(response: Response, fallback: string) {
  try {
    const body = await response.json()
    const code = typeof body?.detail?.code === 'string' ? body.detail.code : ''
    const message = typeof body?.detail?.message === 'string' ? body.detail.message : ''
    if (code && message && message !== code) return `${message}（${code}）`
    return code || message || fallback
  } catch {
    return fallback
  }
}

function time(value?: string | null) {
  return value ? Date.parse(value) || 0 : 0
}

async function load() {
  state.value = 'loading'
  error.value = ''
  selectedIds.value = []
  resetCompare()
  try {
    const [matchResponse, jobResponse, resumeResponse] = await Promise.all([
      fetch('/api/matches'),
      fetch('/api/jobs'),
      fetch('/api/resumes'),
    ])
    if (!matchResponse.ok) throw new Error(await apiError(matchResponse, '匹配报告加载失败'))
    const rows: MatchReport[] = await matchResponse.json()
    matches.value = rows.sort((a, b) => time(b.created_at) - time(a.created_at))
    // 岗位/简历只用于把 id 翻成标题；取不到时列表仍可用，不阻断对比主流程。
    jobs.value = jobResponse.ok ? await jobResponse.json() : []
    resumes.value = resumeResponse.ok ? await resumeResponse.json() : []

    const versions = allResumeVersions.value
    if (versions.length >= 2) {
      resumeLeftId.value = versions[versions.length - 2].id
      resumeRightId.value = versions[versions.length - 1].id
    }
    state.value = matches.value.length || versions.length ? 'success' : 'empty'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '对比页加载失败'
  }
}

/** 选择变化后清掉上一次结果，避免把旧结果误读成新选择的对比。 */
function resetCompare() {
  compareState.value = 'idle'
  compareError.value = ''
  compareNote.value = ''
  compared.value = []
}

async function runCompare() {
  if (selectedIds.value.length < 2 || selectedIds.value.length > 3 || comparing.value) return
  comparing.value = true
  compareState.value = 'loading'
  compareError.value = ''
  compareNote.value = ''
  compared.value = []
  try {
    const response = await fetch(`/api/matches/compare?ids=${encodeURIComponent(selectedIds.value.join(','))}`)
    if (!response.ok) throw new Error(await apiError(response, '对比失败'))
    const body: CompareResponse = await response.json()
    const returned = Array.isArray(body.matches) ? body.matches : []
    // 后端可能不保证返回顺序，这里按勾选顺序重排，列头与选择顺序一致。
    compared.value = selectedIds.value
      .map((id) => returned.find((match) => match.id === id))
      .filter((match): match is MatchReport => Boolean(match))
    if (compared.value.length < 2) throw new Error('后端返回的可对比报告不足 2 份')
    compareNote.value = typeof body.note === 'string' ? body.note : ''
    compareState.value = 'success'
  } catch (cause) {
    compared.value = []
    compareState.value = 'error'
    compareError.value = cause instanceof Error ? cause.message : '对比失败'
  } finally {
    comparing.value = false
  }
}

/** 可选 A3：只读摘要；后端 ai_disabled 时显示“未配置”，不影响确定性对比。 */
async function runAiSummary() {
  if (selectedIds.value.length < 2 || selectedIds.value.length > 3 || aiLoading.value) return
  aiLoading.value = true
  aiError.value = ''
  aiSummary.value = null
  try {
    const response = await fetch('/api/matches/compare-summary', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ ids: selectedIds.value }),
    })
    if (!response.ok) throw new Error(await apiError(response, 'AI 摘要生成失败'))
    const body = await response.json()
    aiSummary.value = {
      summary: typeof body?.summary === 'string' ? body.summary : '',
      priorities: Array.isArray(body?.priorities) ? body.priorities : [],
      caveats: Array.isArray(body?.caveats) ? body.caveats : [],
    }
  } catch (cause) {
    aiError.value = cause instanceof Error ? cause.message : 'AI 摘要生成失败'
  } finally {
    aiLoading.value = false
  }
}

function resetResumeDiff() {
  resumeDiffState.value = 'idle'
  resumeDiffError.value = ''
  resumeDiff.value = null
}

async function runResumeDiff() {
  if (!resumeLeftId.value || !resumeRightId.value || resumeLeftId.value === resumeRightId.value) return
  resumeDiffState.value = 'loading'
  resumeDiffError.value = ''
  resumeDiff.value = null
  try {
    const response = await fetch(`/api/resume-versions/${resumeLeftId.value}/diff/${resumeRightId.value}`)
    if (!response.ok) throw new Error(await apiError(response, '简历版本对比失败'))
    resumeDiff.value = await response.json()
    resumeDiffState.value = 'success'
  } catch (cause) {
    resumeDiffState.value = 'error'
    resumeDiffError.value = cause instanceof Error ? cause.message : '简历版本对比失败'
  }
}

/**
 * 打开“补全资料”弹窗并加载该报告的待补全问题。
 * 每次打开都重新拉取，避免复用上一份报告的答案；加载失败可原地重试。
 */
async function openProfile(match: MatchReport) {
  profileMatch.value = match
  profileVisible.value = true
  profileState.value = 'loading'
  profileError.value = ''
  profileSubmitError.value = ''
  profileQuestions.value = []
  profileTexts.value = {}
  try {
    const response = await fetch(`/api/matches/${match.id}/profile-questions`)
    if (!response.ok) throw new Error(await apiError(response, '补全问题加载失败'))
    const body = await response.json()
    profileQuestions.value = normalizeProfileQuestions(body?.questions)
    profileState.value = profileQuestions.value.length ? 'ready' : 'empty'
  } catch (cause) {
    profileState.value = 'error'
    profileError.value = cause instanceof Error ? cause.message : '补全问题加载失败'
  }
}

/**
 * 提交非空答案生成简历草稿。
 * 只创建 draft：成功提示后跳简历页，确认动作仍由用户在那里手动完成；
 * 失败保留弹窗内容并内联报错，已填答案不丢失。
 */
async function submitProfile() {
  const match = profileMatch.value
  if (!match || !profileCanSubmit.value) return
  profileSubmitting.value = true
  profileSubmitError.value = ''
  try {
    const response = await fetch(`/api/matches/${match.id}/profile-draft`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ answers: profileAnswers.value }),
    })
    if (!response.ok) throw new Error(await apiError(response, '生成简历草稿失败'))
    const body = await response.json()
    // 契约承诺返回 resume_id/version_id；缺失时不跳转，避免落到空白简历页。
    if (typeof body?.resume_id !== 'string' || typeof body?.version_id !== 'string') throw new Error('后端未返回简历版本，请稍后重试')
    profileVisible.value = false
    ElMessage.success(`已生成简历草稿（${Number(body.item_count) || 0} 条条目），请在简历页核对后手动确认`)
    await router.push({ path: `/resumes/${body.resume_id}`, query: { version_id: body.version_id } })
  } catch (cause) {
    profileSubmitError.value = cause instanceof Error ? cause.message : '生成简历草稿失败'
  } finally {
    profileSubmitting.value = false
  }
}

/** 指标表按固定口径从报告本身计算；后端 metrics 结构未冻结，不依赖它渲染。 */
const metricRows = computed(() => {
  const list = compared.value
  return [
    { label: '匹配分数', values: list.map((match) => scoreText(match.overall_score)) },
    { label: '加权覆盖率', values: list.map((match) => percent(match.weighted_coverage)) },
    { label: '证据覆盖率', values: list.map((match) => percent(match.evidence_coverage)) },
    { label: '硬性要求覆盖', values: list.map((match) => percent(match.required_coverage)) },
    { label: '硬性结论', values: list.map((match) => hardLabel(match.hard_status)) },
    { label: '待补充事实（信息不足）', values: list.map((match) => (match.summary?.unknown_count === undefined ? '—' : `${match.summary.unknown_count} 条`)) },
    { label: '报告时间', values: list.map((match) => formatDate(match.created_at)) },
  ]
})

const alignedRows = computed(() => alignMatchItems(compared.value))
const hasItemDetail = computed(() => compared.value.some((match) => (match.items?.length ?? 0) > 0))
const resumeDiffTotal = computed(
  () =>
    (resumeDiff.value?.added?.length ?? 0) +
    (resumeDiff.value?.removed?.length ?? 0) +
    (resumeDiff.value?.changed?.length ?? 0),
)

onMounted(load)
</script>

<template>
  <section class="compare">
    <header class="page-head">
      <div>
        <h1>岗位对比</h1>
        <p class="lede">同一份简历面对不同岗位，差异在分数、覆盖率与逐条状态上。对比只读，不改原报告，也不推算录用概率。</p>
      </div>
      <el-tag v-if="matches.length" effect="plain" round>{{ matches.length }} 份报告</el-tag>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="6" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <el-empty v-else-if="state === 'empty'" description="还没有匹配报告；先在“岗位与匹配”生成一份。" />

    <template v-else>
      <section class="panel panel-pad">
        <div class="panelhead">
          <div>
            <h2>选择报告</h2>
            <p>勾选 2–3 份报告后生成对照表；已选 {{ selectedIds.length }} / 3。</p>
          </div>
        </div>

        <el-empty v-if="!matches.length" description="还没有匹配报告；先在“岗位与匹配”生成一份。" />
        <template v-else>
          <el-checkbox-group v-model="selectedIds" :max="3" class="report-list" aria-label="选择要对比的匹配报告" @change="resetCompare">
            <div v-for="report in matches" :key="report.id" class="report-card" :class="{ selected: selectedIds.includes(report.id) }">
              <el-checkbox :value="report.id" class="report-check">
                <span class="report-main">
                  <strong>{{ jobVersionShort(report) }}</strong>
                  <small>{{ resumeVersionShort(report) }} · {{ formatDate(report.created_at) }}</small>
                  <span class="report-metrics">
                    <span><b class="num">{{ scoreText(report.overall_score) }}</b> 分</span>
                    <span>加权覆盖 {{ percent(report.weighted_coverage) }}</span>
                    <span>硬性 {{ hardLabel(report.hard_status) }}</span>
                    <span>信息不足 {{ report.summary?.unknown_count ?? '—' }} 条</span>
                  </span>
                </span>
              </el-checkbox>
              <div class="export-links">
                <a class="link" :href="`/api/matches/${report.id}/export.md`">导出 Markdown</a>
                <!-- 服务端生成 PDF，不使用 window.print；后端未就绪时由接口返回错误，前端不重复兜底。 -->
                <a class="link" :href="`/api/matches/${report.id}/export.pdf`" download="match-report.pdf">导出匹配 PDF</a>
              </div>
            </div>
          </el-checkbox-group>

          <div class="compare-actions">
            <p class="note">勾选 2–3 份报告后生成对照；每份报告的“导出 Markdown”可单独下载。</p>
            <el-button type="primary" :loading="comparing" :disabled="selectedIds.length < 2 || selectedIds.length > 3" @click="runCompare">对比所选报告</el-button>
          </div>
        </template>
      </section>

      <el-alert v-if="compareState === 'error'" type="error" :closable="false" show-icon :title="compareError" class="result-error">
        <el-button text type="primary" @click="runCompare">重试对比</el-button>
      </el-alert>
      <el-skeleton v-else-if="compareState === 'loading'" :rows="4" animated />
      <template v-else-if="compareState === 'success' && compared.length">
        <section class="panel">
          <div class="panelhead panel-pad">
            <div>
              <h2>对照表</h2>
              <p>数值右对齐；表格只在自身容器内横向滚动。公司、工作地点、薪资未由匹配报告接口提供，本表不显示。</p>
            </div>
            <el-tag effect="plain" round>{{ compared.length }} 份</el-tag>
          </div>
          <p v-if="compareNote" class="note compare-note">{{ compareNote }}</p>

          <div class="tablewrap">
            <table class="metric-table">
              <thead>
                <tr>
                  <th scope="col">指标</th>
                  <th v-for="match in compared" :key="match.id" scope="col" class="num">{{ columnLabel(match) }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in metricRows" :key="row.label">
                  <th scope="row">{{ row.label }}</th>
                  <td v-for="(value, index) in row.values" :key="index" class="num">{{ value }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="panel">
          <div class="panelhead panel-pad">
            <div>
              <h2>依据总结</h2>
              <p>逐条按要求文本对齐；同一要求在不同报告里状态不同标“有变化”。</p>
            </div>
          </div>

          <p v-if="!hasItemDetail" class="note panel-pad">后端未返回逐条结果，只能看上方对照表。</p>
          <div v-else class="tablewrap">
            <table class="diff-table">
              <thead>
                <tr>
                  <th scope="col" class="col-req">要求</th>
                  <th scope="col" class="col-cat">分类</th>
                  <th scope="col" class="col-req-flag">硬性</th>
                  <th v-for="match in compared" :key="match.id" scope="col" class="num">{{ columnLabel(match) }}</th>
                  <th scope="col" class="col-changed">变化</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in alignedRows" :key="row.requirement_text">
                  <td class="col-req">{{ row.requirement_text }}</td>
                  <td class="col-cat muted">{{ categoryLabel(row.category) }}</td>
                  <td class="col-req-flag muted">{{ row.required ? '是' : '否' }}</td>
                  <td v-for="(status, index) in row.statuses" :key="index" class="num">
                    <el-tag v-if="status" :type="statusType(status)" size="small" effect="light">{{ statusLabel(status) }}</el-tag>
                    <span v-else class="muted">—</span>
                  </td>
                  <td class="col-changed">
                    <el-tag v-if="row.changed" type="warning" size="small" effect="light">有变化</el-tag>
                    <span v-else class="muted">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="profile-entry panel-pad">
            <h3>缺证据或信息不足的要求</h3>
            <p class="note">按报告补全真实经历，只生成新的简历草稿（不会自动确认）；补充后回到「岗位与匹配」重新生成报告。</p>
            <ul class="profile-reports" aria-label="按报告补全资料">
              <li v-for="match in compared" :key="match.id">
                <span class="profile-report-label">{{ columnLabel(match) }}</span>
                <el-button size="small" @click="openProfile(match)">补全资料</el-button>
              </li>
            </ul>
            <div class="ai-summary">
              <div class="ai-head">
                <div>
                  <h3>AI 对比摘要（可选）</h3>
                  <p class="note">AI 只写摘要，不改变上方任何分数与结论；后端未配置时不可用。</p>
                </div>
                <el-button size="small" :loading="aiLoading" :disabled="selectedIds.length < 2 || selectedIds.length > 3" @click="runAiSummary">生成 AI 对比摘要</el-button>
              </div>
              <p v-if="aiError" class="ai-error" role="alert">{{ aiError }}</p>
              <template v-if="aiSummary">
                <p>{{ aiSummary.summary }}</p>
                <ol v-if="aiSummary.priorities?.length"><li v-for="item in aiSummary.priorities" :key="item.match_id"><strong>{{ item.match_id }}</strong>：{{ item.reason }}</li></ol>
                <ul v-if="aiSummary.caveats?.length"><li v-for="item in aiSummary.caveats" :key="item">{{ item }}</li></ul>
              </template>
            </div>
            <p class="back-entry">
              <router-link class="link" to="/resumes">返回简历补充真实经历</router-link>
            </p>
          </div>
        </section>
      </template>

      <section class="panel panel-pad resume-diff">
        <div class="panelhead">
          <div>
            <h2>简历版本差异</h2>
            <p>只比较条目级新增、删除与修改，用来确认改稿到底改了什么。</p>
          </div>
        </div>

        <p v-if="!allResumeVersions.length" class="note">还没有简历版本，先在“我的简历”页创建。</p>
        <template v-else>
          <div class="diff-picker">
            <label class="field">
              <span class="field-label">旧版本</span>
              <el-select v-model="resumeLeftId" placeholder="选择旧版本" @change="resetResumeDiff">
                <el-option v-for="version in allResumeVersions" :key="version.id" :label="`${version.resumeTitle} · V${version.number} · ${version.status === 'confirmed' ? '已确认' : '草稿'}`" :value="version.id" />
              </el-select>
            </label>
            <label class="field">
              <span class="field-label">新版本</span>
              <el-select v-model="resumeRightId" placeholder="选择新版本" @change="resetResumeDiff">
                <el-option v-for="version in allResumeVersions" :key="version.id" :label="`${version.resumeTitle} · V${version.number} · ${version.status === 'confirmed' ? '已确认' : '草稿'}`" :value="version.id" />
              </el-select>
            </label>
            <el-button type="primary" :loading="resumeDiffState === 'loading'" :disabled="!resumeLeftId || !resumeRightId || resumeLeftId === resumeRightId" @click="runResumeDiff">查看差异</el-button>
          </div>
          <p v-if="resumeLeftId && resumeLeftId === resumeRightId" class="note">请选择两个不同版本。</p>

          <el-alert v-if="resumeDiffState === 'error'" type="error" :closable="false" show-icon :title="resumeDiffError" class="result-error">
            <el-button text type="primary" @click="runResumeDiff">重试</el-button>
          </el-alert>
          <p v-else-if="resumeDiffState === 'idle'" class="note">选好两个版本后查看新增、删除与修改的条目。</p>
          <p v-else-if="resumeDiffState === 'loading'" class="note">正在计算差异…</p>
          <el-empty v-else-if="resumeDiffState === 'success' && resumeDiff && !resumeDiffTotal" description="两个版本没有条目差异。" />
          <div v-else-if="resumeDiffState === 'success' && resumeDiff" class="diff-blocks">
            <section v-if="resumeDiff.added?.length" class="diff-block">
              <h3>新增 <span class="num">{{ resumeDiff.added.length }}</span></h3>
              <ul>
                <li v-for="item in resumeDiff.added" :key="item.id">
                  <span class="muted">{{ item.item_type }}</span>
                  <pre>{{ summarizeData(item.data) }}</pre>
                </li>
              </ul>
            </section>
            <section v-if="resumeDiff.removed?.length" class="diff-block">
              <h3>删除 <span class="num">{{ resumeDiff.removed.length }}</span></h3>
              <ul>
                <li v-for="item in resumeDiff.removed" :key="item.id">
                  <span class="muted">{{ item.item_type }}</span>
                  <pre>{{ summarizeData(item.data) }}</pre>
                </li>
              </ul>
            </section>
            <section v-if="resumeDiff.changed?.length" class="diff-block">
              <h3>修改 <span class="num">{{ resumeDiff.changed.length }}</span></h3>
              <ul>
                <li v-for="item in resumeDiff.changed" :key="item.id">
                  <span class="muted">{{ item.item_type }}</span>
                  <div class="change-grid">
                    <div>
                      <span class="change-label">之前</span>
                      <pre>{{ summarizeDiffSide(item.before) }}</pre>
                    </div>
                    <div>
                      <span class="change-label">之后</span>
                      <pre>{{ summarizeDiffSide(item.after) }}</pre>
                    </div>
                  </div>
                </li>
              </ul>
            </section>
          </div>
        </template>
      </section>
    </template>

    <!-- 补全资料：问题按报告懒加载；提交只创建草稿，确认仍由用户在简历页手动完成。 -->
    <el-dialog
      v-model="profileVisible"
      :title="profileMatch ? `补全资料 · ${columnLabel(profileMatch)}` : '补全资料'"
      width="min(640px, 94vw)"
      append-to-body
    >
      <el-skeleton v-if="profileState === 'loading'" :rows="6" animated />
      <el-alert v-else-if="profileState === 'error'" type="error" :closable="false" show-icon :title="profileError">
        <el-button v-if="profileMatch" text type="primary" @click="openProfile(profileMatch)">重新加载</el-button>
      </el-alert>
      <el-empty v-else-if="profileState === 'empty'" description="这份报告没有需要补全的条目。" :image-size="72" />
      <template v-else-if="profileState === 'ready'">
        <p class="note">只生成新的简历草稿，不会自动确认；生成后请在简历页核对事实再手动确认。</p>
        <ul class="profile-questions">
          <li v-for="question in profileQuestions" :key="question.requirement_id" class="profile-question">
            <div class="profile-question-head">
              <span class="profile-requirement">{{ question.requirement_text || '未命名要求' }}</span>
              <el-tag v-if="question.status" :type="statusType(question.status)" size="small" effect="light">{{ statusLabel(question.status) }}</el-tag>
            </div>
            <label class="field">
              <span class="field-label">{{ question.question }}</span>
              <el-input
                v-model="profileTexts[question.requirement_id]"
                type="textarea"
                :autosize="{ minRows: 2, maxRows: 5 }"
                maxlength="1000"
                placeholder="写下真实经历、数字或证据；没有就留空"
              />
            </label>
          </li>
        </ul>
        <p v-if="profileSubmitError" class="profile-error" role="alert">{{ profileSubmitError }}</p>
        <p class="note" role="status">已填写 {{ profileAnswers.length }} / {{ profileQuestions.length }} 条；至少一条非空才能生成。</p>
      </template>
      <template #footer>
        <el-button @click="profileVisible = false">取消</el-button>
        <el-button v-if="profileState === 'ready'" type="primary" :loading="profileSubmitting" :disabled="!profileCanSubmit" @click="submitProfile">生成简历草稿</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
/* 页面根节点不加 max-width：内容区宽度由外壳控制（契约 §2）。 */
.compare > .panel,
.compare .result-error { margin-bottom: 20px; }

/* 报告选择卡：中性选中态，不用旧绿系高亮。 */
.report-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.report-card {
  display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: start; gap: 10px;
  padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius-sm);
  background: var(--surface);
}
.report-card.selected { border-color: var(--ink); background: var(--soft); }
.report-check { display: flex; align-items: flex-start; width: 100%; height: auto; white-space: normal; }
.report-check :deep(.el-checkbox__input) { margin-top: 3px; }
.report-check :deep(.el-checkbox__label) { display: block; width: 100%; padding-left: 10px; white-space: normal; line-height: 1.55; }
.report-main { display: grid; gap: 4px; min-width: 0; }
.report-main strong { overflow-wrap: anywhere; }
.report-main small { color: var(--muted); font-size: 12px; }
.report-metrics { display: flex; flex-wrap: wrap; gap: 4px 14px; color: var(--muted); font-size: 12px; }
.report-metrics b { color: var(--ink); font-size: 15px; font-weight: 600; }
.export-links { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 2px 12px; font-size: 12px; }
.compare-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 16px; }
.compare-actions .note { max-width: 56ch; }

/* 表格：容器内横向滚动，数值列右对齐，行头用弱化的次级文字。 */
.tablewrap { overflow-x: auto; border-top: 1px solid var(--line); }
.metric-table, .diff-table { min-width: 620px; }
/* 指标表一行一指标，不需要身份行那么高；压到 46px 才能一眼看完七行。 */
.metric-table td { height: 46px; }
.diff-table td { height: 54px; }
.metric-table tbody th, .diff-table tbody th { border-top: 1px solid var(--row-line); color: var(--ink); font-size: 13px; font-weight: 400; text-align: left; height: 46px; }
.metric-table th, .metric-table td { padding: 0 24px; }
.metric-table thead th { white-space: nowrap; }
.diff-table th, .diff-table td { padding: 0 16px; }
.diff-table thead th.num, .diff-table td.num { text-align: right; }
.diff-table .col-req { min-width: 220px; text-align: left; }
.diff-table .col-cat, .diff-table .col-req-flag { width: 88px; text-align: left; }
.diff-table .col-changed { width: 92px; }
.metric-table td, .metric-table th.num { font-variant-numeric: tabular-nums; }

.note { color: var(--muted); font-size: 13px; line-height: 1.6; }
/* 禁用按钮仍要能读清标签（全局 disabled 文字过浅），并在旁边给出启用条件。 */
:deep(.el-button.is-disabled) { color: var(--muted); background: var(--soft); border-color: transparent; }
.back-entry .link { color: var(--accent); }
.compare-note { padding: 0 24px 16px; }
.profile-entry { border-top: 1px solid var(--line); }
.profile-entry h3 { margin-bottom: 6px; }
.profile-entry .note { margin-bottom: 12px; }
.profile-reports { display: flex; flex-wrap: wrap; gap: 8px 14px; margin: 0; padding: 0; list-style: none; }
.profile-reports li { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.profile-report-label { font-size: 13px; overflow-wrap: anywhere; }
.ai-summary { margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--line); font-size: 13px; }
.ai-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; margin-bottom: 10px; }
.ai-head h3 { margin-bottom: 4px; }
.ai-summary ol, .ai-summary ul { margin: 10px 0 0; padding-left: 20px; }
.ai-error { color: #8e302d; margin-top: 8px; }
.back-entry { margin-top: 18px; }
.result-error { margin-bottom: 20px; }
.diff-picker { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; }
.diff-picker .field { min-width: 220px; }
.diff-blocks { display: grid; gap: 16px; margin-top: 18px; }
.diff-block h3 { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.diff-block ul { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.diff-block li { padding: 10px 12px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.diff-block pre {
  margin: 8px 0 0; padding: 8px 10px; border-radius: var(--radius-sm);
  background: var(--soft); font-size: 12px; line-height: 1.5;
  white-space: pre-wrap; overflow-wrap: anywhere;
}
.change-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 8px; }
.change-label { color: var(--muted); font-size: 12px; }
.profile-questions { display: grid; gap: 12px; max-height: 56vh; margin: 0; padding: 0; overflow-y: auto; list-style: none; }
.profile-question { display: grid; gap: 8px; padding: 12px; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.profile-question-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
.profile-requirement { font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.profile-error { margin-top: 10px; color: #8e302d; font-size: 13px; }

@media (max-width: 900px) {
  .report-list { grid-template-columns: minmax(0, 1fr); }
  .change-grid { grid-template-columns: minmax(0, 1fr); }
}

@media (max-width: 680px) {
  .compare-actions { flex-direction: column; align-items: stretch; }
  .report-card { grid-template-columns: minmax(0, 1fr); }
  .export-links { justify-content: flex-start; }
  .diff-picker .field { min-width: 0; width: 100%; }
  .profile-reports li { width: 100%; justify-content: space-between; }
  .profile-questions { max-height: none; }
  .ai-head { flex-direction: column; }
}
</style>
