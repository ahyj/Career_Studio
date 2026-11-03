<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElAlert,
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElDialog,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElSwitch,
} from 'element-plus'
import LivePreview from '../components/LivePreview.vue'
import TemplatePicker from '../components/TemplatePicker.vue'
import { buildSaveItems, type ResumeItem } from './resumeSave'
import {
  BASIC_FIELDS,
  PHOTO_ACCEPT,
  SECTION_DEFINITIONS,
  SECTION_ORDER,
  addBasicsField,
  addSection,
  addSectionItem,
  basicsFieldsOf,
  bulletsOf,
  compressPhoto,
  countResumeChars,
  ensureBasicsItem,
  moveItem,
  moveSection,
  orderedSectionKeys,
  photoError,
  readLayout,
  reindexPositions,
  removeBasicsField,
  removeItemById,
  removeSection,
  removeSectionItems,
  reorderSections,
  resumeCompletion,
  sectionItems,
  skillTextOf,
  sortItemsByPosition,
  toggleBasicsFieldLabel,
  toggleItemVisible,
  type BasicFieldKey,
  type LayoutSettings,
  type SectionKey,
} from './resumeEditor'
import { MARGIN_DEFAULT_MM, type DocumentOptions, type TemplateOption } from './documentStudio'

/**
 * 简历编辑页：逐模块填写 + 右侧实时预览，编辑后自动保存（900ms 防抖）。
 *
 * 用户 2026-11-03 明确：去掉页头统计/完成度、去掉版本与确认卡片，页面只保留编辑与预览；
 * 因此不再有手动确认、版本恢复、导出入口。保存仍是 revision 乐观锁 + 整体替换。
 * 预览：LivePreview 吃本地未保存条目（120ms 防抖 POST preview-html），边输入边预览。
 */
type ResumeVersion = { id: string; number: number; status: string; title: string; items: ResumeItem[]; revision: number }
type Resume = { id: string; title: string; versions: ResumeVersion[] }

const route = useRoute()
const router = useRouter()

const resume = ref<Resume>()
const resumeId = ref('')
const state = ref<'loading' | 'error' | 'success'>('loading')
const error = ref('')
const saveError = ref('')
const saveNotice = ref('')
const saveRetryable = ref(false)
const saving = ref(false)
const selectedVersionId = ref('')
const confirmChecked = ref(false)

// items 是当前版本的本地编辑副本；保存成功后由服务端快照回填（条目 id 会变，见 syncEditorState）。
const items = ref<ResumeItem[]>([])
const layout = ref<LayoutSettings>(readLayout([]))

const templates = ref<TemplateOption[]>([])
const studioOptions = ref<DocumentOptions>({
  fontSize: 10.5,
  fontFamily: 'Microsoft YaHei',
  lineHeight: 1.62,
  marginMm: MARGIN_DEFAULT_MM,
})

const pickerVisible = ref(false)
const pickerSelected = ref('')
const fieldManagerOpen = ref(false)

// 模块管理独立成弹窗，布局参考用户给的图 4。
const moduleManagerOpen = ref(false)
// 实时预览页数由 LivePreview 依据内容高度估算，用于顶部「A4 · N 页」提示与滚动判断。
const previewPages = ref(1)
// 预览缩放：1 = 自适应右栏；用户可放大看细节、缩小看整页，范围 50%–200%。
const previewZoom = ref(1)

function zoomBy(delta: number) {
  previewZoom.value = Math.min(2, Math.max(0.5, Math.round((previewZoom.value + delta) * 10) / 10))
}

function resetZoom() {
  previewZoom.value = 1
}

// ≤900px 只显示一栏：pane 决定看到编辑区还是预览区，纯展示状态，不参与保存与预览逻辑。
const pane = ref<'edit' | 'preview'>('edit')

// 拖拽状态：dragKey 是被拖动的模块，dropKey 是当前悬停的目标模块（只用于样式与 drop 计算）。
const dragKey = ref<SectionKey | ''>('')
const dropKey = ref<SectionKey | ''>('')

const photoInput = ref<HTMLInputElement | null>(null)
const photoBusy = ref(false)
const photoErrorText = ref('')

let saveTimer: number | null = null
// 回填编辑器状态时置 true：此时 items/layout 的变化来自服务端快照，不能触发自动保存。
let hydrating = false
// dirty 表示“有改动还没成功写回服务端”。防抖计时会被切换版本/离开页面打断，靠它判断是否要补一次保存。
let dirty = false
let localIdSeed = 0

const activeVersion = computed(() => resume.value?.versions.find((version) => version.id === selectedVersionId.value) || resume.value?.versions[0])
const readonly = computed(() => activeVersion.value?.status === 'confirmed')
const basicsItem = computed(() => items.value.find((item) => item.item_type === 'basics'))
const basicsName = computed(() => {
  const name = basicsItem.value?.data.name
  return typeof name === 'string' ? name : ''
})
/** 字段展示状态；姓名始终展示（契约 §1.1：忽略 name 的 show=false）。 */
const basicsFields = computed(() => basicsFieldsOf(basicsItem.value?.data || {}))
const shownFields = computed(() => BASIC_FIELDS.filter((field) => field.key === 'name' || basicsFields.value[field.key].show))
const missingFields = computed(() => BASIC_FIELDS.filter((field) => field.key !== 'name' && !basicsFields.value[field.key].show))
const totalChars = computed(() => countResumeChars(items.value))
const completion = computed(() => resumeCompletion(items.value, layout.value))
const orderedKeys = computed(() => orderedSectionKeys(layout.value))

/** 模块卡片：只渲染「已添加」的模块，顺序完全由 layout.section_order 决定。 */
const moduleCards = computed(() =>
  orderedKeys.value.map((key) => ({
    key,
    definition: SECTION_DEFINITIONS[key],
    items: sectionItems(items.value, key),
  })),
)
const availableModules = computed(() => SECTION_ORDER.filter((key) => !layout.value.sectionOrder.includes(key)))
const templateName = computed(() => templates.value.find((item) => item.version_id === layout.value.templateVersionId)?.name || '')

const photoUrl = computed(() => {
  const photo = basicsItem.value?.data.photo
  return typeof photo === 'string' ? photo : ''
})

/** 预览与保存共用同一份条目快照：预览看到的顺序/模板就是保存后的结果。 */
const saveItems = computed(() => reindexPositions(buildSaveItems(items.value, basicsName.value, layout.value)))

const saveStatusText = computed(() => {
  if (saving.value) return '保存中…'
  if (saveError.value) return '保存失败'
  return saveNotice.value
})

/** 后端统一错误体的 detail.code；解析失败返回空串，由调用方走通用提示。 */
async function errorCode(response: Response) {
  try {
    const body = await response.json()
    return typeof body?.detail?.code === 'string' ? body.detail.code : ''
  } catch {
    return ''
  }
}

function localItemId() {
  localIdSeed += 1
  return `local-${Date.now()}-${localIdSeed}`
}

/** 条目只含 JSON 可序列化字段；JSON 拷贝同时能断开响应式代理（structuredClone 遇到 Proxy 会抛错）。 */
function cloneItems(source: ResumeItem[]): ResumeItem[] {
  return JSON.parse(JSON.stringify(source)) as ResumeItem[]
}

/**
 * 用版本快照回填编辑器。
 * 条目按 position 排序后重编号：后端关系表不保证读出的行序，position 才是渲染顺序；
 * 缺少 basics 时补一条本地条目，否则基础信息表单没有落点，输入会全部丢失。
 * resetConfirm=false 用于自动保存成功后的回填：不能把用户已勾选的“已核对”清掉。
 */
