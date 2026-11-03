<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElSkeleton } from 'element-plus'

/**
 * 工作台：只回答“现在最该推进哪一步”，不堆功能、不放 KPI 卡片行。
 *
 * 数据边界（设计规范 §5.1 + 改造契约 §4.1）：只读 /api/overview、/api/jobs、
 * /api/resumes、/api/applications、/api/documents、/api/matches，不新增接口。
 * 接口没有的字段（岗位公司、版本编辑时间）如实留空，不用推算值冒充。
 */
type JobVersion = { id: string; number: number; status: string; title: string }
type Job = { id: string; title: string; versions: JobVersion[] }
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type DocumentRow = { id: string; resume_version_id: string; status: string; created_at: string; ready_at: string | null }
type Application = {
  id: string
  job_id: string
  job_version_id: string
  resume_version_id: string
  status: string
  created_at: string
  updated_at: string
}
type MatchRow = {
  id: string
  created_at: string | null
  resume_version_id: string
  job_version_id: string
  overall_score: number | null
  summary: { unknown_count?: number; requirement_count?: number }
}
type Overview = {
  resumes: number
  confirmed_versions: number
  jobs: number
  confirmed_job_versions: number
  matches: number
  ready_documents: number
  applications: number
  applications_by_status: Record<string, number>
  recent_applications: Array<{ id: string; status: string; job_id: string; created_at: string }>
  next_actions: Array<{ key: string; label: string; to: string }>
}
type Stage = { label: string; note: string; state: 'done' | 'current' | 'todo' }
type Todo = { title: string; note: string; to: string }
type Activity = { text: string; at: string }

const state = ref<'loading' | 'error' | 'success'>('loading')
const error = ref('')
const overview = ref<Overview>()
const jobs = ref<Job[]>([])
const resumes = ref<Resume[]>([])
const applications = ref<Application[]>([])
const documents = ref<DocumentRow[]>([])
const matches = ref<MatchRow[]>([])

const STATUS_LABELS: Record<string, string> = {
  pending: '待投递',
  applied: '已投递',
  screening: '筛选中',
  assessment: '笔试/测评',
  interview: '面试',
  offer: 'Offer',
  rejected: '拒绝',
  withdrawn: '主动终止',
}

function statusLabel(value: string) {
  return STATUS_LABELS[value] || value
}

