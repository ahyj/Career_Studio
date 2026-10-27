<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { buildSaveItems, type ResumeItem } from './resumeSave'

/** 简历页提供版本编辑和证据定位目标，确认版本仍由后端锁定。 */
type ResumeVersion = { id: string; number: number; status: string; title: string; items: ResumeItem[]; revision: number }
type Resume = { id: string; title: string; versions: ResumeVersion[] }

const route = useRoute()
const router = useRouter()
const title = ref('我的简历')
const resume = ref<Resume>()
const resumeId = ref('')
const name = ref('')
const state = ref<'empty' | 'loading' | 'error' | 'success'>('empty')
const error = ref('')
const saveError = ref('')
const saveNotice = ref('')
const saveRetryable = ref(false)
const saving = ref(false)
const selectedVersionId = ref('')
const confirmChecked = ref(false)
const templateVersionId = ref('')
const previewPages = ref<number | null>(null)
let saveTimer: number | null = null
const activeVersion = computed(() => resume.value?.versions.find((version) => version.id === selectedVersionId.value) || resume.value?.versions[0])

/** 姓名是 basics 条目的字段；加载或切换版本时回填，避免保存时把已有姓名清空。 */
function syncName(version?: ResumeVersion) {
  const basics = version?.items.find((item) => item.item_type === 'basics')
  name.value = typeof basics?.data.name === 'string' ? basics.data.name : ''
}

/** 读取后端统一错误体的 detail.code；解析失败时返回空串，由调用方走通用提示。 */
async function errorCode(response: Response) {
  try {
    const body = await response.json()
    return typeof body?.detail?.code === 'string' ? body.detail.code : ''
  } catch {
    return ''
  }
}

async function loadResume(id: string, versionId?: string, itemId?: string) {
  state.value = 'loading'
  error.value = ''
  saveError.value = ''
  saveNotice.value = ''
  saveRetryable.value = false
  resumeId.value = id
  try {
    const response = await fetch(`/api/resumes/${id}`)
    if (!response.ok) throw new Error('简历加载失败')
    resume.value = await response.json()
    selectedVersionId.value = versionId || resume.value?.versions[0]?.id || ''
    syncName(activeVersion.value)
    state.value = 'success'
    await nextTick()
    if (itemId) document.getElementById(`item-${itemId}`)?.scrollIntoView({ block: 'center' })
  } catch {
    state.value = 'error'
    error.value = '简历加载失败，请检查网络后重试'
  }
}

async function create() {
  state.value = 'loading'
  error.value = ''
  try {
    const response = await fetch('/api/resumes', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ title: title.value }) })
    if (!response.ok) throw new Error('创建失败')
    resume.value = await response.json()
    resumeId.value = resume.value?.id || ''
    selectedVersionId.value = resume.value?.versions[0]?.id || ''
    syncName(activeVersion.value)
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '创建失败'
  }
}

async function save() {
  const version = activeVersion.value
  const currentResume = resume.value
  if (!version || !currentResume || version.status === 'confirmed' || saving.value) return
  saving.value = true
  saveError.value = ''
  saveNotice.value = ''
  saveRetryable.value = false
  try {
    // 后端 PUT 是整体替换语义：必须提交当前版本的全部条目，只发 basics 会把教育、工作等条目清空。
    const items = buildSaveItems(version.items, name.value)
    // 必须带 revision：后端用乐观锁判断草稿是否基于最新版本，避免覆盖其他窗口的修改。
    const response = await fetch(`/api/resume-versions/${version.id}/items`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ revision: version.revision, items }),
    })
    if (response.status === 409) {
      // 冲突不自动重试：自动重试等于用本地旧快照覆盖其他窗口已保存的改动，只能重新加载让用户基于最新草稿继续编辑。
      await loadResume(currentResume.id, version.id)
      if (state.value === 'success') saveError.value = '版本已在其他窗口更新，已重新加载最新草稿；本地未保存内容已丢弃，请核对后重试'
      return
    }
    if (response.status === 400 && (await errorCode(response)) === 'confirmed_version_immutable') {
      await loadResume(currentResume.id, version.id)
      if (state.value === 'success') saveError.value = '该版本已确认，只能查看，不能修改。已刷新最新状态。'
      return
    }
    if (!response.ok) {
      saveError.value = '保存失败，请检查网络后重试'
      saveRetryable.value = true
      return
    }
    const saved: ResumeVersion = await response.json()
    // 用响应更新本地版本：下次保存必须使用服务端最新 revision，否则会立刻再次冲突。
    const index = currentResume.versions.findIndex((candidate) => candidate.id === saved.id)
    if (index >= 0) currentResume.versions[index] = saved
    // 只有仍停留在保存时的版本才提示成功，避免切换版本后把旧版本的保存结果显示在新版本上。
    if (selectedVersionId.value === version.id) saveNotice.value = '已保存'
  } catch {
    saveError.value = '保存失败，请检查网络后重试'
    saveRetryable.value = true
  } finally {
    saving.value = false
  }
}

