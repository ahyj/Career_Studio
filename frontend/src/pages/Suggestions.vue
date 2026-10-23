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
    <header class="page-header"><div><p class="eyebrow">STEP 4 · REVIEW</p><h2>建议审核</h2><p class="intro">先确认发送范围，再逐条决定候选改写。</p></div></header>
    <div v-if="state === 'loading'" class="notice">加载已确认简历...</div>
    <div v-else-if="state === 'error'" class="notice error" role="alert">{{ error }} <button @click="load">重试</button></div>
    <div v-else-if="state === 'empty'" class="empty"><h3>没有可用简历版本</h3><p>先在简历页确认一个版本。</p></div>
    <div v-else class="content">
      <div v-if="error" class="notice error" role="alert"><span>{{ error }}</span> <button @click="error = ''">关闭</button></div>
      <div v-if="notice" class="notice success" role="status" aria-live="polite">{{ notice }}</div>
      <section class="panel setup">
        <div class="section-heading"><div><p class="eyebrow">A0 PREPARATION</p><h3>发送前确认</h3></div><span class="status">默认脱敏</span></div>
        <label>确认版本<select v-model="selectedVersionId" @change="selectVersion"><option v-for="version in confirmedVersions" :key="version.id" :value="version.id">{{ version.resumeTitle }} · V{{ version.number }}</option></select></label>
        <div v-if="selectedVersion" class="item-picker"><label v-for="item in selectedVersion.items.filter((candidate) => candidate.visible)" :key="item.id" class="check"><input v-model="selectedItemIds" type="checkbox" :value="item.id" />{{ item.item_type }} · {{ item.data }}</label></div>
        <label class="check"><input v-model="includeContact" type="checkbox" />我确认需要发送联系方式</label>
        <div class="actions"><button @click="prepare">预览发送范围</button><button class="primary" :disabled="!preparation" @click="startRun">确认并发送</button></div>
        <div v-if="preparation" class="snapshot"><strong>快照 {{ preparation.id.slice(0, 8) }}</strong><span>包含 {{ preparation.scope.included.length }} 条</span><span>排除 {{ preparation.scope.excluded.length }} 条</span><span>排除字段：{{ preparation.scope.omitted_fields.join('、') || '无' }}</span><span>有效至 {{ new Date(preparation.expires_at).toLocaleTimeString() }}</span></div>
      </section>
      <section v-if="run" class="panel run-panel">
        <div class="section-heading"><div><p class="eyebrow">{{ run.workflow_version }}</p><h3>运行账本</h3></div><span class="status" :class="run.status">{{ run.status }}</span></div>
        <div class="metrics"><span>服务：{{ run.deployment }}</span><span>Provider：{{ run.provider }}</span><span v-if="run.model">模型：{{ run.model }}</span><span v-if="run.tokens !== null && run.tokens !== undefined">Token：{{ run.tokens }}</span><span>耗时：{{ run.duration_ms ?? '—' }} ms</span><span>步骤：{{ run.steps.length }}</span><span>建议：{{ run.suggestions.length }}</span><span>阻断：{{ run.suggestions.filter((item) => item.audit_status === 'blocked').length }}</span></div>
        <div class="steps"><span v-for="step in run.steps" :key="`${step.step}-${step.status}`">{{ step.step }} · {{ step.status }}</span></div>
        <div v-if="run.questions?.length" class="questions">
          <strong>待补充问题</strong>
          <ul><li v-for="(question, index) in run.questions" :key="index">{{ question.question }}<span v-if="question.rationale" class="question-rationale">{{ question.rationale }}</span></li></ul>
        </div>
        <p v-if="run.error_code" class="error-text">{{ run.error_code }}</p><button v-if="run.status === 'queued' || run.status === 'running'" @click="cancel">取消运行</button>
      </section>
      <section v-if="run && run.suggestions.length" class="panel review"><div class="section-heading"><div><p class="eyebrow">HUMAN CHECKPOINT</p><h3>逐条决定</h3></div><button class="primary" :disabled="applying || !decidedSuggestions.length" @click="apply">应用已接受建议</button></div>
        <article v-for="suggestion in run.suggestions" :key="suggestion.id" class="suggestion" :class="suggestion.audit_status">
          <div class="suggestion-heading">
            <strong>{{ suggestion.field }} · {{ suggestion.risk }}</strong>
            <div class="heading-meta">
              <span class="type-tag" :class="suggestion.suggestion_type">{{ suggestionTypeLabel(suggestion.suggestion_type) }}</span>
              <span>{{ suggestion.audit_status }}</span>
            </div>
          </div>
          <!-- none 没有候选新文本，只展示原文，避免把旧 after 误读成“建议改成这样”。 -->
          <div v-if="isNoneSuggestion(suggestion.suggestion_type)" class="diff single"><div><small>原文</small><pre>{{ suggestion.before }}</pre></div></div>
          <div v-else class="diff"><div><small>原文</small><pre>{{ suggestion.before }}</pre></div><div><small>{{ suggestion.decision === 'modified' ? '修改后' : '建议' }}</small><pre>{{ suggestion.edited_text || suggestion.after }}</pre></div></div>
          <p>{{ suggestion.rationale }}</p>
          <p v-if="suggestion.evidence_ids.length" class="evidence">依据条目：{{ suggestion.evidence_ids.join('、') }}</p>
          <p v-if="suggestion.audit_report.violations?.length" class="error-text">{{ suggestion.audit_report.violations.map((item) => item.message).join('；') }}</p>
          <template v-if="!suggestion.decision">
            <p v-if="isNoneSuggestion(suggestion.suggestion_type)" class="none-hint">这条建议表示“不建议修改”，没有可接受的改写文本，只能拒绝。</p>
            <label v-if="suggestion.fact_adding && !isNoneSuggestion(suggestion.suggestion_type)" class="fact-confirm"><input v-model="confirmedFacts[suggestion.id]" type="checkbox" />我已核实这条新增事实</label>
            <label v-if="!isNoneSuggestion(suggestion.suggestion_type)" class="edit-label">修改建议<textarea v-model="editedTexts[suggestion.id]" :placeholder="suggestion.after" :disabled="suggestion.audit_status === 'blocked'"></textarea></label>
            <div class="actions">
              <button :disabled="suggestion.audit_status === 'blocked'" @click="decide(suggestion, 'rejected')">拒绝</button>
              <button v-if="!isNoneSuggestion(suggestion.suggestion_type)" :disabled="suggestion.audit_status === 'blocked' || (suggestion.fact_adding && !confirmedFacts[suggestion.id])" @click="decide(suggestion, 'modified')">保存修改</button>
              <button v-if="!isNoneSuggestion(suggestion.suggestion_type)" class="primary" :disabled="suggestion.audit_status === 'blocked' || (suggestion.fact_adding && !confirmedFacts[suggestion.id])" @click="decide(suggestion, 'accepted')">接受</button>
            </div>
          </template>
          <span v-else class="decision">已{{ suggestion.decision === 'accepted' ? '接受' : suggestion.decision === 'modified' ? '修改' : '拒绝' }}</span>
        </article>
      </section>
    </div>
  </section>
