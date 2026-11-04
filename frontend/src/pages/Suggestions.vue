<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { explainAiError, isNoneSuggestion, suggestionTypeLabel, type SuggestionType } from './suggestionType'

/** 建议审核页只展示快照元数据和候选结果；人工决定后才允许生成新草稿。 */
type Item = { id: string; type: string; data: Record<string, unknown> }
type Preparation = { id: string; scope: { included: Item[]; excluded: string[]; omitted_fields: string[]; redacted_fields?: string[] }; workflow_version: string; expires_at: string; confirmed_at: string | null }
// suggestion_type 对旧运行记录可能缺失，因此按可选处理，展示时由 suggestionTypeLabel 兜底。
type Suggestion = { id: string; item_id: string; field: string; suggestion_type?: SuggestionType; before: string; after: string; rationale: string; evidence_ids: string[]; risk: string; fact_adding: boolean; audit_status: string; audit_report: { violations?: Array<{ message: string }> }; decision?: string; edited_text?: string | null; applied_version_id?: string }
// questions.rationale 在 P1-6 后变为可选；有则渲染，无则省略。
type Run = { id: string; status: string; provider: string; deployment: string; workflow_version: string; model?: string | null; prompt_set_version?: string | null; input_hash?: string | null; tokens?: number | null; engine_run_id?: string | null; duration_ms: number | null; error_code: string | null; questions: Array<{ question: string; rationale?: string | null }>; no_suggestion: Array<{ reason: string }>; steps: Array<{ step: string; status: string; duration_ms: number | null; error_code: string | null }>; suggestions: Suggestion[] }
type Resume = { id: string; title: string; versions: Array<{ id: string; number: number; status: string; items: Array<{ id: string; item_type: string; data: Record<string, unknown>; visible: boolean }> }> }

const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
// 应用成功后只提示“已生成新草稿”；与 error 分开，避免成功提示被当成红色错误。
const notice = ref('')
const resumes = ref<Resume[]>([])
const selectedVersionId = ref('')
const selectedItemIds = ref<string[]>([])
const includeContact = ref(false)
const preparation = ref<Preparation | null>(null)
const run = ref<Run | null>(null)
const applying = ref(false)
const polling = ref<number | null>(null)
const editedTexts = ref<Record<string, string>>({})
const confirmedFacts = ref<Record<string, boolean>>({})

const confirmedVersions = computed(() => resumes.value.flatMap((resume) => resume.versions.filter((version) => version.status === 'confirmed').map((version) => ({ ...version, resumeTitle: resume.title }))))
const selectedVersion = computed(() => confirmedVersions.value.find((version) => version.id === selectedVersionId.value))
const pendingSuggestions = computed(() => run.value?.suggestions.filter((suggestion) => !suggestion.decision && suggestion.audit_status !== 'blocked') || [])
const decidedSuggestions = computed(() => run.value?.suggestions.filter((suggestion) => suggestion.decision === 'accepted' || suggestion.decision === 'modified') || [])

/**
 * 右侧“本轮摘要”的计数全部由已有 run 数据推导，不新增请求；
 * 已决定包含拒绝，和“会写进新草稿”的 decidedSuggestions 不是同一口径，故分开算。
 */
const totalSuggestions = computed(() => run.value?.suggestions.length ?? 0)
const decidedCount = computed(() => run.value?.suggestions.filter((suggestion) => Boolean(suggestion.decision)).length ?? 0)
const blockedCount = computed(() => run.value?.suggestions.filter((suggestion) => suggestion.audit_status === 'blocked').length ?? 0)
const factAddingCount = computed(() => run.value?.suggestions.filter((suggestion) => suggestion.fact_adding).length ?? 0)
const undecidedCount = computed(() => totalSuggestions.value - decidedCount.value)