/** 时间显示统一到分钟；缺失或非法时给“时间未知”，不渲染 Invalid Date。 */
function formatTime(value?: string | null) {
  if (!value) return '时间未知'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间未知'
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function timeValue(value?: string | null) {
  if (!value) return 0
  const parsed = Date.parse(value)
  return Number.isNaN(parsed) ? 0 : parsed
}

async function readJson<T>(response: Response): Promise<T | null> {
  if (!response.ok) return null
  try {
    return (await response.json()) as T
  } catch {
    return null
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const responses = await Promise.all([
      fetch('/api/overview'),
      fetch('/api/jobs'),
      fetch('/api/resumes'),
      fetch('/api/applications'),
      fetch('/api/documents'),
      fetch('/api/matches'),
    ])
    const [overviewBody, jobBody, resumeBody, appBody, docBody, matchBody] = await Promise.all([
      readJson<Overview>(responses[0]),
      readJson<Job[]>(responses[1]),
      readJson<Resume[]>(responses[2]),
      readJson<Application[]>(responses[3]),
      readJson<DocumentRow[]>(responses[4]),
      readJson<MatchRow[]>(responses[5]),
    ])
    // 只有 overview 是工作台主数据；其它接口失败时按空列表降级，页面结构不塌。
    if (!overviewBody) throw new Error('工作台加载失败，请检查网络后重试')
    overview.value = overviewBody
    jobs.value = Array.isArray(jobBody) ? jobBody : []
    resumes.value = Array.isArray(resumeBody) ? resumeBody : []
    applications.value = Array.isArray(appBody) ? appBody : []
    documents.value = Array.isArray(docBody) ? docBody : []
    matches.value = Array.isArray(matchBody) ? matchBody.filter((row) => row && typeof row.id === 'string') : []
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '工作台加载失败'
  }
}

/**
 * 最近一份匹配报告作为“当前目标岗位”的锚点：它同时固定了岗位版本与简历版本，
 * 不用额外接口就能说明“现在在看哪个岗位、对照哪一版简历”。
 */
const latestMatch = computed(() => {
  return [...matches.value].sort((left, right) => timeValue(right.created_at) - timeValue(left.created_at))[0]
})

const currentJob = computed<Job | undefined>(() => {
  const versionId = latestMatch.value?.job_version_id
  const matched = versionId ? jobs.value.find((job) => job.versions.some((version) => version.id === versionId)) : undefined
  return matched || jobs.value[0]
})

const currentJobVersion = computed<JobVersion | undefined>(() => {
  const job = currentJob.value
  if (!job) return undefined
  const anchored = latestMatch.value?.job_version_id
  return job.versions.find((version) => version.id === anchored)
    || job.versions.find((version) => version.status === 'confirmed')
    || job.versions[0]
})

type ResumeRef = { title: string; number: number; status: string }

/** 当前简历版本：优先用最近匹配/投递引用的版本，其次退回第一份已确认版本。 */
const currentResume = computed<ResumeRef | undefined>(() => {
  const wanted = latestMatch.value?.resume_version_id || applications.value[0]?.resume_version_id
  for (const resume of resumes.value) {
    const version = resume.versions.find((item) => item.id === wanted)
    if (version) return { title: resume.title, number: version.number, status: version.status }
  }
  for (const resume of resumes.value) {
    const version = resume.versions.find((item) => item.status === 'confirmed') || resume.versions[0]
    if (version) return { title: resume.title, number: version.number, status: version.status }
  }
  return undefined
})

const jobMark = computed(() => (currentJob.value?.title || '·').trim().slice(0, 1))

const scoreText = computed(() => {
  const score = latestMatch.value?.overall_score
  return score === null || score === undefined ? '未生成' : `${Math.round(score * 100)}%`
})

const unknownCount = computed(() => latestMatch.value?.summary?.unknown_count ?? 0)

const canReview = computed(() => (overview.value?.confirmed_versions ?? 0) > 0)

/**
 * 四段流程只做展示分组：每一段的完成条件都来自真实计数/匹配摘要，
 * 找不到第一段未完成的就是当前段，避免出现“进度条自说自话”。
 */
const stages = computed<Stage[]>(() => {
  const flags = [
    (overview.value?.confirmed_versions ?? 0) > 0,
    Boolean(latestMatch.value),
    Boolean(latestMatch.value) && unknownCount.value === 0,
    (overview.value?.ready_documents ?? 0) > 0,
  ]
  const current = flags.findIndex((flag) => !flag)
  const labels = ['经历整理', '匹配完成', '建议核对', '投递材料']
  const notes = ['确认一版简历', '生成匹配报告', '逐条核对证据', '生成可投递 PDF']
  return labels.map((label, index) => ({
    label,
    note: notes[index],
    state: current === -1 || index < current ? 'done' : index === current ? 'current' : 'todo',
  }))
})

/** 当天待办：只从计数与匹配摘要派生，条件不成立就不显示，不写死演示待办。 */
const todos = computed<Todo[]>(() => {
  const summary = overview.value
  if (!summary) return []
  const list: Todo[] = []
  if (!summary.resumes) list.push({ title: '创建第一份简历', note: '从已有材料或空白草稿开始', to: '/resumes' })
  else if (!summary.confirmed_versions) list.push({ title: '确认一个简历版本', note: '只有确认版本会被匹配和投递引用', to: '/resumes' })
  if (!summary.jobs) list.push({ title: '录入目标岗位 JD', note: '岗位要求是匹配的唯一输入', to: '/jobs' })
  if (unknownCount.value > 0) list.push({ title: `核对 ${unknownCount.value} 项信息不足的要求`, note: '最近一份匹配报告里还没有找到证据', to: '/jobs' })
  const interviewing = summary.applications_by_status?.interview ?? 0
  if (interviewing > 0) list.push({ title: `准备 ${interviewing} 条面试`, note: '在投递跟踪里打开面试准备', to: '/applications' })
  if (summary.confirmed_versions > 0 && !summary.ready_documents) list.push({ title: '生成一份可投递 PDF', note: 'PDF 只渲染已确认版本', to: '/resumes' })
  if (summary.confirmed_versions > 0 && summary.ready_documents > 0 && !summary.applications) {
    list.push({ title: '记录第一条投递', note: '固定引用当时的简历版本与 PDF', to: '/applications' })
  }
  return list.slice(0, 3)
})

function jobTitleOf(jobId: string) {
  return jobs.value.find((job) => job.id === jobId)?.title || '岗位已不可用'
}

/** 匹配报告只带 job_version_id，要跨一级找到岗位标题，才好在活动里说清是哪个岗位。 */
function jobTitleByVersion(versionId: string) {
  return jobs.value.find((job) => job.versions.some((version) => version.id === versionId))?.title || '岗位已不可用'
}

function resumeVersionOf(versionId: string) {
  for (const resume of resumes.value) {
    const version = resume.versions.find((item) => item.id === versionId)
    if (version) return `${resume.title} V${version.number}`
  }
  return '版本不可用'
}

/** 最近三条投递：岗位、阶段、引用版本都能从接口还原；公司字段后端未保存，如实留空。 */
const recentApplications = computed(() => {
  return [...applications.value]
    .sort((left, right) => timeValue(right.created_at) - timeValue(left.created_at))
    .slice(0, 3)
    .map((application) => ({
      id: application.id,
      job: jobTitleOf(application.job_id),
      stage: statusLabel(application.status),
      version: resumeVersionOf(application.resume_version_id),
    }))
})

/** 最近活动：把匹配、投递更新、PDF 三类真实时间合并后取最近四条。 */
const activities = computed<Activity[]>(() => {
  const rows: Activity[] = []
  for (const match of [...matches.value].sort((left, right) => timeValue(right.created_at) - timeValue(left.created_at)).slice(0, 2)) {
    if (match.created_at) rows.push({ text: `生成匹配报告 · ${jobTitleByVersion(match.job_version_id)}`, at: match.created_at })
  }
  for (const application of [...applications.value].sort((left, right) => timeValue(right.updated_at) - timeValue(left.updated_at)).slice(0, 2)) {
    rows.push({ text: `投递进展 · ${jobTitleOf(application.job_id)} → ${statusLabel(application.status)}`, at: application.updated_at })
  }
  for (const document of [...documents.value].sort((left, right) => timeValue(right.created_at) - timeValue(left.created_at)).slice(0, 2)) {
    rows.push({
      text: `投递材料 · ${resumeVersionOf(document.resume_version_id)} PDF ${document.status === 'ready' ? '已就绪' : '生成中'}`,
      at: document.ready_at || document.created_at,
    })
  }
  return rows.filter((row) => timeValue(row.at) > 0).sort((left, right) => timeValue(right.at) - timeValue(left.at)).slice(0, 4)
})

onMounted(load)
</script>

<template>
  <section class="workbench">
    <header class="page-head">
      <div>
        <h1>把下一步，落到实处。</h1>
        <p class="lede">围绕当前目标岗位，整理经历、核对建议、准备投递材料。每一步都固定引用已经确认的版本。</p>
      </div>
      <div class="actions">
        <RouterLink class="btn primary" to="/resumes">新建简历</RouterLink>
      </div>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="8" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else-if="overview">
      <div class="grid">
        <section class="panel focus" aria-labelledby="focus-title">
          <div class="focus-top">
            <div class="row">
              <span class="companymark" aria-hidden="true">{{ jobMark }}</span>
              <div>
                <p class="kicker">当前目标岗位</p>
                <h2 id="focus-title">{{ currentJob?.title || '还没有目标岗位' }}</h2>
              </div>
            </div>
            <span v-if="currentJobVersion" class="pill">{{ currentJobVersion.status === 'confirmed' ? '岗位已确认' : '岗位草稿' }}</span>
            <span v-else class="pill">待录入</span>
          </div>

          <dl class="facts">
            <div>
              <dt>公司</dt>
              <dd class="muted">未记录</dd>
            </div>
            <div>
              <dt>岗位版本</dt>
              <dd>{{ currentJobVersion ? `V${currentJobVersion.number}` : '未记录' }}</dd>
            </div>
            <div>
              <dt>当前简历版本</dt>
              <dd>{{ currentResume ? `${currentResume.title} V${currentResume.number}` : '未记录' }}</dd>
            </div>
            <div>
              <dt>最近编辑</dt>
              <dd class="muted">未记录</dd>
            </div>
          </dl>
          <p class="note factnote">岗位接口只保存岗位标题，版本接口不返回编辑时间；这两项留空，不补造。</p>

          <ol class="process" aria-label="投递准备进度">
            <li v-for="stage in stages" :key="stage.label" :class="stage.state">
              <span class="stage-label">{{ stage.label }}</span>
              <span class="stage-state">{{ stage.state === 'done' ? '已完成' : stage.state === 'current' ? '当前' : '未开始' }}</span>
            </li>
          </ol>

          <div class="focus-foot">
            <div class="evidence-mini">
              <span><b class="blue num">{{ scoreText }}</b> 匹配分数</span>
              <span><b class="num">{{ unknownCount }}</b> 项待核对</span>
            </div>
            <RouterLink v-if="canReview" class="btn primary" to="/suggestions">继续审核</RouterLink>
            <button v-else class="btn primary" type="button" disabled aria-describedby="review-hint">继续审核</button>
          </div>
          <p v-if="!canReview" id="review-hint" class="note focus-hint">还没有已确认的简历版本；建议审核会引用它，所以先确认一版。</p>
        </section>

        <aside class="panel panel-pad todos" aria-labelledby="todo-title">
          <div class="panelhead">
            <h2 id="todo-title">当天待办</h2>
            <span class="note">今天</span>
          </div>
          <p v-if="!todos.length" class="note todo-empty">主流程都已经完成，可以去投递跟踪更新进展。</p>
          <div v-else class="todo-list">
            <div v-for="todo in todos" :key="todo.title" class="todo-item">
              <span class="circle" aria-hidden="true" />
              <div>
                <RouterLink class="todo-link" :to="todo.to">{{ todo.title }}</RouterLink>
                <p>{{ todo.note }}</p>
              </div>
            </div>
          </div>
        </aside>
      </div>

      <div class="grid lower">
        <section class="panel panel-pad" aria-labelledby="apps-title">
          <div class="panelhead">
            <div class="headtext">
              <h2 id="apps-title">正在推进的投递</h2>
              <p>每条记录都保留当时使用的简历版本</p>
            </div>
            <RouterLink class="link" to="/applications">查看全部</RouterLink>
          </div>
          <div v-if="recentApplications.length" class="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>岗位</th>
                  <th>公司</th>
                  <th>阶段</th>
                  <th>引用版本</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in recentApplications" :key="row.id">
                  <td>{{ row.job }}</td>
                  <td class="muted">未记录</td>
                  <td><span class="pill">{{ row.stage }}</span></td>
                  <td class="muted">{{ row.version }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty inline">
            <p>还没有投递记录。</p>
            <RouterLink class="btn" to="/applications">去投递跟踪</RouterLink>
          </div>
        </section>

        <aside class="panel panel-pad" aria-labelledby="activity-title">
          <div class="panelhead">
            <h2 id="activity-title">最近活动</h2>
            <span class="note">只读</span>
          </div>
          <div v-if="activities.length" class="activity">
            <div v-for="row in activities" :key="`${row.text}-${row.at}`" class="activity-row">
              <span class="activity-dot" aria-hidden="true" />
              <div>
                <p>{{ row.text }}</p>
                <time>{{ formatTime(row.at) }}</time>
              </div>
            </div>
          </div>
          <p v-else class="note">还没有可以回看的工作记录。生成匹配或投递后，这里会出现摘要。</p>
        </aside>
      </div>

      <section class="panel ledger" aria-labelledby="ledger-title">
        <div class="row wrap">
          <svg viewBox="0 0 24 24" aria-hidden="true" class="ledger-icon">
            <path d="M12 3 20 6v6c0 4-3.4 7.4-8 9-4.6-1.6-8-5-8-9V6l8-3Z" />
            <path d="m8.5 12 2.4 2.4 4.6-4.8" />
          </svg>
          <div>
            <strong id="ledger-title">你的事实，你来确认。</strong>
            <p class="note">AI 只提出候选，接受后也只生成新草稿；已确认的版本不会在这里被改写。</p>
          </div>
        </div>
        <RouterLink class="link" to="/suggestions">查看建议</RouterLink>
      </section>
    </template>
  </section>
</template>

<style scoped>
/* 页面只写自己的双栏栅格；外层留白、标题区与面板外观由 shell.css / base.css 统一。 */
.grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 310px;
  gap: 20px;
  align-items: start;
}
.grid.lower { margin-top: 20px; }
@media (min-width: 1600px) {
  .grid { grid-template-columns: minmax(0, 1fr) 350px; }
}
@media (max-width: 900px) {
  .grid { grid-template-columns: minmax(0, 1fr); }
}

/* 目标岗位：比其它面板更大的留白，让“下一步”先被读到。 */
.focus { padding: 26px 28px; }
.focus-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}
.companymark {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border: 1px solid var(--control-line);
  border-radius: 9px;
  font-size: 17px;
  font-weight: 600;
  flex-shrink: 0;
}
.focus-top h2 { margin-top: 6px; font-size: 20px; }

.facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 22px 0 0;
  padding: 16px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
}
.facts div { min-width: 0; }
.facts dt { color: var(--muted); font-size: 12px; }
.facts dd { margin: 4px 0 0; font-size: 13px; overflow-wrap: anywhere; }
.factnote { margin-top: 10px; }

/* 四段流程：段与段之间用结构线表达顺序，当前段用证据蓝，并带文字状态。 */
.process {
  display: flex;
  gap: 0;
  margin: 24px 0;
  padding: 0;
  list-style: none;
}
.process li {
  flex: 1;
  min-width: 0;
  position: relative;
  padding-top: 16px;
  border-top: 2px solid var(--line);
  color: var(--muted);
  font-size: 12px;
}
.process li::before {
  content: "";
  position: absolute;
  top: -5px;
  left: 0;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #b6bbc1;
}
.process li.done { border-color: #727b85; }
.process li.done::before { background: #727b85; }
.process li.current { border-color: var(--accent); color: var(--accent); }
.process li.current::before { background: var(--accent); }
.stage-label { display: block; font-size: 13px; }
.process li.current .stage-label { font-weight: 600; }
.stage-state { display: block; margin-top: 2px; font-size: 12px; }

.focus-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding-top: 18px;
  border-top: 1px solid var(--line);
}
.evidence-mini { display: flex; gap: 20px; font-size: 13px; }
.evidence-mini b { font-weight: 500; }
.focus-hint { margin-top: 10px; }

/* 当天待办：圆圈只表示未完成，真正的入口是可聚焦的文字链接。 */
.todo-list { display: grid; }
.todo-item {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: 14px 0;
  border-bottom: 1px solid var(--line);
}
.todo-item:first-child { padding-top: 0; }
.todo-item:last-child { padding-bottom: 0; border-bottom: 0; }
.circle {
  width: 18px;
  height: 18px;
  margin-top: 2px;
  border: 1px solid #c5cbd2;
  border-radius: 50%;
  flex-shrink: 0;
}
.todo-link {
  display: inline-block;
  font-size: 14px;
  color: var(--ink);
  text-underline-offset: 4px;
}
.todo-link:hover { text-decoration: underline; }
.todo-item p { margin-top: 3px; font-size: 12px; color: var(--muted); }
.todo-empty { padding-top: 4px; }

.headtext p { color: var(--muted); font-size: 13px; margin-top: 4px; }

/* 表格只在自己的容器里滚动；身份列在前，阶段用带文字的标签。 */
.tablewrap table th,
.tablewrap table td { padding-right: 12px; }
.tablewrap table th:last-child,
.tablewrap table td:last-child { padding-right: 0; }
.tablewrap table td { font-size: 13px; }
.empty.inline { padding: 28px 0 8px; }
.empty.inline p { margin-bottom: 14px; }

.activity { display: grid; gap: 18px; }
.activity-row { display: grid; grid-template-columns: 7px minmax(0, 1fr); gap: 12px; }
.activity-dot {
  width: 5px;
  height: 5px;
  margin-top: 9px;
  border-radius: 50%;
  background: #9299a1;
}
.activity-row p { font-size: 13px; overflow-wrap: anywhere; }
.activity-row time { font-size: 12px; color: var(--muted); }

.ledger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-top: 20px;
  padding: 18px 24px;
}
.ledger-icon {
  width: 20px;
  height: 20px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  flex-shrink: 0;
}
.ledger strong { font-weight: 600; }
.ledger p { margin-top: 2px; }

@media (max-width: 1150px) {
  .facts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 680px) {
  .focus { padding: 22px 18px; }
  /* 手机保留标题与主操作同屏，但标题占满一行后再放按钮，避免中文标题被挤到断行。 */
  .page-head { flex-direction: column; }
  .page-head .actions { justify-content: flex-start; }
  .focus-top { flex-wrap: wrap; }
  /* 四段流程在手机上仍排成一行：每段只剩「名称 + 状态」两行，颜色之外还有文字。 */
  .process { margin: 20px 0; }
  .process li { font-size: 11px; }
  .stage-label { font-size: 12px; }
  .evidence-mini { flex-direction: column; gap: 4px; }
  .ledger { padding: 18px; }
}
</style>