</template>

<style scoped>
.suggestions-page{max-width:1000px;margin:0 auto}.page-header,.section-heading,.actions,.metrics,.snapshot,.steps{display:flex;align-items:center;justify-content:space-between;gap:16px}.page-header{margin-bottom:28px}.eyebrow{margin:0 0 6px;color:#28664f;font-size:11px;letter-spacing:.12em}.suggestions-page h2{margin:0;font-size:30px}.intro{margin:8px 0;color:#6b7c71}.content{display:grid;gap:16px}.panel,.empty,.notice{background:#fff;border:1px solid #d8e0da;border-radius:8px;padding:24px}.section-heading{align-items:flex-start}.section-heading h3{margin:0}.status{padding:4px 8px;border-radius:4px;background:#edf1ee;color:#52645a;font-size:12px}.status.queued{background:#fff5d9;color:#7d5c00}.status.running{background:#e8effa;color:#315e9a}.status.succeeded{background:#e4f2e8;color:#28664f}.status.failed,.status.cancelled{background:#fde9e7;color:#8e302d}.setup label{display:grid;gap:7px;margin-top:16px;color:#52645a;font-size:13px}.setup select{padding:10px;border:1px solid #bdc9c0;border-radius:4px;background:#fff;font:inherit}.item-picker{display:grid;gap:8px;padding:14px;margin-top:16px;background:#f4f7f3}.check{display:flex!important;grid-template-columns:none!important;align-items:center;gap:8px!important;margin:0!important}.check input{width:auto}.actions{justify-content:flex-end;margin-top:20px}.actions button,button{padding:9px 14px;border:1px solid #bdc9c0;border-radius:4px;background:#fff;color:#26332d;cursor:pointer;font:inherit}.actions .primary,.primary{border-color:#28664f;background:#28664f;color:#fff}.actions button:disabled,button:disabled{opacity:.48;cursor:not-allowed}.snapshot{justify-content:flex-start;flex-wrap:wrap;margin-top:18px;padding:12px;background:#f4f7f3;color:#52645a;font-size:12px}.metrics{justify-content:flex-start;flex-wrap:wrap;padding:12px;background:#f4f7f3;color:#52645a;font-size:13px}.steps{justify-content:flex-start;flex-wrap:wrap;margin-top:12px}.steps span{padding:5px 8px;border-left:3px solid #28664f;background:#f4f7f3;font-size:12px}.suggestion{margin-top:12px;padding:16px;border-left:4px solid #28664f;background:#f8faf8}.suggestion.blocked{border-left-color:#b6433f;background:#fff7f6}.suggestion-heading{display:flex;justify-content:space-between;gap:12px}.suggestion-heading span{font-size:12px;color:#8e302d}.diff{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}.diff>div{padding:10px;background:#fff;border:1px solid #d8e0da}.diff small{color:#75847b}.diff pre{white-space:pre-wrap;margin:8px 0 0;font:inherit;color:#26332d}.suggestion p{color:#52645a}.error,.error-text{color:#8e302d}.decision{display:inline-block;padding:6px 10px;color:#28664f;background:#e4f2e8;font-size:12px}@media(max-width:650px){.panel{padding:16px}.diff{grid-template-columns:1fr}.page-header{align-items:flex-start}.suggestions-page h2{font-size:25px}}
.edit-label{display:grid;gap:7px;margin-top:12px;color:#52645a;font-size:13px}.edit-label textarea{min-height:90px;padding:10px;border:1px solid #bdc9c0;border-radius:4px;font:inherit;resize:vertical}.fact-confirm{display:flex;align-items:center;gap:8px;margin-top:12px;color:#26332d;font-size:13px}.evidence{overflow-wrap:anywhere;font-size:12px}
.heading-meta{display:flex;align-items:center;gap:8px}
.suggestion-heading .type-tag{padding:2px 8px;border-radius:999px;background:#e8effa;color:#315e9a;font-size:12px}
.suggestion-heading .type-tag.none{background:#fdf1e2;color:#8a5312}
.diff.single{grid-template-columns:1fr}
.suggestion .none-hint{margin-top:12px;padding:8px 10px;border-left:3px solid #b98a3f;background:#fdf7ec;color:#7a5a1f;font-size:13px}
.questions{margin-top:16px;padding:12px;background:#f4f7f3;color:#52645a;font-size:13px}
.questions ul{margin:8px 0 0;padding-left:20px}
.question-rationale{display:block;margin-top:2px;color:#75847b;font-size:12px}
.notice.success{background:#e4f2e8;border-color:#b9d8c4;color:#28664f}
.content>.notice{padding:12px 16px}
</style>