// 发送前确认的条目摘要：只显示人能核对的字段，不把整段 JSON/照片 data URL 倒进页面。
// 勾选仍按 item.id 提交，摘要只是展示，不改变发送范围。
const ITEM_LABELS: Record<string, string> = {
  basics: '基础信息',
  summary: '个人简介',
  experience: '工作经历',
  project: '项目经历',
  education: '教育经历',
  skill: '技能',
  skills: '专业技能',
  honor: '荣誉证书',
  layout: '版式设置',
}
function itemSummary(item: Item) {
  const data = item.data || {}
  const pick = (keys: string[]) => keys.map((key) => data[key]).filter((value): value is string => typeof value === 'string' && value.trim().length > 0).join(' · ')
  switch (item.item_type) {
    case 'basics': return pick(['name', 'title', 'city'])
    case 'summary': return String(data.text || data.content || '').slice(0, 60)
    case 'experience': return pick(['title', 'organization', 'period'])
    case 'project': return pick(['name', 'period'])
    case 'education': return pick(['school', 'degree'])
    case 'skill':
    case 'skills': return Array.isArray(data.skills) ? data.skills.join('、') : String(data.text || data.name || '')
    case 'honor': return pick(['title', 'period'])
    case 'layout': return Array.isArray(data.section_order) ? data.section_order.join('、') : ''
    default: return ''
  }
}
function itemLabel(item: Item) {
  return ITEM_LABELS[item.item_type] || item.item_type
}


// 审计与运行状态的中文口径：未知值原样显示，避免把“未运行”写成“通过”。
const AUDIT_TEXT: Record<string, string> = { passed: '事实检查通过', warning: '事实检查有提醒', blocked: '事实检查阻断' }
const RUN_TEXT: Record<string, string> = { queued: '排队中', running: '进行中', succeeded: '已完成', failed: '失败', cancelled: '已取消' }
function auditText(status: string) {
  return AUDIT_TEXT[status] || status
}
function runText(status: string) {
  return RUN_TEXT[status] || status
}
function runTone(status: string) {
  return status === 'succeeded' ? 'ok' : status === 'queued' || status === 'running' ? 'info' : 'warn'
}
function auditTone(status: string) {
  return status === 'blocked' ? 'warn' : status === 'passed' ? 'ok' : 'info'
}

// 统一读取后端 detail.message/detail.code，并翻成中文；未知码原样展示，方便排查。
function message(response: Response, fallback: string) { return response.json().then((body) => explainAiError(body?.detail?.message || body?.detail?.code || fallback)).catch(() => fallback) }

async function load() {
  state.value = 'loading'
  try {
    const response = await fetch('/api/resumes')
    if (!response.ok) throw new Error(await message(response, '简历加载失败'))
    resumes.value = await response.json()
    state.value = confirmedVersions.value.length ? 'success' : 'empty'
    selectedVersionId.value = confirmedVersions.value[0]?.id || ''
    selectedItemIds.value = selectedVersion.value?.items.filter((item) => item.visible).map((item) => item.id) || []
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '简历加载失败'
  }
}

function selectVersion() { selectedItemIds.value = selectedVersion.value?.items.filter((item) => item.visible).map((item) => item.id) || []; preparation.value = null; run.value = null }

async function prepare() {
  if (!selectedVersion.value || !selectedItemIds.value.length) return
  error.value = ''
  notice.value = ''
  const response = await fetch(`/api/ai/preparations?version_id=${selectedVersion.value.id}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ item_ids: selectedItemIds.value, confirmed: false, include_contact: includeContact.value }) })
  if (!response.ok) { error.value = await message(response, '快照创建失败'); return }
  preparation.value = await response.json()
}

async function startRun() {
  if (!preparation.value || !selectedVersion.value) return
  error.value = ''
  notice.value = ''
  const confirmResponse = await fetch(`/api/ai/preparations?version_id=${selectedVersion.value.id}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ item_ids: selectedItemIds.value, confirmed: true, include_contact: includeContact.value }) })
  if (!confirmResponse.ok) { error.value = await message(confirmResponse, '发送确认失败'); return }
  preparation.value = await confirmResponse.json()
  const response = await fetch('/api/ai/runs', { method: 'POST', headers: { 'content-type': 'application/json', 'Idempotency-Key': `suggest-${preparation.value.id}` }, body: JSON.stringify({ preparation_id: preparation.value.id }) })
  if (!response.ok) { error.value = await message(response, 'AI 任务创建失败'); return }
  run.value = await response.json()
  poll()
}

function poll() {
  if (polling.value !== null) window.clearTimeout(polling.value)
  const tick = async () => {
    if (!run.value) return
    const response = await fetch(`/api/ai/runs/${run.value.id}`)
    if (response.ok) run.value = await response.json()
    if (run.value.status === 'queued' || run.value.status === 'running') polling.value = window.setTimeout(tick, 1000)
  }
  void tick()
}

