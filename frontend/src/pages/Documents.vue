<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElEmpty, ElOption, ElSelect, ElSkeleton, ElSkeletonItem, ElTag } from 'element-plus'

/** 文档工作室：选择确认版本 + 模板，预览即 PDF，生成后进入不可变历史。 */
type ResumeVersion = { id: string; number: number; status: string; title: string }
type Resume = { id: string; title: string; versions: ResumeVersion[] }
type TemplateOption = { template_id: string; name: string; description: string; version_id: string; number: number; layout: string }
type DocumentRow = { id: string; resume_version_id: string; template_version_id: string; status: string; page_count: number | null; created_at: string; ready_at: string | null }

const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const notice = ref('')
const resumes = ref<Resume[]>([])
const templates = ref<TemplateOption[]>([])
const documents = ref<DocumentRow[]>([])
const versionId = ref('')
const templateVersionId = ref('')
const previewUrl = ref('')
const previewPages = ref(0)
const previewLoading = ref(false)
const previewError = ref('')
const generating = ref(false)
const fontSize = ref('10.5')
const fontFamily = ref('Microsoft YaHei')
const lineHeight = ref('1.55')
let disposed = false

const confirmedVersions = computed(() =>
  resumes.value.flatMap((resume) =>
    resume.versions
      .filter((version) => version.status === 'confirmed')
      .map((version) => ({ ...version, resumeTitle: resume.title })),
  ),
)
const selectedTemplate = computed(() => templates.value.find((item) => item.version_id === templateVersionId.value))
const canPreview = computed(() => Boolean(versionId.value && templateVersionId.value))
const canGenerate = computed(() => canPreview.value && !generating.value)

async function message(response: Response, fallback: string) {
  try {
    const body = await response.json()
    return typeof body?.detail?.message === 'string' ? body.detail.message : fallback
  } catch {
    return fallback
  }
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function loadPreview() {
  if (!canPreview.value) return
  previewLoading.value = true
  previewError.value = ''
  try {
    const response = await fetch(
      `/api/resume-versions/${versionId.value}/preview.pdf?template_version_id=${encodeURIComponent(templateVersionId.value)}`,
    )
    if (!response.ok) throw new Error(await message(response, '预览生成失败，请检查后端渲染服务'))
    // 预览直接指向同源 API（Content-Disposition: inline），比 blob URL 更稳：
    // 浏览器内置 PDF 阅读器对 blob iframe 的加载在部分环境下会空白。
    previewPages.value = Number(response.headers.get('x-page-count') || 0)
    await response.body?.cancel()
    previewUrl.value = `/api/resume-versions/${versionId.value}/preview.pdf?template_version_id=${encodeURIComponent(templateVersionId.value)}&font_size=${fontSize.value}&font_family=${encodeURIComponent(fontFamily.value)}&line_height=${lineHeight.value}&t=${Date.now()}#navpanes=0&view=FitH`
  } catch (cause) {
    previewUrl.value = ''
    previewError.value = cause instanceof Error ? cause.message : '预览生成失败'
  } finally {
    previewLoading.value = false
  }
}

async function loadDocuments() {
  const response = await fetch('/api/documents')
  if (!response.ok) throw new Error(await message(response, '历史记录加载失败'))
  documents.value = await response.json()
}

async function load() {
  state.value = 'loading'
  error.value = ''
  try {
    const [resumeResponse, templateResponse, documentResponse] = await Promise.all([
      fetch('/api/resumes'),
      fetch('/api/templates'),
      fetch('/api/documents'),
    ])
    if (!resumeResponse.ok || !templateResponse.ok || !documentResponse.ok) throw new Error('文档工作室加载失败，请检查网络后重试')
    resumes.value = await resumeResponse.json()
    templates.value = await templateResponse.json()
    documents.value = await documentResponse.json()
    versionId.value = confirmedVersions.value[0]?.id || ''
    templateVersionId.value = templates.value[0]?.version_id || ''
    if (!confirmedVersions.value.length || !templates.value.length) {
      state.value = 'empty'
      return
    }
    state.value = 'success'
    await loadPreview()
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '文档工作室加载失败'
  }
}

async function generate() {
  if (!canGenerate.value) return
  generating.value = true
  notice.value = ''
  error.value = ''
  try {
    const response = await fetch(`/api/resume-versions/${versionId.value}/documents`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ template_version_id: templateVersionId.value, options: { font_size: Number(fontSize.value), font_family: fontFamily.value, line_height: Number(lineHeight.value) } }),
    })
    if (!response.ok) throw new Error(await message(response, '提交渲染失败，请稍后重试'))
    const created: DocumentRow = await response.json()
    documents.value = [created, ...documents.value.filter((item) => item.id !== created.id)]

    // 渲染是异步任务：每 1.2s 查一次，最多约 45s；超时交给用户重试，不无限轮询。
    for (let attempt = 0; attempt < 38; attempt += 1) {
      await sleep(1200)
      if (disposed) return
      const detailResponse = await fetch(`/api/documents/${created.id}`)
      if (!detailResponse.ok) throw new Error(await message(detailResponse, '渲染状态查询失败'))
      const detail: DocumentRow = await detailResponse.json()
      documents.value = documents.value.map((item) => (item.id === detail.id ? detail : item))
      if (detail.status === 'ready') {
        notice.value = detail.page_count && detail.page_count > 2
          ? `PDF 已生成，共 ${detail.page_count} 页；超过 2 页，建议精简后重新生成`
          : `PDF 已生成，共 ${detail.page_count ?? 1} 页`
        await loadDocuments()
        return
      }
      if (detail.status === 'failed') throw new Error('渲染失败，请检查模板或稍后重试')
    }
    throw new Error('渲染超时，请稍后在历史记录中查看或重试')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '生成 PDF 失败'
  } finally {
    generating.value = false
  }
}

