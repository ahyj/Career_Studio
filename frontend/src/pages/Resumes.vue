<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

/** 简历页提供版本编辑和证据定位目标，确认版本仍由后端锁定。 */
type ResumeItem = { id: string; item_type: string; data: Record<string, unknown>; position: number; visible: boolean }
type ResumeVersion = { id: string; number: number; status: string; title: string; items: ResumeItem[] }
type Resume = { id: string; title: string; versions: ResumeVersion[] }

const route = useRoute()
const title = ref('我的简历')
const resume = ref<Resume>()
const name = ref('')
const state = ref<'empty' | 'loading' | 'error' | 'success'>('empty')
const error = ref('')
const selectedVersionId = ref('')
const activeVersion = computed(() => resume.value?.versions.find((version) => version.id === selectedVersionId.value) || resume.value?.versions[0])

async function loadResume(id: string, versionId?: string, itemId?: string) {
  state.value = 'loading'
  const response = await fetch(`/api/resumes/${id}`)
  if (!response.ok) {
    state.value = 'error'
    error.value = '简历加载失败'
    return
  }
  resume.value = await response.json()
  selectedVersionId.value = versionId || resume.value?.versions[0]?.id || ''
  state.value = 'success'
  await nextTick()
  if (itemId) document.getElementById(`item-${itemId}`)?.scrollIntoView({ block: 'center' })
}

async function create() {
  state.value = 'loading'
  error.value = ''
  try {
    const response = await fetch('/api/resumes', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ title: title.value }) })
    if (!response.ok) throw new Error('创建失败')
    resume.value = await response.json()
    selectedVersionId.value = resume.value?.versions[0]?.id || ''
    state.value = 'success'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '创建失败'
  }
}

async function save() {
  const version = activeVersion.value
  if (!version || version.status === 'confirmed') return
  const response = await fetch(`/api/resume-versions/${version.id}/items`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify([{ item_type: 'basics', data: { name: name.value }, position: 0, visible: true }]) })
  if (!response.ok) {
    error.value = '保存失败'
    state.value = 'error'
    return
  }
  await loadResume(resume.value!.id, version.id)
}

async function confirmVersion() {
  const version = activeVersion.value
  if (!version || version.status === 'confirmed') return
  const response = await fetch(`/api/resume-versions/${version.id}/confirm`, { method: 'POST' })
  if (!response.ok) {
    error.value = '请先填写至少一条可见条目'
    state.value = 'error'
    return
  }
  await loadResume(resume.value!.id, version.id)
}

async function restoreVersion(id: string) {
  const response = await fetch(`/api/resume-versions/${id}/restore`, { method: 'POST' })
  if (response.ok) await loadResume(resume.value!.id)
}

onMounted(() => {
  const resumeId = typeof route.query.resume_id === 'string' ? route.query.resume_id : ''
  if (resumeId) void loadResume(resumeId, typeof route.query.version_id === 'string' ? route.query.version_id : undefined, typeof route.query.item_id === 'string' ? route.query.item_id : undefined)
})
</script>

<template>
  <section class="resume-page">
    <h2>简历</h2>
    <div v-if="state === 'empty'" class="empty"><p>尚未创建简历。</p><button @click="create">新建简历</button></div>
    <div v-else-if="state === 'loading'" class="notice">加载中...</div>
    <div v-else-if="state === 'error'" class="notice error" role="alert">{{ error }} <button @click="create">重试</button></div>
    <div v-else-if="resume && activeVersion" class="resume-content">
      <div class="toolbar"><label>版本<select v-model="selectedVersionId"><option v-for="version in resume.versions" :key="version.id" :value="version.id">V{{ version.number }} · {{ version.status === 'confirmed' ? '已确认' : '草稿' }}</option></select></label><button :disabled="activeVersion.status === 'confirmed'" @click="confirmVersion">确认版本</button></div>
      <label v-if="activeVersion.status === 'draft'">姓名<input v-model="name" @change="save" /></label>
      <p v-else class="subtle">已确认版本只读。需要修改时，请从历史版本恢复为新草稿。</p>
      <ul class="items"><li v-for="item in activeVersion.items" :id="`item-${item.id}`" :key="item.id"><strong>{{ item.item_type }}</strong><pre>{{ JSON.stringify(item.data, null, 2) }}</pre></li></ul>
      <iframe :src="`/api/resume-versions/${activeVersion.id}/preview`" sandbox="" title="简历预览"></iframe>
      <h3>历史版本</h3><ul><li v-for="version in resume.versions" :key="version.id">V{{ version.number }} · {{ version.status }} <button v-if="version.status === 'confirmed'" @click="restoreVersion(version.id)">恢复为草稿</button></li></ul>
    </div>
  </section>
</template>

<style scoped>
.resume-page{max-width:900px}.toolbar{display:flex;align-items:end;justify-content:space-between;gap:16px;margin-bottom:16px}.toolbar label,label{display:grid;gap:6px;color:#52645a}.toolbar select,input{padding:8px;border:1px solid #bdc9c0;border-radius:4px;font:inherit}.notice,.empty{padding:40px;background:#fff;border:1px dashed #bdc9c0;border-radius:8px}.notice.error{border-color:#e3b8b4;color:#8e302d}.notice button{margin-left:8px}.subtle{color:#75847b}.items{display:grid;gap:10px;padding:0;list-style:none}.items li{padding:14px;background:#fff;border:1px solid #d8e0da;border-radius:6px;scroll-margin-top:24px}.items li:target{border-color:#28664f;box-shadow:0 0 0 3px #d8eee0}.items pre{white-space:pre-wrap;color:#52645a}button{padding:8px 14px;border:1px solid #bdc9c0;border-radius:4px;background:#fff;cursor:pointer;font:inherit}button:disabled{cursor:not-allowed;opacity:.48}iframe{width:100%;height:480px;border:1px solid #d8e0da;margin-top:20px}
</style>