/** 版式预览的页数来自真实 PDF 渲染；草稿还没确认，先不提示页数。 */
async function refreshPageCount() {
  const version = activeVersion.value
  previewPages.value = null
  if (!version || version.status !== 'confirmed' || !templateVersionId.value) return
  try {
    const response = await fetch(`/api/resume-versions/${version.id}/preview.pdf?template_version_id=${encodeURIComponent(templateVersionId.value)}`)
    if (response.ok) previewPages.value = Number(response.headers.get('x-page-count') || 0)
    await response.body?.cancel()
  } catch {
    previewPages.value = null
  }
}

async function loadTemplates() {
  try {
    const response = await fetch('/api/templates')
    if (!response.ok) return
    const templates = await response.json()
    templateVersionId.value = templates[0]?.version_id || ''
    await refreshPageCount()
  } catch {
    // 页数是辅助信息，失败不阻断编辑。
  }
}

async function confirmVersion() {
  const version = activeVersion.value
  if (!version || version.status === 'confirmed') return
  // 确认是事实闸门：必须由用户显式勾选“已核对”，不能点按钮就直接锁版本。
  if (!confirmChecked.value) {
    saveError.value = '请先勾选“我已核对条目中的事实”再确认版本'
    return
  }
  const response = await fetch(`/api/resume-versions/${version.id}/confirm`, { method: 'POST' })
  if (!response.ok) {
    error.value = '请先填写至少一条可见条目'
    state.value = 'error'
    return
  }
  await loadResume(resume.value!.id, version.id)
}

/** 编辑姓名后 900ms 自动保存草稿；确认版本只读，不再触发。 */
function scheduleSave() {
  saveNotice.value = ''
  if (activeVersion.value?.status === 'confirmed') return
  if (saveTimer !== null) window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => {
    saveTimer = null
    void save()
  }, 900)
}

async function restoreVersion(id: string) {
  const response = await fetch(`/api/resume-versions/${id}/restore`, { method: 'POST' })
  if (response.ok) await loadResume(resume.value!.id)
}

/**
 * 删除当前简历（软删除进回收站）。
 * 确认后清空页面：继续编辑一个已删除的简历只会反复报错。
 */