async function cancel() { if (!run.value) return; await fetch(`/api/ai/runs/${run.value.id}/cancel`, { method: 'POST' }); const response = await fetch(`/api/ai/runs/${run.value.id}`); if (response.ok) run.value = await response.json() }
// 新增事实只提交用户显式勾选的确认，避免界面替用户背书。
async function decide(suggestion: Suggestion, decision: 'accepted' | 'modified' | 'rejected') {
  error.value = ''
  notice.value = ''
  const response = await fetch(`/api/ai/suggestions/${suggestion.id}/decision`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      decision,
      edited_text: decision === 'modified' ? editedTexts.value[suggestion.id] : undefined,
      fact_confirmed: suggestion.fact_adding && confirmedFacts.value[suggestion.id] === true,
    }),
  })
  if (!response.ok) { error.value = await message(response, '决定保存失败'); return }
  suggestion.decision = decision
  suggestion.edited_text = decision === 'modified' ? editedTexts.value[suggestion.id] : null
}
async function apply() { if (!run.value || !selectedVersion.value || !decidedSuggestions.value.length) return; applying.value = true; error.value = ''; notice.value = ''; const response = await fetch('/api/ai/apply', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ version_id: selectedVersion.value.id, suggestion_ids: decidedSuggestions.value.map((item) => item.id) }) }); applying.value = false; if (!response.ok) { error.value = await message(response, '应用建议失败'); return }; const draft = await response.json(); notice.value = `已生成新草稿 V${draft.number}` }

onMounted(load)
</script>