function syncEditorState(version: ResumeVersion | undefined, resetConfirm = true) {
  if (!version) {
    items.value = []
    layout.value = readLayout([])
    return
  }
  hydrating = true
  const cloned = sortItemsByPosition(cloneItems(version.items))
  // 旧工作/项目条目是 bullets 列表；新交互只编辑「描述」，首次打开时合并成一段并清掉 bullets。
  for (const item of cloned) {
    if (item.item_type !== 'project' && item.item_type !== 'projects' && item.item_type !== 'experience') continue
    if (!item.data.description && Array.isArray(item.data.bullets)) {
      item.data.description = item.data.bullets.map((bullet) => String(bullet)).join('\n')
    }
    delete item.data.bullets
  }
  items.value = reindexPositions(ensureBasicsItem(cloned, localItemId()))
  layout.value = readLayout(cloned)
  dirty = false
  if (saveTimer !== null) {
    window.clearTimeout(saveTimer)
    saveTimer = null
  }
  if (resetConfirm) confirmChecked.value = false
  void nextTick().then(() => {
    hydrating = false
  })
}

/** 旧数据（或模板列表刚加载完）没有模板选择时，回落到第一条已发布模板，保证预览/导出有版式。 */
function ensureTemplate() {
  if (layout.value.templateVersionId || !templates.value.length) return
  layout.value = { ...layout.value, templateVersionId: templates.value[0].version_id }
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
    syncEditorState(activeVersion.value)
    ensureTemplate()
    state.value = 'success'
    await nextTick()
    if (itemId) document.getElementById(`item-${itemId}`)?.scrollIntoView({ block: 'center' })
  } catch {
    state.value = 'error'
    error.value = '简历加载失败，请检查网络后重试'
  }
}

async function loadTemplates() {
  try {
    const response = await fetch('/api/templates')
    if (!response.ok) return
    const list = await response.json()
    templates.value = Array.isArray(list) ? list : []
    ensureTemplate()
  } catch {
    // 模板是预览参数：失败时后端回落默认已发布模板，编辑与保存不受影响。
  }
}

/** 导出面板内部换模板：写回 layout 才算持久化（layout 是版本条目的一部分）。 */
function onTemplateSwitch(versionId: string) {
  if (readonly.value || !versionId) return
  layout.value = { ...layout.value, templateVersionId: versionId }
}

/** 打开模板选择：编辑页换模板只改 layout，不重建简历。 */
function openTemplatePicker() {
  if (readonly.value) return
  pickerSelected.value = layout.value.templateVersionId || templates.value[0]?.version_id || ''
  pickerVisible.value = true
}

function onPickTemplate(versionId: string) {
  pickerVisible.value = false
  if (!versionId) return
  onTemplateSwitch(versionId)
}

/** 字号/字体/行高/页边距只影响预览与导出，不写入条目，避免保存载荷跟着抖动。 */
function onOptionsChange(options: DocumentOptions) {
  studioOptions.value = options
}

/** LivePreview 按内容高度估算页数；只有 >1 页时预览容器内部才滚动。 */
function onPreviewPages(count: number) {
  previewPages.value = Math.max(1, count)
}

/** 提交前的完整条目快照：整份替换 + layout 合并 + position 重排，保证服务端读到的顺序与界面一致。 */
function currentPayload() {
  return reindexPositions(buildSaveItems(items.value, basicsName.value, layout.value))
}

function scheduleSave() {
  if (activeVersion.value?.status === 'confirmed' || state.value !== 'success') return
  dirty = true
  saveNotice.value = ''
  saveError.value = ''
  saveRetryable.value = false
  if (saveTimer !== null) window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => {
    saveTimer = null
    void save()
  }, 900)
}

async function save() {
  const version = activeVersion.value
  const currentResume = resume.value
  if (!version || !currentResume || version.status === 'confirmed' || saving.value || !dirty) return
  saving.value = true
  saveError.value = ''
  saveNotice.value = ''
  saveRetryable.value = false
  const payload = currentPayload()
  const sent = JSON.stringify(payload)
  dirty = false
  let succeeded = false
  try {
    // 必须带 revision：后端用乐观锁判断草稿是否基于最新版本，避免覆盖其他窗口的修改。
    const response = await fetch(`/api/resume-versions/${version.id}/items`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ revision: version.revision, items: payload }),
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
      dirty = true
      return
    }
    const saved: ResumeVersion = await response.json()
    // 先更新版本列表：下次保存必须使用服务端最新 revision，否则会立刻再次冲突。
    const index = currentResume.versions.findIndex((candidate) => candidate.id === saved.id)
    if (index >= 0) currentResume.versions[index] = saved
    succeeded = true
    // 只有仍停留在保存时的版本才提示成功，避免切换版本后把旧版本的保存结果显示在新版本上。
    if (selectedVersionId.value === version.id) {
      saveNotice.value = '已保存'
      // 保存期间用户又改了：保留本地内容，等下一轮防抖保存，不用服务端旧快照覆盖。
      if (JSON.stringify(currentPayload()) === sent) syncEditorState(saved, false)
    }
  } catch {
    saveError.value = '保存失败，请检查网络后重试'
    saveRetryable.value = true
    dirty = true
  } finally {
    saving.value = false
    // 保存期间发生的改动没有被这次请求包含，成功后再排一轮防抖保存。
    if (succeeded && dirty) scheduleSave()
  }
}

/** 把防抖中的改动立即发出去；切换版本/确认/离开页面前调用，避免改动落到错误的版本上。 */
async function flushPendingSave() {
  if (saveTimer !== null) {
    window.clearTimeout(saveTimer)
    saveTimer = null
  }
  if (dirty && !saving.value && state.value === 'success') await save()
}

async function confirmVersion() {
  if (!activeVersion.value || activeVersion.value.status === 'confirmed') return
  // 确认是事实闸门：必须由用户显式勾选“已核对”，不能点按钮就直接锁版本。
  if (!confirmChecked.value) {
    saveError.value = '请先勾选“我已核对条目中的事实”再确认版本'
    saveRetryable.value = false
    return
  }
  saveError.value = ''
  // 确认会锁定版本：先把防抖里没发出去的编辑落库，否则确认后这些改动永远写不回去。
  await flushPendingSave()
  if (saveError.value) return
  const currentResume = resume.value
  const version = activeVersion.value
  if (!currentResume || !version || version.status === 'confirmed') return
  saving.value = true
  try {
    const response = await fetch(`/api/resume-versions/${version.id}/confirm`, { method: 'POST' })
    if (!response.ok) {
      const code = await errorCode(response)
      saveError.value = code === 'resume_empty' ? '请先填写至少一条可见条目，再确认版本' : '确认失败，请检查网络后重试'
      saveRetryable.value = false
      return
    }
    const saved: ResumeVersion = await response.json()
    const index = currentResume.versions.findIndex((candidate) => candidate.id === saved.id)
    if (index >= 0) currentResume.versions[index] = saved
    syncEditorState(saved)
    ElMessage.success('版本已确认，之后只能查看；需要修改请从历史恢复成新草稿')
  } catch {
    saveError.value = '确认失败，请检查网络后重试'
    saveRetryable.value = false
  } finally {
    saving.value = false
  }
}

/** 切换版本前先把旧版本的防抖编辑落库：条目属于版本，切完再保存会写进错误的版本。 */
function selectVersion(nextId: string) {
  if (nextId === selectedVersionId.value) return
  void (async () => {
    await flushPendingSave()
    selectedVersionId.value = nextId
  })()
}

