<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElEmpty, ElMessage, ElMessageBox, ElSkeleton } from 'element-plus'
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

/**
 * 剩余天数标签：<=3 天（含已过期）用提醒色，其余中性。
 * 具体含义始终由 remainingText 的文字表达，颜色只做辅助。
 */
function daysPill(item: RecycleItem) {
  const days = remainingDays(item.expires_at)
  return days !== null && days <= 3 ? 'pill warn' : 'pill'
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
        <h1>回收站</h1>
        <p class="lede">删除简历、岗位或文件后会先进入回收站；恢复后回到原列表，彻底删除则无法找回。</p>
      </div>
      <div class="actions">
        <span v-if="state === 'success'" class="pill">{{ total }} 项</span>
        <el-button :disabled="state === 'loading'" @click="load">刷新</el-button>
      </div>
    </header>

    <el-alert v-if="actionError" class="action-alert" type="error" :closable="false" show-icon :title="actionError" />

    <el-skeleton v-if="state === 'loading'" :rows="5" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <section v-else-if="state === 'empty'" class="panel">
      <el-empty description="回收站是空的。删除的简历、岗位和文件会出现在这里。">
        <el-button @click="load">刷新</el-button>
      </el-empty>
    </section>

    <div v-else class="groups">
      <section v-for="group in groups" :key="group.kind" class="panel">
        <div class="panel-pad">
          <div class="panelhead">
            <h2>{{ group.label }}</h2>
            <span class="pill">{{ group.items.length }} 项</span>
          </div>
          <ul class="rows">
            <li v-for="item in group.items" :key="itemKey(item)" class="row">
              <div class="row-main">
                <strong>{{ item.title || '未命名' }}</strong>
                <small>删除于 {{ formatDate(item.deleted_at) }} · {{ expiryText(item) }}</small>
              </div>
              <span :class="daysPill(item)">{{ daysText(item) }}</span>
              <div class="row-actions">
                <el-button
                  size="small"
                  :loading="isBusy(item, 'restore')"
                  :disabled="!!busyKey && !isBusy(item, 'restore')"
                  :title="!!busyKey && !isBusy(item, 'restore') ? '另一条记录正在处理，完成后再操作' : ''"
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
                  :title="!!busyKey && !isBusy(item, 'purge') ? '另一条记录正在处理，完成后再操作' : ''"
                  @click="purge(item)"
                >
                  彻底删除
                </el-button>
              </div>
            </li>
          </ul>
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.action-alert { margin-bottom: 14px; }
.groups { display: grid; gap: 16px; }
.rows { list-style: none; margin: 0; padding: 0; }
.row {
  display: grid; grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center; gap: 14px; padding: 14px 0; border-top: 1px solid var(--row-line);
}
.row-main { display: grid; gap: 3px; min-width: 0; }
.row-main strong { font-weight: 600; overflow-wrap: anywhere; }
.row-main small { color: var(--muted); font-size: 12px; }
.row-actions { display: flex; gap: 8px; }
/* 另一行正在处理时按钮禁用：保留可读文字并说明原因，不只变灰。 */
.row-actions :deep(.el-button.is-disabled) { background: var(--soft); border-color: var(--control-line); color: var(--muted); }

@media (max-width: 900px) {
  .row { grid-template-columns: minmax(0, 1fr) auto; }
  .row-actions { grid-column: 1 / -1; justify-content: flex-end; }
}
@media (max-width: 680px) {
  .page-head { flex-direction: column; align-items: flex-start; }
  .page-head h1 { font-size: var(--font-size-page-title-mobile); }
  .page-head .actions { justify-content: flex-start; }
  .row-actions { justify-content: flex-start; }
}
</style>