<template>
  <section class="suggestions-page">
    <header class="page-head">
      <div>
        <h1>建议审核</h1>
        <p class="lede">先确认发送范围，再逐条核对候选改写：改了什么、有没有依据、是否接受。AI 只给候选，确认权在你。</p>
      </div>
    </header>

    <p v-if="state === 'loading'" class="notice" role="status">正在加载已确认简历…</p>
    <div v-else-if="state === 'error'" class="notice error" role="alert">
      {{ error }}
      <button class="link" @click="load">重试</button>
    </div>
    <div v-else-if="state === 'empty'" class="empty panel">
      <h2>没有可审核的简历版本</h2>
      <p>先在「我的简历」确认一个版本，再回来生成候选建议。</p>
    </div>

    <div v-else class="suggest-layout">
      <div class="suggest-main">
        <div v-if="error" class="notice error" role="alert">
          <span>{{ error }}</span>
          <button class="link" @click="error = ''">关闭</button>
        </div>
        <p v-if="notice" class="notice ok" role="status" aria-live="polite">{{ notice }}</p>

        <section class="panel panel-pad setup">
          <div class="panelhead">
            <div>
              <h2>发送前确认</h2>
              <p>只有勾选的条目会进入 A0 快照；联系方式默认不发送。</p>
            </div>
            <span class="pill">默认脱敏</span>
          </div>

          <label class="field">
            <span class="field-label">确认版本</span>
            <select v-model="selectedVersionId" @change="selectVersion">
              <option v-for="version in confirmedVersions" :key="version.id" :value="version.id">{{ version.resumeTitle }} · V{{ version.number }}</option>
            </select>
          </label>

          <div v-if="selectedVersion" class="item-picker" aria-label="发送条目">
            <label v-for="item in selectedVersion.items.filter((candidate) => candidate.visible)" :key="item.id" class="check">
              <input v-model="selectedItemIds" type="checkbox" :value="item.id" />
              <span>{{ itemLabel(item) }}<template v-if="itemSummary(item)"> · {{ itemSummary(item) }}</template></span>
            </label>
          </div>

          <label class="check contact-check">
            <input v-model="includeContact" type="checkbox" />
            <span>我确认这次需要发送联系方式</span>
          </label>

          <div class="row setup-actions">
            <button class="btn" @click="prepare">预览发送范围</button>
            <button class="btn primary" :disabled="!preparation" @click="startRun">确认并发送</button>
            <span v-if="!preparation" class="muted">先预览发送范围，确认无误后再发送。</span>
          </div>

          <dl v-if="preparation" class="snapshot">
            <div><dt>快照</dt><dd>{{ preparation.id.slice(0, 8) }}</dd></div>
            <div><dt>包含条目</dt><dd class="num">{{ preparation.scope.included.length }}</dd></div>
            <div><dt>排除条目</dt><dd class="num">{{ preparation.scope.excluded.length }}</dd></div>
            <div><dt>排除字段</dt><dd>{{ preparation.scope.omitted_fields.join('、') || '无' }}</dd></div>
            <div><dt>有效期至</dt><dd>{{ new Date(preparation.expires_at).toLocaleTimeString() }}</dd></div>
          </dl>
        </section>

        <section v-if="run" class="panel panel-pad run-panel">
          <div class="panelhead">
            <div>
              <h2>运行账本</h2>
              <p>{{ run.workflow_version }} · {{ run.deployment }} · {{ run.provider }}</p>
            </div>
            <span class="pill" :class="runTone(run.status)">{{ runText(run.status) }}</span>
          </div>

          <dl class="ledger">
            <div><dt>模型</dt><dd>{{ run.model || '未标注' }}</dd></div>
            <div><dt>Token</dt><dd class="num">{{ run.tokens ?? '—' }}</dd></div>
            <div><dt>耗时</dt><dd class="num">{{ run.duration_ms ?? '—' }} ms</dd></div>
            <div><dt>步骤</dt><dd class="num">{{ run.steps.length }}</dd></div>
            <div><dt>候选建议</dt><dd class="num">{{ run.suggestions.length }}</dd></div>
            <div><dt>事实检查阻断</dt><dd class="num">{{ blockedCount }}</dd></div>
          </dl>

          <ul class="steps">
            <li v-for="step in run.steps" :key="`${step.step}-${step.status}`">
              <span>{{ step.step }}</span>
              <span class="muted">{{ step.status }}</span>
            </li>
          </ul>

          <div v-if="run.questions?.length" class="questions">
            <h3>待补充问题</h3>
            <ul>
              <li v-for="(question, index) in run.questions" :key="index">
                {{ question.question }}
                <span v-if="question.rationale" class="muted question-rationale">{{ question.rationale }}</span>
              </li>
            </ul>
          </div>

          <p v-if="run.error_code" class="error-text" role="alert">{{ run.error_code }}</p>
          <button v-if="run.status === 'queued' || run.status === 'running'" class="btn" @click="cancel">取消运行</button>
        </section>

        <section v-if="run && run.suggestions.length" class="panel panel-pad review">
          <div class="panelhead">
            <div>
              <h2>逐条决定</h2>
              <p>接受或拒绝只记录当前决定；只有接受/修改的条目会写入新草稿。</p>
            </div>
            <div class="apply-group">
              <button class="btn primary" :disabled="applying || !decidedSuggestions.length" @click="apply">{{ applying ? '生成中…' : '生成新草稿' }}</button>
            </div>
          </div>
          <p class="muted apply-hint">
            已接受或修改 {{ decidedSuggestions.length }} 条；还没有时可先决定至少一条。生成的新草稿不会覆盖已确认版本。
          </p>

          <article v-for="suggestion in run.suggestions" :key="suggestion.id" class="suggestion" :class="suggestion.audit_status">
            <div class="suggestion-heading">
              <div class="suggestion-title">
                <h3>{{ suggestion.field }}</h3>
                <p class="muted">风险等级：{{ suggestion.risk }}</p>
              </div>
              <div class="heading-meta">
                <span class="pill" :class="suggestion.suggestion_type === 'none' ? 'warn' : 'info'">{{ suggestionTypeLabel(suggestion.suggestion_type) }}</span>
                <span class="pill" :class="auditTone(suggestion.audit_status)">{{ auditText(suggestion.audit_status) }}</span>
              </div>
            </div>

            <!-- none 没有候选新文本，只展示原文，避免把旧 after 误读成“建议改成这样”。 -->
            <div v-if="isNoneSuggestion(suggestion.suggestion_type)" class="diff single">
              <div>
                <small class="diff-label">原文</small>
                <pre>{{ suggestion.before }}</pre>
              </div>
            </div>
            <div v-else class="diff">
              <div>
                <small class="diff-label">原文</small>
                <pre>{{ suggestion.before }}</pre>
              </div>
              <div class="after">
                <small class="diff-label">{{ suggestion.decision === 'modified' ? '修改后' : '建议' }}</small>
                <pre>{{ suggestion.edited_text || suggestion.after }}</pre>
              </div>
            </div>

            <p class="rationale">{{ suggestion.rationale }}</p>
            <p v-if="suggestion.evidence_ids.length" class="muted evidence">依据条目：{{ suggestion.evidence_ids.join('、') }}</p>
            <p v-if="suggestion.audit_report.violations?.length" class="error-text" role="alert">{{ suggestion.audit_report.violations.map((item) => item.message).join('；') }}</p>

            <template v-if="!suggestion.decision">
              <p v-if="isNoneSuggestion(suggestion.suggestion_type)" class="none-hint">这条建议表示“不建议修改”，没有可接受的改写文本，只能拒绝。</p>
              <label v-if="suggestion.fact_adding && !isNoneSuggestion(suggestion.suggestion_type)" class="check fact-confirm">
                <input v-model="confirmedFacts[suggestion.id]" type="checkbox" />
                <span>我已核实这条新增事实（新增事实必须单独确认）</span>
              </label>
              <label v-if="!isNoneSuggestion(suggestion.suggestion_type)" class="field edit-label">
                <span class="field-label">修改候选（可留空）</span>
                <textarea v-model="editedTexts[suggestion.id]" :placeholder="suggestion.after" :disabled="suggestion.audit_status === 'blocked'" />
              </label>
              <div class="row decision-actions">
                <button class="btn" :disabled="suggestion.audit_status === 'blocked'" @click="decide(suggestion, 'rejected')">拒绝</button>
                <button v-if="!isNoneSuggestion(suggestion.suggestion_type)" class="btn" :disabled="suggestion.audit_status === 'blocked' || (suggestion.fact_adding && !confirmedFacts[suggestion.id])" @click="decide(suggestion, 'modified')">保存修改</button>
                <button v-if="!isNoneSuggestion(suggestion.suggestion_type)" class="btn primary" :disabled="suggestion.audit_status === 'blocked' || (suggestion.fact_adding && !confirmedFacts[suggestion.id])" @click="decide(suggestion, 'accepted')">接受</button>
                <span v-if="suggestion.audit_status === 'blocked'" class="muted decision-hint">事实检查阻断：只能拒绝。</span>
                <span v-else-if="suggestion.fact_adding && !confirmedFacts[suggestion.id]" class="muted decision-hint">勾选“我已核实这条新增事实”后才能接受或保存修改。</span>
              </div>
            </template>
            <span v-else class="pill">{{ suggestion.decision === 'accepted' ? '已接受' : suggestion.decision === 'modified' ? '已修改' : '已拒绝' }}</span>
          </article>
        </section>
      </div>

      <aside class="suggest-side" aria-label="本轮审核摘要">
        <section class="panel panel-pad summary-panel">
          <h2>本轮摘要</h2>
          <dl class="summary-list">
            <div><dt>已决定</dt><dd class="num">{{ decidedCount }} / {{ totalSuggestions }}</dd></div>
            <div><dt>待决定</dt><dd class="num">{{ undecidedCount }}</dd></div>
            <div><dt>会写入草稿</dt><dd class="num">{{ decidedSuggestions.length }}</dd></div>
            <div><dt>事实检查阻断</dt><dd class="num">{{ blockedCount }}</dd></div>
            <div><dt>新增事实</dt><dd class="num">{{ factAddingCount }}</dd></div>
            <div><dt>来源版本</dt><dd>{{ selectedVersion ? `${selectedVersion.resumeTitle} · V${selectedVersion.number}` : '尚未选择' }}</dd></div>
            <div><dt>运行状态</dt><dd>{{ run ? runText(run.status) : '尚未发送' }}</dd></div>
          </dl>
          <p class="note">接受与拒绝只是记录决定；应用永远只创建新草稿，已确认版本保持不变。审计状态来自后端审计工作流，未运行时不显示通过。</p>
        </section>
      </aside>
    </div>
  </section>
