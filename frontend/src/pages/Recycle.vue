<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElEmpty, ElMessage, ElMessageBox, ElSkeleton, ElTag } from 'element-plus'
import { groupRecycleItems, recycleErrorText, remainingDays, remainingText, type RecycleItem, type RecycleRow } from './recycle'

/**
 * 回收站页：软删除的简历/岗位/文件在这里恢复或彻底删除。
 * 彻底删除不可逆，必须二次确认；被投递等数据引用时后端返回 400 object_in_use，
 * 这里把业务码翻译成可操作的中文，而不是只显示英文码。
 */
type State = 'loading' | 'empty' | 'error' | 'success'

const state = ref<State>('loading')
const error = ref('')
const actionError = ref('')
const items = ref<RecycleItem[]>([])
const busyKey = ref('')
const busyAction = ref<'' | 'restore' | 'purge'>('')

const groups = computed(() => groupRecycleItems(items.value))
const total = computed(() => groups.value.reduce((sum, group) => sum + group.items.length, 0))

/** 解析后端错误体；detail.message 与 code 相同时退回兜底文案。 */
async function readError(response: Response, fallback: string) {
  try {
    const body = await response.json()
    const code = typeof body?.detail?.code === 'string' ? body.detail.code : ''
    const text = typeof body?.detail?.message === 'string' ? body.detail.message : ''
    return recycleErrorText(code, text && text !== code ? text : fallback)
  } catch {
    return fallback
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  actionError.value = ''
  try {
    const response = await fetch('/api/recycle-bin')
    if (!response.ok) throw new Error(await readError(response, '回收站加载失败，请检查网络后重试'))
    const body = await response.json()
    // 契约是 { items: [...] }；同时容忍直接返回数组或字段缺失。
    items.value = Array.isArray(body) ? body : Array.isArray(body?.items) ? body.items : []
    // 用分组后的数量判断空态：全部条目缺 kind/id 时也要显示“回收站是空的”。
    state.value = groups.value.length ? 'success' : 'empty'
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '回收站加载失败'
  }
}

function itemKey(item: RecycleRow) {
  return `${item.kind}/${item.id}`
}

function isBusy(item: RecycleRow, action: 'restore' | 'purge') {
  return busyKey.value === itemKey(item) && busyAction.value === action
}

async function restore(item: RecycleRow) {
  if (busyKey.value) return
  busyKey.value = itemKey(item)
  busyAction.value = 'restore'
  actionError.value = ''
  try {
    const response = await fetch(`/api/recycle-bin/${item.kind}/${item.id}/restore`, { method: 'POST' })
    if (!response.ok) throw new Error(await readError(response, '恢复失败，请稍后重试'))
    ElMessage.success('已恢复')
    await load()
  } catch (cause) {
    actionError.value = cause instanceof Error ? cause.message : '恢复失败'
  } finally {
    busyKey.value = ''
    busyAction.value = ''
  }
}

async function purge(item: RecycleRow) {
  if (busyKey.value) return
  try {
    // 彻底删除不可逆：必须让用户看清对象名称并再点一次。
    await ElMessageBox.confirm(`「${item.title || '未命名'}」将被彻底删除，无法恢复。`, '彻底删除', {
      type: 'warning',
      confirmButtonText: '彻底删除',
      cancelButtonText: '取消',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  busyKey.value = itemKey(item)
  busyAction.value = 'purge'
  actionError.value = ''
  try {
    const response = await fetch(`/api/recycle-bin/${item.kind}/${item.id}/purge`, { method: 'POST' })
    if (!response.ok) throw new Error(await readError(response, '彻底删除失败，请稍后重试'))
    ElMessage.success('已彻底删除')
    await load()
  } catch (cause) {
    actionError.value = cause instanceof Error ? cause.message : '彻底删除失败'
  } finally {
    busyKey.value = ''
    busyAction.value = ''
  }
}

function formatDate(value?: string | null) {
  if (!value) return '未知'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '未知'
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

/** 到期时间缺失时明确写“有效期未知”，不拼成“未知 到期”。 */
function expiryText(item: RecycleItem) {
  const text = formatDate(item.expires_at)
  return text === '未知' ? '有效期未知' : `${text} 到期`
}

/** 剩余天数决定标签颜色：<=3 天提醒，<=0 天标红，缺失保持中性。 */
function daysType(item: RecycleItem): 'warning' | 'danger' | 'info' {
  const days = remainingDays(item.expires_at)
  if (days === null) return 'info'
  if (days <= 0) return 'danger'
  return days <= 3 ? 'warning' : 'info'
}

function daysText(item: RecycleItem) {
  return remainingText(remainingDays(item.expires_at))
}

onMounted(load)
</script>

<template>
  <section class="recycle">
    <header class="page-head">
      <div>
        <p class="kicker">回收站</p>
        <h1>删掉的东西，先在这里放一会儿</h1>
        <p class="lede">删除简历、岗位或文件后会先进入回收站；恢复后回到原列表，彻底删除则无法找回。</p>
      </div>
      <div class="head-actions">
        <el-tag v-if="state === 'success'" effect="plain" round>{{ total }} 项</el-tag>
        <el-button :disabled="state === 'loading'" @click="load">刷新</el-button>
      </div>
    </header>

    <el-alert v-if="actionError" class="action-alert" type="error" :closable="false" show-icon :title="actionError" />

    <el-skeleton v-if="state === 'loading'" :rows="5" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <el-empty v-else-if="state === 'empty'" description="回收站是空的。删除的简历、岗位和文件会出现在这里。">
      <el-button @click="load">刷新</el-button>
    </el-empty>

    <div v-else class="groups">
      <section v-for="group in groups" :key="group.kind" class="panel">
        <div class="group-head">
          <h2>{{ group.label }}</h2>
          <el-tag size="small" effect="plain" type="info">{{ group.items.length }} 项</el-tag>
        </div>
        <ul class="rows">
          <li v-for="item in group.items" :key="itemKey(item)" class="row">
            <div class="row-main">
              <strong>{{ item.title || '未命名' }}</strong>
              <small>删除于 {{ formatDate(item.deleted_at) }} · {{ expiryText(item) }}</small>
            </div>
            <el-tag :type="daysType(item)" effect="plain" size="small">{{ daysText(item) }}</el-tag>
            <div class="row-actions">
              <el-button
                size="small"
                :loading="isBusy(item, 'restore')"
                :disabled="!!busyKey && !isBusy(item, 'restore')"
                @click="restore(item)"
              >
                恢复
              </el-button>
              <el-button
                size="small"
                type="danger"
                plain
                :loading="isBusy(item, 'purge')"
                :disabled="!!busyKey && !isBusy(item, 'purge')"
                @click="purge(item)"
              >
                彻底删除
              </el-button>
            </div>
          </li>
        </ul>
      </section>
    </div>
  </section>
</template>

<style scoped>
.recycle { max-width: 980px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 22px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: 0.14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(24px, 3vw, 32px); line-height: 1.3; color: #1f2d26; }
.lede { margin: 10px 0 0; color: #5d6d63; max-width: 46em; line-height: 1.6; }
.head-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.action-alert { margin-bottom: 14px; }
.groups { display: grid; gap: 16px; }
.panel { padding: 18px 20px; border: 1px solid #dbe3dc; border-radius: 10px; background: #fbfdfb; }
.group-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
h2 { margin: 0; font-size: 16px; color: #22302a; }
.rows { list-style: none; margin: 0; padding: 0; }
.row { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 14px; padding: 13px 0; border-top: 1px solid #e4eae5; }
.row-main { display: grid; gap: 3px; min-width: 0; }
.row-main strong { color: #22302a; overflow-wrap: anywhere; }
.row-main small { color: #7a8a80; font-size: 12px; }
.row-actions { display: flex; gap: 8px; }
@media (max-width: 720px) {
  .page-head { flex-direction: column; }
  .row { grid-template-columns: minmax(0, 1fr) auto; }
  .row-actions { grid-column: 1 / -1; justify-content: flex-end; }
}
</style>