async function restoreVersion(id: string) {
  await flushPendingSave()
  try {
    const response = await fetch(`/api/resume-versions/${id}/restore`, { method: 'POST' })
    if (!response.ok) throw new Error()
    ElMessage.success('已恢复为新的草稿版本')
    if (resume.value) await loadResume(resume.value.id)
  } catch {
    saveError.value = '恢复失败，请检查网络后重试'
  }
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
    items.value = []
    layout.value = readLayout([])
    confirmChecked.value = false
    state.value = 'loading'
    // 删除后回列表页；编辑页不再承担“新建/最近一份”的兜底。
    void router.replace('/resumes')
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '删除失败'
    saveRetryable.value = false
  }
}

/** 页面级错误重试：已加载过简历则重新拉取；没有 id 时回列表页。 */
function retry() {
  if (resumeId.value) void loadResume(resumeId.value, selectedVersionId.value || undefined)
  else void router.replace('/resumes')
}

/* ---------------- 基础信息 ---------------- */

function setBasicsData(next: Record<string, unknown>) {
  if (basicsItem.value) basicsItem.value.data = next
}

function onAddField(key: BasicFieldKey) {
  if (readonly.value || !basicsItem.value) return
  setBasicsData(addBasicsField(basicsItem.value.data, key))
}

function onRemoveField(key: BasicFieldKey) {
  if (readonly.value || !basicsItem.value) return
  setBasicsData(removeBasicsField(basicsItem.value.data, key))
}

/** 管理字段弹窗里的开关：打开=添加，关闭=隐藏（值保留，再次打开不丢内容）。 */
function toggleManagedField(key: BasicFieldKey, value: boolean) {
  if (value) onAddField(key)
  else onRemoveField(key)
}

/** 返回上一页；直接打开编辑页（没有历史）时回简历列表。 */
function goBack() {
  if (window.history.length > 1) router.back()
  else void router.replace('/resumes')
}

function onToggleFieldLabel(key: BasicFieldKey, value: boolean) {
  if (readonly.value || !basicsItem.value) return
  setBasicsData(toggleBasicsFieldLabel(basicsItem.value.data, key, value))
}

function pickPhoto() {
  if (readonly.value) return
  photoErrorText.value = ''
  photoInput.value?.click()
}

async function onPhotoPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  // 清空 value：同一张图再次选择也要触发 change。
  input.value = ''
  if (!file || !basicsItem.value || readonly.value) return
  const reason = photoError(file)
  if (reason) {
    photoErrorText.value = reason
    return
  }
  photoBusy.value = true
  photoErrorText.value = ''
  try {
    const dataUrl = await compressPhoto(file)
    if (!basicsItem.value) return
    basicsItem.value.data.photo = dataUrl
  } catch (cause) {
    photoErrorText.value = cause instanceof Error ? cause.message : '照片处理失败，请换一张图片'
  } finally {
    photoBusy.value = false
  }
}

function removePhoto() {
  if (readonly.value || !basicsItem.value) return
  delete basicsItem.value.data.photo
  // 旧数据的圆形照片形状一并清掉：v2 固定方形，不留可复现的旧形状。
  delete basicsItem.value.data.photo_shape
  photoErrorText.value = ''
}

/* ---------------- 模块与条目 ---------------- */

function addModule(section: SectionKey) {
  if (readonly.value) return
  // 先建第一条空条目再显示卡片：用户点「添加模块」后立刻能输入，而不是再找一次「新增」。
  items.value = addSectionItem(items.value, section, localItemId())
  layout.value = addSection(layout.value, section)
}

async function removeModule(section: SectionKey) {
  if (readonly.value) return
  const definition = SECTION_DEFINITIONS[section]
  const count = sectionItems(items.value, section).length
  if (count) {
    try {
      await ElMessageBox.confirm(
        `移除「${definition.title}」会连同其中 ${count} 条内容一起删除，且不进入回收站。`,
        '移除模块',
        { type: 'warning', confirmButtonText: '移除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' },
      )
    } catch {
      return
    }
  }
  items.value = removeSectionItems(items.value, section)
  layout.value = removeSection(layout.value, section)
}

function moveModule(section: SectionKey, direction: -1 | 1) {
  if (readonly.value) return
  layout.value = moveSection(layout.value, section, direction)
}

/** 桌面拖拽：手柄 draggable，卡片只负责接住 dragover/drop；键盘与移动端用上移/下移按钮。 */
function onDragStart(event: DragEvent, section: SectionKey) {
  if (readonly.value) {
    event.preventDefault()
    return
  }
  dragKey.value = section
  event.dataTransfer?.setData('text/plain', section)
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}

function onDragOver(event: DragEvent, section: SectionKey) {
  if (!dragKey.value || dragKey.value === section) return
  // 只有 preventDefault 的 dragover 才允许 drop；这里只在拖拽模块时拦截，避免影响输入框里的文本拖放。
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  dropKey.value = section
}

function onDrop(event: DragEvent, section: SectionKey) {
  event.preventDefault()
  const from = moduleCards.value.findIndex((card) => card.key === dragKey.value)
  const to = moduleCards.value.findIndex((card) => card.key === section)
  dragKey.value = ''
  dropKey.value = ''
  if (from < 0 || to < 0) return
  layout.value = reorderSections(layout.value, from, to)
}

function onDragEnd() {
  dragKey.value = ''
  dropKey.value = ''
}

function addItem(section: SectionKey) {
  if (readonly.value) return
  items.value = addSectionItem(items.value, section, localItemId())
}

function deleteItem(itemId: string) {
  if (readonly.value) return
  items.value = removeItemById(items.value, itemId)
}

function shiftItem(itemId: string, direction: -1 | 1) {
  if (readonly.value) return
  items.value = moveItem(items.value, itemId, direction)
}

function setVisible(itemId: string, value: boolean) {
  if (readonly.value) return
  items.value = toggleItemVisible(items.value, itemId, value)
}

function addBullet(item: ResumeItem) {
  item.data.bullets = [...bulletsOf(item), '']
}

function removeBullet(item: ResumeItem, index: number) {
  item.data.bullets = bulletsOf(item).filter((_, bulletIndex) => bulletIndex !== index)
}

function setBullet(item: ResumeItem, index: number, value: string) {
  item.data.bullets = bulletsOf(item).map((bullet, bulletIndex) => (bulletIndex === index ? value : bullet))
}

/**
 * 技能文本整体写回 text 字段。
 * 不每次按键都拆成 skills 数组：拆分结果会吞掉正在输入的顿号/空格，光标会跳；
 * 后端投影同时接受 text 与 skills，用 text 保存不影响渲染。
 */
function setSkillText(item: ResumeItem, value: string) {
  item.data.text = value
  delete item.data.skills
}

function itemSummary(item: ResumeItem, key: SectionKey): string {
  const value = (field: unknown) => (typeof field === 'string' ? field.trim() : '')
  if (key === 'experience') return value(item.data.title) || value(item.data.organization) || '未填写职位 / 公司'
  if (key === 'projects') return value(item.data.name) || '未填写项目名称'
  if (key === 'education') return value(item.data.school) || '未填写学校'
  if (key === 'honors') return value(item.data.title) || '未填写荣誉名称'
  if (key === 'summary') return value(item.data.text).slice(0, 28) || '尚未填写个人简介'
  if (key === 'skills') return skillTextOf(item) || '尚未填写技能'
  return '未命名条目'
}

/* ---------------- 时间区间：年月选择器 + 至今 ----------------
 * 旧数据只有 period 字符串，新交互拆成 start/end 两个 YYYY-MM；每次改动都回写 period，
 * 后端投影与模板不需要知道选择器细节。
 */
