<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElCheckbox, ElCheckboxGroup, ElInput, ElOption, ElSelect, ElTag } from 'element-plus'

/** V1.5 FUT-14：批量粘贴 JD 建岗位，再用同一 confirmed 简历批量匹配。 */
type Version = { id: string; number: number; status: string; title: string }
type Job = { id: string; title: string; versions: Version[] }
type Resume = { id: string; title: string; versions: Version[] }
type BatchJobResult = { index: number; job_id: string; version_id: string; title: string }
type BatchMatchResult = { index: number; job_version_id: string; match_id: string }

const jobs = ref<Job[]>([])
const resumes = ref<Resume[]>([])
const resumeVersionId = ref('')
const selected = ref<string[]>([])
const rawJds = ref('')
const importing = ref(false)
const matching = ref(false)
const message = ref('')
const error = ref('')
const importResult = ref<{ created: BatchJobResult[]; failed: Array<{ index: number; error: string }> }>()
const matchResult = ref<{ matches: BatchMatchResult[]; failed: Array<{ index: number; error: string }> }>()
// 批量结果只影响展示顺序；接口返回顺序即用户勾选顺序，不重算匹配。
const sortMode = ref<'input' | 'title'>('input')

const confirmedResumes = computed(() =>
  resumes.value.flatMap((resume) => resume.versions.filter((v) => v.status === 'confirmed').map((v) => ({ ...v, resumeTitle: resume.title }))),
)
const confirmedJobs = computed(() =>
  jobs.value.flatMap((job) => job.versions.filter((v) => v.status === 'confirmed').map((v) => ({ ...v, jobTitle: job.title }))),
)
const jobTitleById = computed(() => new Map(confirmedJobs.value.map((item) => [item.id, item.jobTitle])))
const sortedMatches = computed(() => {
  const rows = [...(matchResult.value?.matches || [])]
  if (sortMode.value === 'title') rows.sort((a, b) => (jobTitleById.value.get(a.job_version_id) || '').localeCompare(jobTitleById.value.get(b.job_version_id) || '', 'zh-CN'))
  return rows
})

async function load() {
  const [jobsResponse, resumesResponse] = await Promise.all([fetch('/api/jobs'), fetch('/api/resumes')])
  if (jobsResponse.ok) jobs.value = await jobsResponse.json()
  if (resumesResponse.ok) resumes.value = await resumesResponse.json()
}

async function importJds() {
  if (importing.value) return
  const lines = rawJds.value.split('\n').map((line) => line.trim()).filter(Boolean)
  const items = lines.map((line) => {
    const [title, ...rest] = line.split('|')
    return { title: title.trim(), jd_text: rest.join('|').trim() || line }
  })
  if (!items.length || items.some((item) => !item.title || !item.jd_text)) {
    error.value = '每行格式：岗位标题 | JD 文本；至少一行'
    return
  }
  importing.value = true
  error.value = ''
  message.value = ''
  try {
    const response = await fetch('/api/jobs/batch', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jobs: items }) })
    if (!response.ok) throw new Error(await readError(response, '批量导入失败'))
    importResult.value = await response.json()
    message.value = `已创建 ${importResult.value?.created.length ?? 0} 个岗位草稿`
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '批量导入失败'
  } finally {
    importing.value = false
  }
}

async function batchMatch() {
  if (!resumeVersionId.value || !selected.value.length || matching.value) return
  matching.value = true
  error.value = ''
  message.value = ''
  try {
    const response = await fetch('/api/matches/batch', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ resume_version_id: resumeVersionId.value, job_version_ids: selected.value }) })
    if (!response.ok) throw new Error(await readError(response, '批量匹配失败'))
    matchResult.value = await response.json()
    message.value = `已生成 ${matchResult.value?.count ?? 0} 份匹配报告`
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '批量匹配失败'
  } finally {
    matching.value = false
  }
}

async function readError(response: Response, fallback: string) {
  try {
    const body = await response.json()
    return typeof body?.detail?.message === 'string' ? body.detail.message : fallback
  } catch {
    return fallback
  }
}

onMounted(() => { void load() })
</script>