async function deleteResume() {
  const current = resume.value
  if (!current) return
  try {
    await ElMessageBox.confirm(`删除「${current.title || '未命名简历'}」后将进入回收站，可在回收站恢复。`, '删除简历', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  try {
    const response = await fetch(`/api/resumes/${current.id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error('删除失败，请稍后重试')
    ElMessage.success('简历已删除，可在回收站恢复')
    resume.value = undefined
    resumeId.value = ''
    selectedVersionId.value = ''
    name.value = ''
    confirmChecked.value = false
    state.value = 'empty'
    // 清掉地址栏里的 resume_id，避免刷新后又去加载已删除的简历。
    void router.replace('/resumes')
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '删除失败'
    saveRetryable.value = false
  }
}

/** 页面级错误重试：已加载过简历则重新拉取，否则重新创建。 */
function retry() {
  if (resumeId.value) void loadResume(resumeId.value, selectedVersionId.value || undefined)
  else void create()
}

/** 切换版本时重新回填姓名，并清掉上一个版本的保存提示。 */
watch(selectedVersionId, () => {
  syncName(activeVersion.value)
  confirmChecked.value = false
  saveError.value = ''
  saveNotice.value = ''
  saveRetryable.value = false
  void refreshPageCount()
})

watch(
  () => [activeVersion.value?.id, activeVersion.value?.status],
  () => {
    void refreshPageCount()
  },
)

onBeforeUnmount(() => {
  if (saveTimer !== null) window.clearTimeout(saveTimer)
})

onMounted(() => {
  const resumeId = typeof route.query.resume_id === 'string' ? route.query.resume_id : ''
  if (resumeId) void loadResume(resumeId, typeof route.query.version_id === 'string' ? route.query.version_id : undefined, typeof route.query.item_id === 'string' ? route.query.item_id : undefined)
  void loadTemplates()
})
</script>

<template>
  <section class="resume-page">
    <h2>简历</h2>
    <div v-if="state === 'empty'" class="empty"><p>尚未创建简历。</p><button @click="create">新建简历</button></div>
    <div v-else-if="state === 'loading'" class="notice" aria-live="polite">加载中...</div>
    <div v-else-if="state === 'error'" class="notice error" role="alert">{{ error }} <button @click="retry">{{ resumeId ? '重新加载' : '重试' }}</button></div>
    <div v-else-if="resume && activeVersion" class="resume-content">
      <div class="toolbar">
        <label>版本<select v-model="selectedVersionId"><option v-for="version in resume.versions" :key="version.id" :value="version.id">V{{ version.number }} · {{ version.status === 'confirmed' ? '已确认' : '草稿' }}</option></select></label>
        <div class="toolbar-actions">
          <span class="save-status" role="status" aria-live="polite">{{ saving ? '保存中…' : saveNotice }}</span>
          <label v-if="activeVersion.status === 'draft'" class="confirm-check"><input v-model="confirmChecked" type="checkbox" /> 我已核对条目中的事实</label>
          <button :disabled="activeVersion.status === 'confirmed' || !confirmChecked" :title="activeVersion.status === 'confirmed' ? '已确认版本只读，不能再次确认' : (!confirmChecked ? '请先勾选“我已核对条目中的事实”' : undefined)" :aria-describedby="activeVersion.status === 'confirmed' ? 'readonly-hint' : undefined" @click="confirmVersion">确认版本</button>
          <button class="danger" @click="deleteResume">删除简历</button>
        </div>
      </div>
      <p v-if="saveError" class="notice error inline" role="alert">{{ saveError }}<button v-if="saveRetryable" @click="save">重试保存</button></p>
      <label v-if="activeVersion.status === 'draft'">姓名<input v-model="name" @input="scheduleSave" /></label>
      <p v-else id="readonly-hint" class="subtle">已确认版本只读，不能保存或再次确认。需要修改时，请从历史版本恢复为新草稿。</p>
      <ul class="items"><li v-for="item in activeVersion.items" :id="`item-${item.id}`" :key="item.id"><strong>{{ item.item_type }}</strong><pre>{{ JSON.stringify(item.data, null, 2) }}</pre></li></ul>
      <div class="preview-head"><h3>预览</h3><span v-if="previewPages !== null" class="page-count" role="status">约 {{ previewPages }} 页</span><span v-else-if="activeVersion.status === 'confirmed'" class="page-count">页数计算中…</span><span v-else class="page-count subtle-inline">确认后可查看页数</span></div>
      <iframe :src="`/api/resume-versions/${activeVersion.id}/preview`" sandbox="" title="简历预览"></iframe>
      <h3>历史版本</h3><ul><li v-for="version in resume.versions" :key="version.id">V{{ version.number }} · {{ version.status }} <button v-if="version.status === 'confirmed'" @click="restoreVersion(version.id)">恢复为草稿</button></li></ul>
    </div>
  </section>
</template>

<style scoped>
.resume-page{max-width:900px}.toolbar{display:flex;align-items:end;justify-content:space-between;gap:16px;margin-bottom:16px}.toolbar label,label{display:grid;gap:6px;color:#52645a}.toolbar-actions{display:flex;align-items:center;gap:12px}.confirm-check{display:flex!important;align-items:center;gap:6px;font-size:13px;color:#3f5147;white-space:nowrap}.confirm-check input{width:16px;height:16px}.save-status{min-width:56px;text-align:right;color:#28664f;font-size:13px}.toolbar select,input{padding:8px;border:1px solid #bdc9c0;border-radius:4px;font:inherit}.notice,.empty{padding:40px;background:#fff;border:1px dashed #bdc9c0;border-radius:8px}.notice.error{border-color:#e3b8b4;color:#8e302d}.notice.inline{padding:12px 16px;margin:0 0 16px}.notice button{margin-left:8px}.subtle{color:#75847b}.items{display:grid;gap:10px;padding:0;list-style:none}.items li{padding:14px;background:#fff;border:1px solid #d8e0da;border-radius:6px;scroll-margin-top:24px}.items li:target{border-color:#28664f;box-shadow:0 0 0 3px #d8eee0}.items pre{white-space:pre-wrap;color:#52645a}button{padding:8px 14px;border:1px solid #bdc9c0;border-radius:4px;background:#fff;cursor:pointer;font:inherit}button:disabled{cursor:not-allowed;opacity:.48}iframe{width:100%;height:480px;border:1px solid #d8e0da;margin-top:20px}.preview-head{display:flex;align-items:baseline;gap:10px;margin-top:20px}.preview-head h3{margin:0}.preview-head iframe{margin-top:8px}.page-count{color:#28664f;font-size:13px}.subtle-inline{color:#7a8a80}.toolbar-actions .danger{border-color:#e3b8b4;color:#8e302d}
</style>