function toMonth(value: unknown): string {
  const text = typeof value === 'string' ? value.trim() : ''
  if (!text) return ''
  if (/至今|现在|present/i.test(text)) return '至今'
  const match = text.match(/(\d{4})[.\-/年]?\s*(\d{1,2})?/)
  if (!match) return ''
  return `${match[1]}-${String(match[2] || '01').padStart(2, '0')}`
}

function splitPeriod(item: ResumeItem): [string, string] {
  const raw = typeof item.data.period === 'string' ? item.data.period : ''
  const parts = raw.split(/[–—~]|至/).map((part) => part.trim()).filter(Boolean)
  return [toMonth(parts[0] || ''), toMonth(parts[1] || '')]
}

function itemStart(item: ResumeItem): string {
  const stored = typeof item.data.start === 'string' ? item.data.start : ''
  return stored || splitPeriod(item)[0]
}

function itemEnd(item: ResumeItem): string {
  const stored = typeof item.data.end === 'string' ? item.data.end : ''
  return stored || splitPeriod(item)[1]
}

function formatPeriod(start: string, end: string): string {
  const text = (value: string) => (value === '至今' ? '至今' : value.replace('-', '.'))
  return [start, end].filter(Boolean).map(text).join(' – ')
}

function syncPeriod(item: ResumeItem) {
  item.data.period = formatPeriod(itemStart(item), itemEnd(item))
}

function setItemStart(item: ResumeItem, value: string | null) {
  item.data.start = value || ''
  syncPeriod(item)
}

function setItemEnd(item: ResumeItem, value: string | null) {
  item.data.end = value || ''
  syncPeriod(item)
}

function setItemCurrent(item: ResumeItem, value: boolean) {
  item.data.end = value ? '至今' : ''
  syncPeriod(item)
}

// 任何本地改动（含照片、要点、模板选择）都走同一个防抖保存；回填服务端快照时跳过。
watch(
  [items, layout],
  () => {
    if (hydrating) return
    scheduleSave()
  },
  { deep: true },
)

watch(selectedVersionId, (next, previous) => {
  // previous 为空是首次加载；loadResume 已自行回填，避免重复同步。
  if (!previous || next === previous) return
  syncEditorState(activeVersion.value)
  saveError.value = ''
  saveNotice.value = ''
  saveRetryable.value = false
})

onMounted(async () => {
  void loadTemplates()
  // 编辑页使用 /resumes/:id 路由参数；直接访问 /resumes 由列表页负责，不在编辑器里兜底选简历。
  const id = typeof route.params.id === 'string' ? route.params.id : ''
  if (!id) {
    await router.replace('/resumes')
    return
  }
  await loadResume(
    id,
    typeof route.query.version_id === 'string' ? route.query.version_id : undefined,
    typeof route.query.item_id === 'string' ? route.query.item_id : undefined,
  )
})

onBeforeUnmount(() => {
  if (saveTimer !== null) {
    window.clearTimeout(saveTimer)
    saveTimer = null
  }
  // 离开页面前把防抖中的最后一次编辑发出去；请求带整体替换 + revision 锁，失败也不会破坏数据。
  if (dirty && state.value === 'success' && activeVersion.value?.status === 'draft') void save()
})
</script>