</template>

<style scoped>
/* 主列建议 + 右侧 280px 摘要；≤900px 上下堆叠，摘要不强行拉满（规范 §5.5）。 */
.suggest-layout { display: grid; grid-template-columns: minmax(0, 1fr) 280px; gap: 20px; align-items: start; }
.suggest-main { display: grid; gap: 20px; min-width: 0; }
.suggest-side { display: grid; gap: 16px; }

select,
textarea {
  width: 100%;
  min-height: 36px;
  padding: 7px 10px;
  border: 1px solid var(--control-line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
}
textarea { min-height: 90px; resize: vertical; }

.check { display: flex; align-items: flex-start; gap: 8px; font-size: 13px; }
.check input { width: auto; min-height: 0; margin-top: 3px; }

.item-picker { display: grid; gap: 8px; margin: 14px 0; padding: 14px; border-radius: var(--radius-sm); background: var(--soft); }
.item-picker .check span { overflow-wrap: anywhere; }
.contact-check { margin-top: 4px; }
.setup-actions { margin-top: 18px; flex-wrap: wrap; }
.setup-actions .muted { font-size: 12px; }

/* 快照/账本：定义列表做两列对齐，比一排 span 更好读。 */
.snapshot,
.ledger { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px 20px; margin: 18px 0 0; padding: 14px 16px; border-radius: var(--radius-sm); background: var(--soft); }
.snapshot div,
.ledger div { display: grid; gap: 2px; }
.snapshot dt,
.ledger dt { color: var(--muted); font-size: 12px; }
.snapshot dd,
.ledger dd { margin: 0; font-size: 13px; overflow-wrap: anywhere; }

.steps { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 0; padding: 0; list-style: none; }
.steps li { display: flex; gap: 6px; padding: 4px 9px; border-radius: var(--radius-pill); background: var(--ground); font-size: 12px; }
.questions { margin-top: 16px; }
.questions h3 { margin-bottom: 6px; }
.questions ul { margin: 0; padding-left: 18px; font-size: 13px; }
.question-rationale { display: block; font-size: 12px; }
.error-text { margin-top: 10px; color: #8e302d; font-size: 13px; }

/* 建议卡：原文/候选并排，候选极浅蓝底。 */
.apply-group { display: flex; align-items: center; gap: 10px; }
.apply-hint { margin-bottom: 16px; font-size: 12px; }
.suggestion { padding: 18px 0; border-top: 1px solid var(--line); }
.suggestion:first-of-type { border-top: 1px solid var(--line); }
.suggestion-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.suggestion-title h3 { margin-bottom: 2px; }
.suggestion-title p { font-size: 12px; }
.heading-meta { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
.diff { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 16px 0 12px; }
.diff.single { grid-template-columns: minmax(0, 1fr); }
.diff > div { padding: 14px 16px; border-radius: var(--radius-sm); background: var(--ground); }
.diff > div.after { background: var(--state-info-bg); }
.diff-label { color: var(--muted); font-size: 12px; }
.diff pre { margin: 8px 0 0; font: inherit; font-size: 13px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.rationale { margin-top: 4px; font-size: 13px; }
.evidence { overflow-wrap: anywhere; font-size: 12px; }
.fact-confirm { margin-top: 12px; }
.edit-label { margin-top: 12px; }
.decision-actions { margin-top: 12px; flex-wrap: wrap; }
.decision-hint { font-size: 12px; }
.none-hint { margin-top: 12px; padding: 8px 12px; border-radius: var(--radius-sm); background: var(--state-warn-bg); color: var(--warn); font-size: 13px; }

/* 右侧摘要：始终贴顶，不跟着列表拉伸。 */
.summary-panel h2 { margin-bottom: 14px; }
.summary-list { display: grid; gap: 10px; margin: 0; }
.summary-list div { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.summary-list dt { color: var(--muted); font-size: 12px; }
.summary-list dd { margin: 0; font-size: 13px; text-align: right; overflow-wrap: anywhere; }
.summary-panel .note { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line); font-size: 12px; line-height: 1.6; }

/* 页面内提示（保留 .notice 类名）。 */
.notice { padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); font-size: 13px; }
.notice.error { border-color: #e8c9c5; background: #fdf1f0; color: #8e302d; }
.notice.ok { background: var(--state-ok-bg); border-color: transparent; color: var(--positive); }
.notice .link { margin-left: 8px; color: inherit; text-decoration: underline; text-underline-offset: 3px; }

@media (max-width: 900px) {
  .suggest-layout { grid-template-columns: minmax(0, 1fr); }
  .suggest-side { max-width: 420px; }
}

@media (max-width: 680px) {
  .diff { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .suggestion-heading { flex-direction: column; }
  .heading-meta { justify-content: flex-start; }
  .panelhead { flex-wrap: wrap; }
  .suggest-side { max-width: none; }
  .suggest-layout .panel-pad { padding: 18px 16px; }
}
</style>