<template>
  <section class="batch">
    <header class="page-head">
      <div>
        <h1>批量匹配</h1>
        <p class="lede">一次粘贴多条 JD 建岗位草稿，再用同一份已确认简历批量生成匹配报告。导入只创建草稿，确认仍需逐条人工完成。</p>
      </div>
    </header>

    <el-alert v-if="error" class="batch-alert" type="error" :closable="false" show-icon :title="error" />
    <el-alert v-if="message" class="batch-alert" type="success" :closable="false" show-icon :title="message" />

    <div class="panels">
      <section class="panel panel-pad form-panel">
        <div class="panelhead">
          <div>
            <h2>1. 批量导入 JD</h2>
            <p>每行一条：<code>岗位标题 | JD 文本</code>。导入结果是岗位草稿，不自动确认。</p>
          </div>
        </div>

        <label class="field">
          <span class="field-label">岗位与 JD</span>
          <el-input v-model="rawJds" type="textarea" :rows="7" placeholder="后端工程师 | 熟悉 Python 与 FastAPI&#10;数据工程师 | SQL / Python / 数仓" />
        </label>

        <div class="row panel-actions">
          <el-button type="primary" :loading="importing" @click="importJds">导入岗位草稿</el-button>
          <span class="muted">格式不完整时整批拒绝，不会导入一半。</span>
        </div>

        <ul v-if="importResult?.created.length" class="result-list">
          <li v-for="item in importResult.created" :key="item.job_id">
            <el-tag size="small" type="success" effect="plain">创建</el-tag>
            <span>{{ item.title }}</span>
          </li>
        </ul>
        <p v-if="importResult?.failed.length" class="error-line" role="alert">
          失败 {{ importResult.failed.length }} 条：{{ importResult.failed.map((x) => x.error).join('、') }}
        </p>
      </section>

      <section class="panel panel-pad form-panel">
        <div class="panelhead">
          <div>
            <h2>2. 批量匹配</h2>
            <p>只有已确认的简历与岗位版本可以参与匹配。</p>
          </div>
        </div>

        <label class="field">
          <span class="field-label">简历版本</span>
          <el-select v-model="resumeVersionId" placeholder="选择已确认简历">
            <el-option v-for="item in confirmedResumes" :key="item.id" :label="`${item.resumeTitle} · V${item.number}`" :value="item.id" />
          </el-select>
          <span v-if="!confirmedResumes.length" class="field-hint">还没有已确认简历；先到「我的简历」确认一个版本。</span>
        </label>

        <label class="field">
          <span class="field-label">岗位版本（最多 10 个）</span>
          <el-select v-model="selected" multiple collapse-tags placeholder="选择已确认岗位">
            <el-option v-for="item in confirmedJobs" :key="item.id" :label="`${item.jobTitle} · V${item.number}`" :value="item.id" />
          </el-select>
          <span v-if="!confirmedJobs.length" class="field-hint">还没有已确认岗位；先在「岗位与匹配」确认岗位要求。</span>
        </label>

        <div class="row panel-actions">
          <el-button type="primary" :loading="matching" :disabled="!resumeVersionId || !selected.length" @click="batchMatch">生成匹配报告</el-button>
          <span v-if="!resumeVersionId || !selected.length" class="muted">先选一份简历和至少一个岗位版本。</span>
        </div>

        <p class="cost-hint">成本：本页批量匹配使用确定性规则，不调用 Dify，预计 0 次 AI 请求。</p>

        <label v-if="matchResult?.matches.length" class="field sort-field">
          <span class="field-label">结果排序</span>
          <el-select v-model="sortMode" size="small">
            <el-option label="输入顺序" value="input" />
            <el-option label="按岗位标题" value="title" />
          </el-select>
        </label>

        <ul v-if="sortedMatches.length" class="result-list">
          <li v-for="item in sortedMatches" :key="item.match_id">
            <el-tag size="small" type="success" effect="plain">匹配</el-tag>
            <span>{{ jobTitleById.get(item.job_version_id) || item.match_id }}</span>
          </li>
        </ul>
        <p v-if="matchResult?.failed.length" class="error-line" role="alert">
          失败 {{ matchResult.failed.length }} 条：{{ matchResult.failed.map((x) => x.error).join('、') }}
        </p>
      </section>
    </div>
  </section>
</template>

<style scoped>
.panels { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
.form-panel { display: grid; gap: 14px; align-content: start; }
.form-panel .panelhead { margin-bottom: 0; }
.form-panel .panelhead p { max-width: 40ch; }
.batch-alert { margin-bottom: 14px; }
.panel-actions { flex-wrap: wrap; gap: 12px; }
.panel-actions .muted,
.cost-hint { font-size: 12px; }
.cost-hint { color: var(--muted); line-height: 1.6; }
code { padding: 1px 4px; border-radius: 3px; background: var(--soft); font-size: 12px; }
.result-list { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; font-size: 13px; }
.result-list li { display: flex; align-items: center; gap: 8px; overflow-wrap: anywhere; }
.error-line { margin: 0; color: #8e302d; font-size: 12px; overflow-wrap: anywhere; }
.sort-field { max-width: 220px; }
/* 禁用按钮仍要读得清；启用条件写在按钮右侧。 */
:deep(.el-button.is-disabled) { color: var(--muted); background: var(--soft); border-color: transparent; }

@media (max-width: 900px) {
  .panels { grid-template-columns: minmax(0, 1fr); }
}
</style>