<template>
  <section class="resume-page">
    <!-- 页面只保留「简历编写 + 简历预览」：标题/统计/导出/完成度/版本确认都移除。 -->
    <div class="editor-backbar">
      <el-button text size="small" @click="goBack">← 返回</el-button>
    </div>

    <div v-if="state === 'loading'" class="panel panel-pad loading-card" aria-live="polite">
      <p class="muted">简历加载中…</p>
      <div class="skeleton"></div>
      <div class="skeleton short"></div>
    </div>

    <el-alert v-else-if="state === 'error'" class="page-error" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="retry">{{ resumeId ? '重新加载' : '重试' }}</el-button>
    </el-alert>

    <template v-else-if="resume && activeVersion">
      <!-- 窄屏只有一栏：切换按钮代替两个窄栏并排（规范 §5.2 第 6 条）。 -->
      <div class="pane-switch" role="group" aria-label="编辑与预览切换">
        <button type="button" class="pane-btn" :class="{ 'is-active': pane === 'edit' }" :aria-pressed="pane === 'edit'" @click="pane = 'edit'">编辑</button>
        <button type="button" class="pane-btn" :class="{ 'is-active': pane === 'preview' }" :aria-pressed="pane === 'preview'" @click="pane = 'preview'">预览</button>
      </div>

      <div class="workbench" :class="`pane-${pane}`">
        <div class="editor-col">
          <div class="editor-panel-head">
            <strong>简历内容</strong>
            <el-button text size="small" :disabled="readonly" @click="moduleManagerOpen = true">模块管理</el-button>
          </div>
          <p v-if="saveError" class="alert-line" role="alert">
            {{ saveError }}
            <el-button v-if="saveRetryable" text size="small" @click="save">重试保存</el-button>
          </p>
          <p v-if="readonly" class="readonly-hint">已确认版本只读；当前页只用于查看，不能保存修改。</p>

          <section class="card basics-card" aria-labelledby="section-basics">
            <header class="section-head">
              <div>
                <h2 id="section-basics">基础信息</h2>
                <p>姓名必填；其余字段在「管理字段」里打开或关闭，隐藏不会清空内容。</p>
              </div>
              <el-button size="small" :disabled="readonly" @click="fieldManagerOpen = true">管理字段</el-button>
            </header>

            <div class="basics-body">
              <div class="photo-field">
                <div class="photo-frame">
                  <img v-if="photoUrl" :src="photoUrl" alt="简历照片" />
                  <span v-else class="photo-placeholder">照片</span>
                </div>
                <div class="photo-actions">
                  <el-button size="small" :loading="photoBusy" :disabled="readonly" @click="pickPhoto">{{ photoUrl ? '更换照片' : '上传照片' }}</el-button>
                  <el-button v-if="photoUrl" text size="small" :disabled="readonly" @click="removePhoto">移除</el-button>
                </div>
                <input ref="photoInput" class="sr-only" type="file" :accept="PHOTO_ACCEPT" @change="onPhotoPicked" />
                <p v-if="photoErrorText" class="field-error" role="alert">{{ photoErrorText }}</p>
                <p v-else class="photo-hint">竖版 · JPG / PNG / WebP · 自动压缩</p>
              </div>

              <div v-if="basicsItem" class="field-grid">
                <div v-for="field in shownFields" :key="field.key" class="field-card">
                  <div class="field-card-head">
                    <span class="field-name">{{ field.label }}</span>
                    <span v-if="field.labelToggle" class="label-toggle">
                      <el-switch
                        :model-value="basicsFields[field.key].label"
                        size="small"
                        :disabled="readonly"
                        :aria-label="`预览中显示「${field.label}」标签`"
                        @update:model-value="onToggleFieldLabel(field.key, Boolean($event))"
                      />
                      <span class="label-toggle-text">标签</span>
                    </span>
                  </div>
                  <el-input
                    v-model="basicsItem.data[field.key]"
                    :type="field.inputType"
                    :maxlength="field.maxlength"
                    :disabled="readonly"
                    :placeholder="field.placeholder"
                    :aria-label="field.label"
                  />
                </div>
              </div>
            </div>
          </section>

          <article
            v-for="card in moduleCards"
            :id="`section-${card.key}`"
            :key="card.key"
            class="card module-card"
            :class="{ 'is-dragging': dragKey === card.key, 'is-drop-target': dropKey === card.key }"
            @dragover="onDragOver($event, card.key)"
            @drop="onDrop($event, card.key)"
          >
            <header class="module-head">
              <span
                class="drag-handle"
                :class="{ 'is-readonly': readonly }"
                :draggable="!readonly"
                title="拖动调整模块顺序（键盘用户可用右侧上移/下移）"
                aria-hidden="true"
                @dragstart="onDragStart($event, card.key)"
                @dragend="onDragEnd"
              >
                ⠿
              </span>
              <h2>{{ card.definition.title }}</h2>
              <span v-if="card.items.length" class="module-count">{{ card.items.length }} 条</span>
            </header>
            <p class="module-hint">{{ card.definition.hint }}</p>

            <p v-if="!card.items.length" class="module-empty">{{ card.definition.addLabel }}，内容会按模块顺序出现在预览里。</p>

            <article
              v-for="(item, itemIndex) in card.items"
              :id="`item-${item.id}`"
              :key="item.id"
              class="item-card"
              :class="{ 'is-hidden': !item.visible }"
            >
              <header class="item-head">
                <span class="item-index" aria-hidden="true">{{ itemIndex + 1 }}</span>
                <span class="item-summary">{{ itemSummary(item, card.key) }}</span>
                <span v-if="!item.visible" class="hidden-badge">已隐藏</span>
                <span class="item-ops">
                  <el-button text size="small" class="danger-text" :disabled="readonly" @click="deleteItem(item.id)">删除</el-button>
                </span>
              </header>

              <div v-if="card.key === 'experience'" class="fields item-fields">
                <label class="field"><span class="field-label">职位</span><el-input v-model="item.data.title" maxlength="60" :disabled="readonly" /></label>
                <label class="field"><span class="field-label">公司</span><el-input v-model="item.data.organization" maxlength="60" :disabled="readonly" /></label>
                <div class="field wide">
                  <span class="field-label">时间</span>
                  <div class="period-row">
                    <el-date-picker type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="开始时间" :model-value="itemStart(item)" :disabled="readonly" aria-label="开始时间" @update:model-value="setItemStart(item, $event)" />
                    <span class="period-dash" aria-hidden="true">–</span>
                    <el-date-picker v-if="itemEnd(item) !== '至今'" type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="结束时间" :model-value="itemEnd(item)" :disabled="readonly" aria-label="结束时间" @update:model-value="setItemEnd(item, $event)" />
                    <span v-else class="period-current">至今</span>
                    <el-checkbox :model-value="itemEnd(item) === '至今'" :disabled="readonly" @update:model-value="setItemCurrent(item, Boolean($event))">至今</el-checkbox>
                  </div>
                </div>
                <div class="field wide">
                  <span class="field-label">工作描述</span>
                  <el-input v-model="item.data.description" type="textarea" :rows="3" maxlength="800" :disabled="readonly" placeholder="写清职责、关键动作与结果，不要只复述岗位职责" />
                </div>
              </div>

              <div v-else-if="card.key === 'projects'" class="fields item-fields">
                <label class="field"><span class="field-label">项目名称</span><el-input v-model="item.data.name" maxlength="60" :disabled="readonly" /></label>
                <label class="field wide"><span class="field-label">技术栈</span><el-input v-model="item.data.tech" maxlength="120" :disabled="readonly" placeholder="用顿号分隔，例如 Vue、FastAPI、SQLite" /></label>
                <div class="field wide">
                  <span class="field-label">时间</span>
                  <div class="period-row">
                    <el-date-picker type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="开始时间" :model-value="itemStart(item)" :disabled="readonly" aria-label="开始时间" @update:model-value="setItemStart(item, $event)" />
                    <span class="period-dash" aria-hidden="true">–</span>
                    <el-date-picker v-if="itemEnd(item) !== '至今'" type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="结束时间" :model-value="itemEnd(item)" :disabled="readonly" aria-label="结束时间" @update:model-value="setItemEnd(item, $event)" />
                    <span v-else class="period-current">至今</span>
                    <el-checkbox :model-value="itemEnd(item) === '至今'" :disabled="readonly" @update:model-value="setItemCurrent(item, Boolean($event))">至今</el-checkbox>
                  </div>
                </div>
                <label class="field wide">
                  <span class="field-label">项目描述</span>
                  <el-input v-model="item.data.description" type="textarea" :rows="3" maxlength="800" :disabled="readonly" placeholder="写清项目背景、你负责的部分、技术难点与结果" />
                </label>
              </div>

              <div v-else-if="card.key === 'education'" class="fields item-fields">
                <label class="field"><span class="field-label">学校</span><el-input v-model="item.data.school" maxlength="80" :disabled="readonly" /></label>
                <label class="field"><span class="field-label">学历</span><el-input v-model="item.data.degree" maxlength="40" :disabled="readonly" placeholder="本科 / 硕士" /></label>
                <label class="field"><span class="field-label">专业</span><el-input v-model="item.data.major" maxlength="60" :disabled="readonly" /></label>
                <div class="field wide">
                  <span class="field-label">时间</span>
                  <div class="period-row">
                    <el-date-picker type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="开始时间" :model-value="itemStart(item)" :disabled="readonly" aria-label="开始时间" @update:model-value="setItemStart(item, $event)" />
                    <span class="period-dash" aria-hidden="true">–</span>
                    <el-date-picker v-if="itemEnd(item) !== '至今'" type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="结束时间" :model-value="itemEnd(item)" :disabled="readonly" aria-label="结束时间" @update:model-value="setItemEnd(item, $event)" />
                    <span v-else class="period-current">至今</span>
                    <el-checkbox :model-value="itemEnd(item) === '至今'" :disabled="readonly" @update:model-value="setItemCurrent(item, Boolean($event))">至今</el-checkbox>
                  </div>
                </div>
              </div>

              <div v-else-if="card.key === 'honors'" class="fields item-fields">
                <label class="field"><span class="field-label">荣誉 / 证书</span><el-input v-model="item.data.title" maxlength="80" :disabled="readonly" /></label>
                <label class="field wide"><span class="field-label">说明</span><el-input v-model="item.data.description" maxlength="120" :disabled="readonly" placeholder="选填：颁发机构或说明" /></label>
                <div class="field wide">
                  <span class="field-label">时间</span>
                  <div class="period-row">
                    <el-date-picker type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="开始时间" :model-value="itemStart(item)" :disabled="readonly" aria-label="开始时间" @update:model-value="setItemStart(item, $event)" />
                    <span class="period-dash" aria-hidden="true">–</span>
                    <el-date-picker v-if="itemEnd(item) !== '至今'" type="month" format="YYYY.MM" value-format="YYYY-MM" placeholder="结束时间" :model-value="itemEnd(item)" :disabled="readonly" aria-label="结束时间" @update:model-value="setItemEnd(item, $event)" />
                    <span v-else class="period-current">至今</span>
                    <el-checkbox :model-value="itemEnd(item) === '至今'" :disabled="readonly" @update:model-value="setItemCurrent(item, Boolean($event))">至今</el-checkbox>
                  </div>
                </div>
              </div>

              <div v-else-if="card.key === 'summary'" class="fields item-fields">
                <label class="field wide">
                  <span class="field-label">个人简介</span>
                  <el-input v-model="item.data.text" type="textarea" :rows="4" maxlength="500" show-word-limit :disabled="readonly" placeholder="2–3 句话，只写能被核对的事实" />
                </label>
              </div>

              <div v-else-if="card.key === 'skills'" class="fields item-fields">
                <label class="field wide">
                  <span class="field-label">技能清单</span>
                  <el-input
                    :model-value="skillTextOf(item)"
                    maxlength="200"
                    :disabled="readonly"
                    placeholder="Python、FastAPI、SQL"
                    @update:model-value="setSkillText(item, $event)"
                  />
                </label>
              </div>
            </article>

            <el-button
              v-if="card.definition.multiple || !card.items.length"
              text
              size="small"
              class="add-item"
              :disabled="readonly"
              @click="addItem(card.key)"
            >
              ＋ {{ card.definition.addLabel }}
            </el-button>
          </article>

          <p v-if="!layout.sectionOrder.length" class="module-empty-hint">还没有模块；点右上角「模块管理」添加个人简介、工作经历等模块。</p>
        </div>

        <div v-if="activeVersion" class="preview-col" role="complementary" aria-label="简历实时预览">
          <!-- 右栏只保留实时预览；保存状态在预览顶部轻量提示，不做页头统计。 -->
          <div class="preview-bar">
            <p class="preview-title">
              <span class="preview-label">实时预览</span>
              <span class="preview-note">A4 · {{ previewPages }} 页 · 页边距 {{ studioOptions.marginMm }}mm</span>
            </p>
            <span class="preview-actions">
              <el-button size="small" :disabled="readonly || !templates.length" @click="openTemplatePicker">模板</el-button>
              <span class="zoom-control" role="group" aria-label="预览缩放">
                <el-button size="small" :disabled="previewZoom <= 0.5" aria-label="缩小预览" @click="zoomBy(-0.1)">−</el-button>
                <span class="zoom-value">{{ Math.round(previewZoom * 100) }}%</span>
                <el-button size="small" :disabled="previewZoom >= 2" aria-label="放大预览" @click="zoomBy(0.1)">＋</el-button>
              </span>
              <span class="save-hint" role="status" aria-live="polite">{{ saveStatusText || '自动保存' }}</span>
            </span>
          </div>

          <div class="preview-shell">
            <LivePreview
              :version-id="activeVersion.id"
              :items="saveItems"
              :template-version-id="layout.templateVersionId"
              :font-size="studioOptions.fontSize"
              :font-family="studioOptions.fontFamily"
              :line-height="studioOptions.lineHeight"
              :margin-mm="studioOptions.marginMm"
              :zoom="previewZoom"
              @pages="onPreviewPages"
            />
          </div>
        </div>
      </div>
    </template>

    <!-- 编辑页换模板：选择结果写回 layout，自动保存。 -->
    <TemplatePicker
      v-model="pickerVisible"
      v-model:selected="pickerSelected"
      :templates="templates"
      title="更换简历模板"
      confirm-text="使用这套模板"
      @confirm="onTemplatePicked"
    />

    <!-- 字段管理：一个入口完成添加/移除，字段卡上不再放「移除」按钮。 -->
    <el-dialog v-model="fieldManagerOpen" title="管理字段" width="min(420px, 92vw)">
      <ul class="field-manager">
        <li v-for="field in BASIC_FIELDS" :key="field.key" class="field-manager-row">
          <span class="field-manager-text">
            <strong>{{ field.label }}</strong>
            <small>{{ field.placeholder }}</small>
          </span>
          <el-switch
            :model-value="basicsFields[field.key].show"
            :disabled="readonly || !field.removable"
            :aria-label="`显示${field.label}`"
            @update:model-value="toggleManagedField(field.key, Boolean($event))"
          />
        </li>
      </ul>
      <p class="muted field-manager-hint">姓名固定显示；关闭字段只隐藏、不清空已填内容，随时可以重新打开。</p>
      <template #footer>
        <el-button @click="fieldManagerOpen = false">完成</el-button>
      </template>
    </el-dialog>

    <!-- 编辑页模板选择：只改 layout.template_version_id，自动保存后生效。 -->
    <TemplatePicker
      v-model="pickerVisible"
      v-model:selected="pickerSelected"
      :templates="templates"
      title="换一套简历模板"
      confirm-text="使用这套模板"
      @confirm="onPickTemplate"
    />

    <!-- 模块管理：列表可拖拽排序、可删除，底部添加未添加的模块（参考用户给的图 4）。 -->
    <el-dialog v-model="moduleManagerOpen" title="模块管理" width="min(460px, 92vw)">
      <p class="module-manager-hint">拖动模块调整顺序</p>
      <ul v-if="moduleCards.length" class="module-manager">
        <li
          v-for="card in moduleCards"
          :key="card.key"
          class="module-manager-row"
          :class="{ 'is-drop-target': dropKey === card.key }"
          :draggable="!readonly"
          @dragstart="onDragStart($event, card.key)"
          @dragend="onDragEnd"
          @dragover="onDragOver($event, card.key)"
          @drop="onDrop($event, card.key)"
        >
          <span class="drag-handle" :class="{ 'is-readonly': readonly }" aria-hidden="true">⠿</span>
          <span class="module-manager-name">{{ card.definition.title }}</span>
          <el-button text size="small" class="danger-text" :disabled="readonly" aria-label="删除模块" @click="removeModule(card.key)">删除模块</el-button>
        </li>
      </ul>
      <p v-else class="muted">还没有模块。</p>

      <div v-if="availableModules.length && !readonly" class="module-manager-add">
        <p class="field-label">添加新模块</p>
        <div class="row wrap">
          <el-button v-for="key in availableModules" :key="key" size="small" @click="addModule(key)">＋ {{ SECTION_DEFINITIONS[key].title }}</el-button>
        </div>
      </div>
      <p v-else-if="!availableModules.length" class="muted">所有模块都已添加。</p>
      <template #footer>
        <el-button @click="moduleManagerOpen = false">完成</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
