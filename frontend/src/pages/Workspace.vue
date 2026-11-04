<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElSkeleton } from 'element-plus'

/**
 * 工作台：只回答“现在最该推进哪一步”，不堆功能、不放 KPI 卡片行。
 *
 * 数据边界（设计规范 §5.1 + 改造契约 §4.1）：只读 /api/overview、/api/resumes、
 * /api/applications、/api/documents，不新增接口。
 * 2026-11-04 岗位与匹配功能下线：不再请求岗位与匹配接口，也不展示目标岗位、
 * 匹配分数与建议入口；后端接口与数据保留，后续恢复时再接入。
 * 接口没有的字段（公司、版本编辑时间）如实留空，不用推算值冒充。
 */
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type DocumentRow = { id: string; resume_version_id: string; status: string; created_at: string; ready_at: string | null }
type Application = {
  id: string
  resume_version_id: string
  status: string
  updated_at: string
}
type Overview = {
  resumes: number
  confirmed_versions: number
  ready_documents: number
  applications: number
  applications_by_status: Record<string, number>
}
type Todo = { title: string; note: string; to: string }
type Activity = { text: string; at: string }

const state = ref<'loading' | 'error' | 'success'>('loading')
const error = ref('')
const overview = ref<Overview>()
const resumes = ref<Resume[]>([])
const applications = ref<Application[]>([])
const documents = ref<DocumentRow[]>([])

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
      fetch('/api/resumes'),
      fetch('/api/applications'),
      fetch('/api/documents'),
    ])
    const [overviewBody, resumeBody, appBody, docBody] = await Promise.all([
      readJson<Overview>(responses[0]),
      readJson<Resume[]>(responses[1]),
      readJson<Application[]>(responses[2]),
      readJson<DocumentRow[]>(responses[3]),
    ])
    // 只有 overview 是工作台主数据；其它接口失败时按空列表降级，页面结构不塌。
    if (!overviewBody) throw new Error('工作台加载失败，请检查网络后重试')
    overview.value = overviewBody
    resumes.value = Array.isArray(resumeBody) ? resumeBody : []
    applications.value = Array.isArray(appBody) ? appBody : []
    documents.value = Array.isArray(docBody) ? docBody : []
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '工作台加载失败'
  }
}

/** 当天待办：只从计数与投递状态派生，条件不成立就不显示，不写死演示待办。 */
const todos = computed<Todo[]>(() => {
  const summary = overview.value
  if (!summary) return []
  const list: Todo[] = []
  if (!summary.resumes) list.push({ title: '创建第一份简历', note: '从已有材料或空白草稿开始', to: '/resumes' })
  else if (!summary.confirmed_versions) list.push({ title: '确认一个简历版本', note: '只有确认版本会被投递引用', to: '/resumes' })
  const interviewing = summary.applications_by_status?.interview ?? 0
  if (interviewing > 0) list.push({ title: `准备 ${interviewing} 条面试`, note: '在投递跟踪里打开面试准备', to: '/applications' })
  if (summary.confirmed_versions > 0 && !summary.ready_documents) list.push({ title: '生成一份可投递 PDF', note: 'PDF 只渲染已确认版本', to: '/resumes' })
  if (summary.confirmed_versions > 0 && summary.ready_documents > 0 && !summary.applications) {
    list.push({ title: '记录第一条投递', note: '固定引用当时的简历版本与 PDF', to: '/applications' })
  }
  return list.slice(0, 3)
})

function resumeVersionOf(versionId: string) {
  for (const resume of resumes.value) {
    const version = resume.versions.find((item) => item.id === versionId)
    if (version) return `${resume.title} V${version.number}`
  }
  return '版本不可用'
}

/** 最近三条投递：状态与引用版本都能从接口还原；岗位接口已下线，不再拼岗位名。 */
const recentApplications = computed(() => {
  return [...applications.value]
    .sort((left, right) => timeValue(right.updated_at) - timeValue(left.updated_at))
    .slice(0, 3)
    .map((application) => ({
      id: application.id,
      stage: statusLabel(application.status),
      version: resumeVersionOf(application.resume_version_id),
      updated: formatTime(application.updated_at),
    }))
})

/** 最近活动：把投递更新、PDF 两类真实时间合并后取最近四条。 */
const activities = computed<Activity[]>(() => {
  const rows: Activity[] = []
  for (const application of [...applications.value].sort((left, right) => timeValue(right.updated_at) - timeValue(left.updated_at)).slice(0, 2)) {
    rows.push({ text: `投递进展 · 状态更新为「${statusLabel(application.status)}」`, at: application.updated_at })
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
        <p class="lede">整理经历、准备可投递材料、跟踪每一次投递。每一步都固定引用已经确认的版本。</p>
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
                  <th>阶段</th>
                  <th>引用版本</th>
                  <th>最近更新</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in recentApplications" :key="row.id">
                  <td><span class="pill">{{ row.stage }}</span></td>
                  <td class="muted">{{ row.version }}</td>
                  <td class="muted">{{ row.updated }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty inline">
            <p>还没有投递记录。</p>
            <RouterLink class="btn" to="/applications">去投递跟踪</RouterLink>
          </div>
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

      <section class="panel panel-pad activity-panel" aria-labelledby="activity-title">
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
        <p v-else class="note">还没有可以回看的工作记录。生成 PDF 或记录投递后，这里会出现摘要。</p>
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
@media (min-width: 1600px) {
  .grid { grid-template-columns: minmax(0, 1fr) 350px; }
}
@media (max-width: 900px) {
  .grid { grid-template-columns: minmax(0, 1fr); }
}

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

/* 表格只在自己的容器里滚动；阶段用带文字的标签。 */
.tablewrap table th,
.tablewrap table td { padding-right: 12px; }
.tablewrap table th:last-child,
.tablewrap table td:last-child { padding-right: 0; }
.tablewrap table td { font-size: 13px; }
.empty.inline { padding: 28px 0 8px; }
.empty.inline p { margin-bottom: 14px; }

.activity-panel { margin-top: 20px; }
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

@media (max-width: 680px) {
  /* 手机保留标题与主操作同屏，但标题占满一行后再放按钮，避免中文标题被挤到断行。 */
  .page-head { flex-direction: column; }
  .page-head .actions { justify-content: flex-start; }
  .activity-panel { margin-top: 16px; }
}
</style>