function download(document: DocumentRow) {
  if (document.status !== 'ready') return
  const link = window.document.createElement('a')
  link.href = `/api/documents/${document.id}/pdf`
  link.download = ''
  link.click()
}

function statusType(status: string) {
  if (status === 'ready') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'rendering') return 'warning'
  return 'info'
}

function statusLabel(status: string) {
  return { queued: '排队中', rendering: '渲染中', ready: '已生成', failed: '失败' }[status] || status
}

function formatTime(value: string | null) {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

onMounted(load)
onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <section class="doc-studio">
    <header class="page-head">
      <div>
        <p class="kicker">文档工作室</p>
        <h1>把确认版简历，排成一份能直接投递的 PDF</h1>
        <p class="lede">模板决定版式，预览就是最终 PDF；生成后进入不可变历史，投递只会引用它。</p>
      </div>
      <el-tag v-if="confirmedVersions.length" effect="plain" round>{{ confirmedVersions.length }} 个确认版本</el-tag>
    </header>

    <el-skeleton v-if="state === 'loading'" :rows="6" animated />

    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>

    <el-empty v-else-if="state === 'empty'" description="还没有可导出的确认版本；先到“简历”页确认一个版本。">
      <el-button type="primary" @click="$router.push('/resumes')">去简历页</el-button>
    </el-empty>

    <template v-else>
      <div class="studio-grid">
        <aside class="controls">
          <div class="control-block">
            <label class="control-label" for="doc-version">简历版本</label>
            <el-select id="doc-version" v-model="versionId" placeholder="选择已确认版本" @change="loadPreview">
              <el-option
                v-for="version in confirmedVersions"
                :key="version.id"
                :label="`${version.resumeTitle} · 版本 ${version.number}`"
                :value="version.id"
              />
            </el-select>
          </div>

          <div class="control-block">
            <span class="control-label">模板</span>
            <div class="template-list">
              <button
                v-for="template in templates"
                :key="template.version_id"
                type="button"
                class="template-card"
                :class="{ active: template.version_id === templateVersionId }"
                :aria-pressed="template.version_id === templateVersionId"
                @click="templateVersionId = template.version_id; loadPreview()"
              >
                <span class="glyph" :class="template.layout" aria-hidden="true"><i /><i /></span>
                <span class="template-text">
                  <strong>{{ template.name }}</strong>
                  <small>{{ template.description }}</small>
                </span>
              </button>
            </div>
          </div>

          <div class="control-block">
            <label class="control-label" for="doc-font-size">正文字号</label>
            <el-select id="doc-font-size" v-model="fontSize" @change="loadPreview">
              <el-option label="紧凑（9.5pt）" value="9.5" />
              <el-option label="标准（10.5pt）" value="10.5" />
              <el-option label="宽松（11.5pt）" value="11.5" />
            </el-select>
          </div>

          <div class="control-block">
            <label class="control-label" for="doc-font-family">正文字体</label>
            <el-select id="doc-font-family" v-model="fontFamily" @change="loadPreview">
              <el-option label="微软雅黑" value="Microsoft YaHei" />
              <el-option label="宋体" value="SimSun" />
              <el-option label="楷体" value="KaiTi" />
            </el-select>
          </div>

          <div class="control-block">
            <label class="control-label" for="doc-line-height">行高</label>
            <el-select id="doc-line-height" v-model="lineHeight" @change="loadPreview">
              <el-option label="紧凑（1.4）" value="1.4" />
              <el-option label="标准（1.55）" value="1.55" />
              <el-option label="宽松（1.7）" value="1.7" />
            </el-select>
          </div>

          <el-button type="primary" size="large" class="generate" :disabled="!canGenerate" :loading="generating" @click="generate">
            {{ generating ? '正在生成…' : '生成 PDF' }}
          </el-button>
          <p class="hint">生成后原 PDF 不可修改；改版请从新模板版本重新生成。</p>

          <p v-if="notice" class="notice" role="status">{{ notice }}</p>
          <el-alert v-if="error" class="inline-error" type="error" :closable="false" show-icon :title="error" />
        </aside>

        <section class="preview-pane" aria-label="PDF 预览">
          <div class="preview-bar">
            <span class="preview-title">{{ selectedTemplate?.name || '预览' }}</span>
            <span v-if="previewPages" class="page-count">{{ previewPages }} 页</span>
            <el-button text :loading="previewLoading" @click="loadPreview">刷新预览</el-button>
          </div>
          <p v-if="previewPages > 2" class="page-warning" role="status">内容超过 2 页，建议精简到 1–2 页再投递。</p>
          <div class="paper">
            <div v-if="previewLoading" class="paper-loading"><el-skeleton :rows="8" animated /></div>
            <el-empty v-else-if="previewError" :description="previewError" />
            <iframe v-else-if="previewUrl" :key="previewUrl" :src="previewUrl" title="简历 PDF 预览" />
            <el-empty v-else description="选择模板后显示预览" />
          </div>
        </section>
      </div>

      <section class="history" aria-label="生成历史">
        <div class="history-head">
          <h2>生成历史</h2>
          <span>投递只能引用已生成的 PDF</span>
        </div>
        <el-empty v-if="!documents.length" description="还没有生成过 PDF。" />
        <ul v-else class="doc-list">
          <li v-for="document in documents" :key="document.id" class="doc-row">
            <span class="doc-mark" :class="document.status" aria-hidden="true" />
            <div class="doc-main">
              <strong>{{ formatTime(document.created_at) }}</strong>
              <small>版本 {{ document.resume_version_id.slice(0, 8) }} · 模板 {{ document.template_version_id.slice(0, 8) }}</small>
            </div>
            <el-tag :type="statusType(document.status)" effect="plain" size="small">{{ statusLabel(document.status) }}</el-tag>
            <span class="doc-pages">{{ document.page_count ? `${document.page_count} 页` : '—' }}</span>
            <el-button size="small" :disabled="document.status !== 'ready'" @click="download(document)">下载 PDF</el-button>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped>
.doc-studio {
  max-width: 1180px;
}
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 26px;
}
.kicker {
  margin: 0 0 6px;
  color: #28664f;
  font-size: 12px;
  letter-spacing: 0.14em;
}
h1 {
  margin: 0;
  font-family: "Songti SC", "SimSun", Georgia, serif;
  font-size: clamp(24px, 3vw, 34px);
  line-height: 1.25;
  color: #1f2d26;
  max-width: 18em;
}
.lede {
  margin: 10px 0 0;
  color: #5d6d63;
  max-width: 46em;
  line-height: 1.6;
}
.studio-grid {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 28px;
  align-items: start;
}
.controls {
  display: grid;
  gap: 18px;
  padding: 20px;
  border: 1px solid #dbe3dc;
  border-radius: 10px;
  background: #fbfdfb;
}
.control-block {
  display: grid;
  gap: 8px;
}
.control-label {
  font-size: 13px;
  color: #3f5147;
  font-weight: 600;
}
.template-list {
  display: grid;
  gap: 10px;
}
.template-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px;
  text-align: left;
  border: 1px solid #dbe3dc;
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}
.template-card:hover {
  border-color: #9fbfae;
}
.template-card.active {
  border-color: #28664f;
  background: #f1f7f3;
  box-shadow: inset 0 0 0 1px #28664f;
}
.template-card:focus-visible {
  outline: 3px solid #9fbfae;
  outline-offset: 2px;
}
.glyph {
  flex: 0 0 42px;
  height: 54px;
  border: 1px solid #c9d6cd;
  border-radius: 3px;
  background: #fdfcf8;
  padding: 5px;
  display: grid;
  gap: 4px;
}
.glyph i {
  display: block;
  background: #d5e2d9;
  border-radius: 1px;
}
.glyph.single_column {
  grid-template-rows: 8px 1fr 1fr;
}
.glyph.two_column {
  grid-template-columns: 1fr 1.4fr;
  grid-template-rows: 8px 1fr;
}
.glyph.two_column i:first-child {
  grid-column: 1 / -1;
}
.template-text {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.template-text small {
  color: #6a7a70;
  line-height: 1.4;
}
.generate {
  width: 100%;
}
.hint {
  margin: -8px 0 0;
  color: #7a8a80;
  font-size: 12px;
  line-height: 1.5;
}
.notice {
  margin: 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: #eaf5ee;
  color: #1f5a42;
  font-size: 13px;
}
.inline-error {
  margin: 0;
}
.preview-pane {
  border: 1px solid #dbe3dc;
  border-radius: 10px;
  background: #eef2ee;
  overflow: hidden;
}
.preview-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border-bottom: 1px solid #dbe3dc;
  background: #f7faf7;
}
.preview-title {
  font-weight: 600;
  color: #2d3e34;
}
.page-count {
  margin-left: auto;
  color: #6a7a70;
  font-size: 13px;
}
.page-warning {
  margin: 0;
  padding: 8px 14px;
  border-bottom: 1px solid #ead9b8;
  background: #fdf6e7;
  color: #7a5720;
  font-size: 12.5px;
}
.paper {
  position: relative;
  padding: 18px;
  min-height: 520px;
  display: grid;
  background-color: #e7ece8;
  background-image: radial-gradient(#c9d4cc 1px, transparent 1px);
  background-size: 14px 14px;
}
.paper iframe {
  width: 100%;
  height: 72vh;
  min-height: 480px;
  border: 0;
  border-radius: 4px;
  background: #fff;
  box-shadow: 0 8px 24px rgb(31 45 38 / 18%);
  animation: paper-in 220ms ease-out;
}
.paper-loading {
  padding: 28px;
  background: #fff;
  border-radius: 4px;
}
@keyframes paper-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: none; }
}
.history {
  margin-top: 30px;
}
.history-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.history-head h2 {
  margin: 0;
  font-size: 18px;
  color: #22302a;
}
.history-head span {
  color: #7a8a80;
  font-size: 12px;
}
.doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border-top: 1px solid #dbe3dc;
}
.doc-row {
  display: grid;
  grid-template-columns: 10px minmax(0, 1fr) auto 60px auto;
  align-items: center;
  gap: 14px;
  padding: 12px 4px;
  border-bottom: 1px solid #e4eae5;
}
.doc-mark {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #a7b5ab;
}
.doc-mark.ready { background: #2f7d5b; }
.doc-mark.failed { background: #b4552d; }
.doc-mark.rendering { background: #c08a2e; }
.doc-main {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.doc-main small {
  color: #7a8a80;
  font-size: 12px;
}
.doc-pages {
  color: #52645a;
  font-size: 13px;
  text-align: right;
}
@media (max-width: 980px) {
  .studio-grid { grid-template-columns: 1fr; }
  .paper iframe { height: 60vh; }
}
@media (max-width: 620px) {
  .page-head { flex-direction: column; }
  .doc-row { grid-template-columns: 10px minmax(0, 1fr) auto; }
  .doc-pages { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .paper iframe { animation: none; }
  .template-card { transition: none; }
}
</style>