/*
 * 简历工作台视觉：证据工作室 / Achromatic ledger。
 *
 * 为什么几乎没有颜色字面量：颜色只在 tokens.css 定义一次（纸面、墨色、结构线、证据蓝、
 * 确认绿、提醒棕），页面只消费语义变量；旧绿系（#28664f 等）在本轮全部淘汰。
 * 布局依据设计规范 §5.2：编辑区与预览区约 0.9fr : 1.1fr、间距 24px；≤900px 切换单栏，
 * 不让两块内容各缩成一条窄缝。
 */
/* 编辑页 = 视口高度工作台：页头固定，下面左右两栏各自滚动；右栏只放实时预览。 */
.resume-page {
  display: flex;
  flex-direction: column;
  /* 编辑页尽量铺满：借用左右内边距各 16px，避免工作台被外层留白压小。 */
  width: calc(100% + 32px);
  margin-left: -16px;
  height: calc(100vh - 60px);
  min-height: 560px;
}

/* 左上角返回：不占页头，只保留一个轻量导航按钮。 */
.editor-backbar {
  flex: 0 0 auto;
  margin-bottom: 8px;
}

.editor-backbar :deep(.el-button) {
  padding-left: 0;
}

.workbench {
  flex: 1 1 auto;
  display: grid;
  grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr);
  gap: 24px;
  align-items: stretch;
  min-height: 0;
}

.editor-col {
  display: grid;
  /* 轨道显式 minmax(0,1fr)：默认的 auto 轨道会被卡片 min-content 撑宽，
     390px 下会把编辑区整体推出视口（实测 432px），容器查询也就永远命中不了窄屏规则。 */
  grid-template-columns: minmax(0, 1fr);
  gap: 0;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  align-content: start;
  padding: 0 24px 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  /* 编辑栏宽度随视口变化很大（901–1150px 时只有约 300px）：
     用容器查询决定内部字段排几列，而不是按视口猜宽度。 */
  container-type: inline-size;
}

/* 单个大盒子：模块之间只用横线分隔，不再每个模块一张卡片。 */
.editor-panel-head {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 0;
  border-bottom: 1px solid var(--line);
  background: var(--surface);
}

