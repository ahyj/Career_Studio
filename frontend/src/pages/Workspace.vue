<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElEmpty, ElSkeleton, ElTag } from 'element-plus'

/** 工作台：只做“现在最该做哪一步”的引导，不在首页堆功能。 */
type NextAction = { key: string; label: string; to: string }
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
  next_actions: NextAction[]
}

const state = ref<'loading' | 'error' | 'success'>('loading')
const error = ref('')
const data = ref<Overview>()
const stats = computed(() => [
  { label: '简历', value: data.value?.resumes ?? 0, hint: `${data.value?.confirmed_versions ?? 0} 个确认版本` },
  { label: '岗位', value: data.value?.jobs ?? 0, hint: `${data.value?.confirmed_job_versions ?? 0} 个确认版本` },
  { label: '匹配报告', value: data.value?.matches ?? 0, hint: '确定性规则生成' },
  { label: 'PDF', value: data.value?.ready_documents ?? 0, hint: '已生成可投递' },
  { label: '投递', value: data.value?.applications ?? 0, hint: '含状态历史' },
])
const activeApplications = computed(() => data.value?.applications_by_status?.interview ?? 0)

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const response = await fetch('/api/overview')
    if (!response.ok) throw new Error('工作台加载失败，请检查网络后重试')
    data.value = await response.json()
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '工作台加载失败'
  }
}

function formatDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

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

onMounted(load)
</script>

<template>
  <section class="workbench">
    <header class="page-head">
      <div>
        <p class="kicker">工作台</p>
        <h1>今天先把哪一步往前推？</h1>
        <p class="lede">从确认简历开始，到岗位匹配、PDF、投递记录；每一步都固定引用已经确认的版本。</p>
      </div>
      <el-tag v-if="activeApplications" effect="plain" round>{{ activeApplications }} 个面试中</el-tag>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="5" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <template v-else-if="data">
      <ul class="stats" aria-label="关键数据">
        <li v-for="stat in stats" :key="stat.label">
          <strong>{{ stat.value }}</strong>
          <span>{{ stat.label }}</span>
          <small>{{ stat.hint }}</small>
        </li>
      </ul>

      <div class="columns">
        <section class="next" aria-label="下一步">
          <h2>下一步</h2>
          <el-empty v-if="!data.next_actions.length" description="主流程都已完成，可以去投递台更新状态。" />
          <ol v-else>
            <li v-for="action in data.next_actions" :key="action.key">
              <RouterLink :to="action.to">{{ action.label }}</RouterLink>
            </li>
          </ol>
        </section>

        <section class="recent" aria-label="最近投递">
          <div class="recent-head">
            <h2>最近投递</h2>
            <RouterLink to="/applications">全部投递</RouterLink>
          </div>
          <el-empty v-if="!data.recent_applications.length" description="还没有投递记录。" />
          <ul v-else>
            <li v-for="application in data.recent_applications" :key="application.id">
              <span class="dot" :class="application.status" aria-hidden="true" />
              <span class="status">{{ statusLabel(application.status) }}</span>
              <small>{{ formatDate(application.created_at) }}</small>
            </li>
          </ul>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped>
.workbench { max-width: 1100px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 24px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: 0.14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(26px, 3.4vw, 38px); line-height: 1.25; color: #1f2d26; }
.lede { margin: 10px 0 0; color: #5d6d63; max-width: 46em; line-height: 1.6; }
.stats { list-style: none; margin: 0 0 26px; padding: 0; display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); border-top: 1px solid #dbe3dc; border-bottom: 1px solid #dbe3dc; }
.stats li { padding: 16px 14px; display: grid; gap: 2px; border-right: 1px solid #e4eae5; }
.stats li:last-child { border-right: 0; }
.stats strong { font-size: 26px; line-height: 1.1; color: #28664f; font-variant-numeric: tabular-nums; }
.stats span { font-size: 13px; color: #2d3e34; font-weight: 600; }
.stats small { color: #7a8a80; font-size: 11.5px; }
.columns { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 26px; }
.next, .recent { border: 1px solid #dbe3dc; border-radius: 10px; padding: 18px 20px; background: #fbfdfb; }
h2 { margin: 0 0 12px; font-size: 16px; color: #22302a; }
.next ol { margin: 0; padding: 0; list-style: none; display: grid; gap: 10px; counter-reset: step; }
.next li { counter-increment: step; }
.next li a { display: flex; align-items: center; gap: 10px; padding: 11px 12px; border: 1px solid #dbe3dc; border-radius: 8px; color: #1f5a42; text-decoration: none; background: #fff; }
.next li a::before { content: counter(step); display: grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; background: #e5f0e9; color: #28664f; font-size: 12px; }
.next li a:hover { border-color: #9fbfae; }
.next li a:focus-visible { outline: 3px solid #9fbfae; outline-offset: 2px; }
.recent-head { display: flex; align-items: baseline; justify-content: space-between; }
.recent-head a { color: #28664f; font-size: 12.5px; }
.recent ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 9px; }
.recent li { display: flex; align-items: center; gap: 9px; color: #52645a; font-size: 13px; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #a7b5ab; }
.dot.interview { background: #2f7d5b; }
.dot.offer { background: #28664f; }
.dot.rejected { background: #b4552d; }
.status { min-width: 70px; color: #2d3e34; }
@media (max-width: 900px) { .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } .stats li { border-bottom: 1px solid #e4eae5; } .columns { grid-template-columns: 1fr; } }
@media (max-width: 620px) { .page-head { flex-direction: column; } .stats { grid-template-columns: 1fr; } }
</style>