.editor-panel-head strong {
  font-size: 13px;
  color: var(--muted);
}

.module-manage-hint {
  margin-left: auto;
  color: var(--muted);
  font-size: 12px;
}

/* 模块管理弹窗标题下的拖动提示。 */
.module-manager-hint {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 12px;
}

.editor-col > .card {
  padding: 22px 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}

.editor-col > .card + .card {
  border-top: 1px solid var(--line);
}

.module-empty-hint {
  margin: 16px 0 0;
  color: var(--muted);
  font-size: 12px;
}

/* 页头右侧操作区：概况读数 + 导出入口，窄屏换行不挤压标题。 */
.head-actions { display: flex; align-items: center; justify-content: flex-end; gap: 16px; flex-wrap: wrap; }
.back-link { margin-bottom: 6px; font-size: 12px; }
.back-link a { color: var(--muted); }
.back-link a:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 3px; }

/* 编辑卡片 = 白纸面板：结构线 + 12px 圆角，静止态不加阴影（规范 §3）。 */
.card {
  padding: 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.head-badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}

.head-template {
  color: var(--muted);
  font-size: 13px;
}

.save-status {
  color: var(--muted);
  font-size: 12px;
}

/* 概况用竖线分隔的紧凑读数：不进卡片、不做 KPI 大数字，避免和工作台抢注意力。 */
.head-stats {
  display: flex;
  flex-wrap: wrap;
  margin: 0;
  padding: 0;
}

.head-stats .stat {
  padding: 0 20px;
  border-left: 1px solid var(--line);
}

.head-stats .stat:first-child {
  padding-left: 0;
  border-left: 0;
}

.head-stats dt {
  color: var(--muted);
  font-size: 12px;
}

.head-stats dd {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.head-stats dd small {
  margin-left: 2px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}

.completion-hint {
  margin: -8px 0 20px;
  color: var(--warn);
  font-size: 13px;
}

/* ---- 空态：三步是真实顺序，编号有意义；不是装饰性序号 ---- */
.empty-card {
  max-width: 720px;
  padding: 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.steps {
  display: grid;
  gap: 16px;
  margin: 0 0 24px;
  padding: 0;
  list-style: none;
}

.step {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.step-no {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border: 1px solid var(--line);
  border-radius: 50%;
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.step strong {
  display: block;
  font-size: 14px;
  font-weight: 600;
}

.step p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
}

.empty-form {
  display: flex;
  align-items: flex-end;
  gap: 12px;
}

.empty-field {
  display: grid;
  flex: 1;
  gap: 6px;
}

.empty-foot {
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 12px;
}

/* 加载态保留结构（骨架条），错误态就地说明并可重试。 */
.loading-card p {
  margin: 0 0 4px;
  font-size: 13px;
}

/* ---- 编辑区状态条 ---- */
.alert-line {
  margin: 0;
  padding: 10px 14px;
  border: 1px solid #e3b8b4;
  border-radius: var(--radius-sm);
  background: #fdf1f0;
  color: #8e302d;
  font-size: 13px;
}

.readonly-hint {
  margin: 0;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  background: var(--state-info-bg);
  color: var(--accent);
  font-size: 13px;
}

.danger-text {
  color: #8e302d;
}

/* shortcut: 共享样式缺口——styles/element-plus.css 只把禁用态背景改成浅灰，
   Element 的 primary 禁用文字仍是白色，禁用按钮的标签几乎看不见。
   需要 Lead 在 element-plus.css 补 `.el-button.is-disabled { color: var(--muted) }` 后删除本条。 */
.resume-page :deep(.el-button.is-disabled) {
  color: var(--muted);
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.section-head h2 {
  font-size: var(--font-size-section);
  font-weight: 600;
}

.section-head p {
  margin-top: 4px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
}

/* ---- 基础信息：照片固定方形，字段模块化 ---- */
.basics-body {
  display: grid;
  grid-template-columns: 132px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.photo-field {
  display: grid;
  gap: 8px;
}

.photo-frame {
  display: grid;
  width: 96px;
  height: 128px;
  place-items: center;
  overflow: hidden;
  border: 1px dashed var(--control-line);
  border-radius: var(--radius-sm);
  background: var(--ground);
}

/* 用 contain 而不是 cover：证件照常见的竖版/半身照不会被方形框裁掉头肩。 */
.photo-frame img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: var(--surface);
}

.photo-placeholder {
  color: var(--muted);
  font-size: 12px;
}

.photo-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.photo-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.45;
}

.field-error {
  margin: 0;
  color: #8e302d;
  font-size: 12px;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-content: start;
  gap: 12px;
}

/* 基础信息整体缩小字号、放宽卡片间距：字段多时一屏能看更多，也不至于挤在一起。 */
.basics-card .section-head {
  margin-bottom: 22px;
}

.basics-card .section-head p {
  font-size: 12px;
}

.basics-card .field-grid {
  gap: 16px;
}

.basics-card .field-card {
  gap: 9px;
  padding: 14px;
}

.basics-card .field-name {
  font-size: 12px;
}

.basics-card :deep(.el-input__inner) {
  font-size: 13px;
}

.basics-card .label-toggle-text {
  font-size: 11px;
}

/* 管理字段弹窗：一行一个字段，开关控制是否显示；姓名固定显示所以禁用。 */
.field-manager {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.field-manager-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 2px;
  border-bottom: 1px solid var(--line);
}

.field-manager-row:last-child {
  border-bottom: 0;
}

.field-manager-text {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.field-manager-text strong {
  font-size: 13px;
  font-weight: 600;
}

.field-manager-text small {
  color: var(--muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.field-manager-hint {
  margin: 14px 0 0;
  font-size: 12px;
  line-height: 1.55;
}

/* 单个字段卡：浅灰底把「字段」和「字段里的输入框」分成两层，不靠彩色。 */
.field-card {
  display: grid;
  gap: 7px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--ground);
}

.field-card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

/* 中文字段名可以被任意断行，必须禁止收缩，否则「求职意向」会被挤成一字一行。 */
.field-name {
  flex: 0 0 auto;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}

.label-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: auto;
}

.label-toggle-text {
  color: var(--muted);
  font-size: 12px;
}

.field-remove {
  margin-left: auto;
}

.label-toggle + .field-remove {
  margin-left: 0;
}

.all-fields-hint {
  grid-column: 1 / -1;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

/* ---- 模块卡片：手柄在左，顺序操作在右；拖拽与上下移是同一件事的两个入口 ---- */
.module-card {
  transition: border-color 160ms ease, background 160ms ease;
}

.module-card.is-dragging {
  opacity: 0.45;
}

.module-card.is-drop-target {
  border-color: var(--accent);
  background: var(--state-info-bg);
  box-shadow: inset 0 0 0 1px var(--accent);
}

.module-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.drag-handle {
  display: grid;
  width: 26px;
  height: 26px;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--soft);
  color: var(--muted);
  font-size: 14px;
  cursor: grab;
  user-select: none;
}

.drag-handle:hover {
  background: var(--line);
}

.drag-handle:active {
  cursor: grabbing;
}

.drag-handle.is-readonly {
  cursor: not-allowed;
  opacity: 0.45;
}

.module-head h2 {
  font-size: var(--font-size-section);
  font-weight: 600;
}

.module-count {
  padding: 1px 7px;
  border-radius: var(--radius-pill);
  background: var(--soft);
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.module-ops {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px;
  margin-left: auto;
}

.module-hint {
  margin: 6px 0 16px 34px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
}

.module-empty {
  margin: 0;
  padding: 20px;
  border: 1px dashed var(--control-line);
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.add-item {
  margin-top: 12px;
  color: var(--ink);
  font-weight: 600;
}

/* 时间区间：两个年月选择器 + 至今开关；窄栏自动换行。 */
.period-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.period-row :deep(.el-date-editor) {
  flex: 1 1 130px;
  width: auto;
  min-width: 118px;
}

.period-dash {
  color: var(--muted);
  font-size: 13px;
}

.period-current {
  color: var(--muted);
  font-size: 13px;
}

/* 条目是模块里的次级面板：再降一层底色，长表单里也能看出层级。 */
.item-card {
  display: grid;
  /* 轨道显式 minmax(0,1fr)：默认 auto 轨道会被条目内容（长文本/输入框）撑出卡片，
     390px 下实测溢出 24px。 */
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  scroll-margin-top: 24px;
}

.item-card + .item-card {
  margin-top: 12px;
}

.item-card:target {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--state-info-bg);
}

.item-card.is-hidden {
  border-style: dashed;
  background: var(--ground);
}

.item-card.is-hidden .item-fields {
  opacity: 0.55;
}

.item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.item-index {
  display: grid;
  flex: 0 0 22px;
  height: 22px;
  place-items: center;
  border-radius: var(--radius-pill);
  background: var(--soft);
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.item-summary {
  overflow: hidden;
  min-width: 0;
  color: var(--ink);
  font-size: 13px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.hidden-badge {
  padding: 1px 7px;
  border-radius: var(--radius-pill);
  background: var(--state-warn-bg);
  color: var(--warn);
  font-size: 12px;
}

.item-ops {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px;
  margin-left: auto;
}

.fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.field {
  display: grid;
  gap: 6px;
  font-size: 13px;
}

.wide {
  grid-column: 1 / -1;
}

.bullet-list {
  display: grid;
  gap: 8px;
  margin-bottom: 6px;
}

.bullet-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}

.module-add {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 6px 0 2px;
}

.add-module-btn {
  border-style: dashed;
}

/* 模块管理弹窗（参考用户图 4）：一行一个模块，拖拽手柄 + 名称 + 上移/下移 + 删除。 */
.module-manager { display: grid; gap: 2px; margin: 0; padding: 0; list-style: none; }

.module-manager-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 10px;
  border-radius: var(--radius-sm);
  background: var(--surface);
}

.module-manager-row:hover { background: var(--soft); }
.module-manager-row.is-drop-target { outline: 2px solid var(--accent); outline-offset: -2px; }
.module-manager-name { flex: 1 1 auto; min-width: 0; font-size: 14px; overflow-wrap: anywhere; }
.module-manager-add { margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--line); display: grid; gap: 8px; }
.module-manager .drag-handle { cursor: grab; }

.module-add-hint {
  margin: 0;
  max-width: 46em;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
  text-align: center;
}

/* ---- 版本与确认：固定在编辑区底部，是页面最后一步 ---- */
.versions-card {
  margin-top: 4px;
}

.versions-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 20px;
}

.version-picker {
  display: grid;
  align-content: start;
  gap: 12px;
}

.version-select {
  width: 100%;
}

.version-list {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.version-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--ground);
  font-size: 13px;
}

.version-row.current {
  background: var(--state-info-bg);
  box-shadow: inset 2px 0 0 var(--accent);
}

.version-name {
  font-weight: 600;
}

.version-title {
  overflow: hidden;
  min-width: 0;
  color: var(--muted);
  white-space: nowrap;
  text-overflow: ellipsis;
}

/* 确认闸门用提醒底色：这是页面上唯一不可撤销的动作。 */
.confirm-box {
  display: grid;
  align-content: start;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--state-warn-bg);
}

.confirm-box h3 {
  color: var(--warn);
  font-size: 14px;
  font-weight: 600;
}

.confirm-box p {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.confirm-check {
  font-size: 13px;
  white-space: nowrap;
}

.confirm-done {
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--state-ok-bg);
  color: var(--positive) !important;
}

.confirm-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

/* ---- 预览区：右栏只放实时预览，固定一张 A4 高度；内容超过一页时由 LivePreview 内部滚动 ---- */
.preview-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
}

.preview-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  min-width: 0;
  flex: 0 0 auto;
}

.preview-title {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.preview-label {
  font-size: 13px;
  font-weight: 600;
}

/* 纸张信息只用真实参数（A4、页数、页边距）；页数由 LivePreview 按内容高度估算。 */
.preview-note {
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

/* 自动保存状态 + 模板入口：轻量操作，不抢预览和编辑的注意力。 */
.preview-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
  flex-wrap: wrap;
  justify-content: flex-end;
}

/* 缩放控制：按钮之间紧贴，百分比用等宽数字避免跳动。 */
.zoom-control {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.zoom-control :deep(.el-button + .el-button) {
  margin-left: 0;
}

.zoom-value {
  min-width: 38px;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.save-hint {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}
.template-option {
  flex: none;
  white-space: nowrap;
}

.preview-shell {
  flex: 1 1 auto;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

/* 窄屏切换：默认隐藏，≤900px 才出现，避免桌面多一个无意义的开关。 */
.pane-switch {
  display: none;
  gap: 4px;
  width: fit-content;
  margin-bottom: 16px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
}

.pane-btn {
  min-height: 32px;
  padding: 4px 16px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--muted);
  font-size: 13px;
}

.pane-btn:hover {
  background: var(--soft);
}

.pane-btn.is-active {
  background: var(--ink);
  color: #fff;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

@media (max-width: 900px) {
  /* 窄屏改回自然页面流：左右栏用「编辑/预览」切换，不再各占半屏滚动。 */
  .resume-page {
    height: auto;
    width: auto;
    margin-left: 0;
    min-height: 0;
  }

  .workbench {
    flex: none;
    grid-template-columns: minmax(0, 1fr);
  }

  /* 只留一栏：另一栏用 display:none 隐藏而不是卸载，预览继续按已保存内容渲染。 */
  .workbench.pane-edit .preview-col,
  .workbench.pane-preview .editor-col {
    display: none;
  }

  .editor-col {
    overflow: visible;
    padding: 0 16px 16px;
  }

  .preview-col {
    height: 70vh;
    min-height: 420px;
    padding-right: 0;
  }

  .versions-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .pane-switch {
    display: flex;
  }
}

/* 窄编辑栏：照片与字段上下排，两列字段改一列，版本/确认也改单列，
   否则「确认版本」「我已核对」会被压成一字一行。 */
@container (max-width: 480px) {
  .versions-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container (max-width: 420px) {
  .basics-body {
    grid-template-columns: minmax(0, 1fr);
  }

  .field-grid,
  .fields {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 680px) {
  /* 手机把标题与概况读数分成上下两块：并排会把标题挤成两行、计数挤成一条缝。 */
  .page-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 12px;
  }

  h1 {
    font-size: var(--font-size-page-title-mobile);
  }

  .head-stats {
    width: 100%;
  }

  .head-stats .stat {
    flex: 1;
    padding: 0 12px;
  }

  .empty-card {
    padding: 20px;
  }

  .empty-form {
    flex-direction: column;
    align-items: stretch;
  }

  .basics-body {
    grid-template-columns: minmax(0, 1fr);
  }

  .field-grid,
  .fields {
    grid-template-columns: minmax(0, 1fr);
  }

  .module-hint {
    margin-left: 0;
  }

  .card {
    padding: 20px;
  }
}

@media (max-width: 390px) {
  .item-head {
    align-items: flex-start;
  }

  .item-ops {
    margin-left: 0;
  }

  .module-ops {
    width: 100%;
    margin-left: 0;
  }

  .card {
    padding: 16px;
  }
}
</style>
