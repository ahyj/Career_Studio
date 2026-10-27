<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElAlert, ElButton, ElEmpty, ElSkeleton, ElTag } from 'element-plus'
import { notificationKindText, unreadCount, type Notification } from '../notifications'

/**
 * 通知页：只展示摘要，不放任务正文。
 * 列表与未读数共用 notifications.ts；这里标记已读后直接更新本地状态，
 * 不再整页重拉，避免刚点完按钮列表闪一下。
 */
const state = ref<'loading' | 'empty' | 'error' | 'success'>('loading')
const error = ref('')
const actionError = ref('')
const items = ref<Notification[]>([])
const busyId = ref('')
const markingAll = ref(false)

const unread = computed(() => items.value.filter((item) => !item.read_at).length)

/** 解析后端错误体；message 与 code 相同（后端常见）时退回兜底文案。 */
async function message(response: Response, fallback: string) {
  try {
    const body = await response.json()
    const code = typeof body?.detail?.code === 'string' ? body.detail.code : ''
    const text = typeof body?.detail?.message === 'string' ? body.detail.message : ''
    return text && text !== code ? text : fallback
  } catch {
    return fallback
  }
}

async function load() {
  state.value = 'loading'
  error.value = ''
  actionError.value = ''
  try {
    const response = await fetch('/api/notifications')
    if (!response.ok) throw new Error(await message(response, '通知加载失败，请检查网络后重试'))
    const data = await response.json()
    // 契约是数组；异常响应按空列表处理，不让整页白屏。
    const list = (Array.isArray(data) ? data : []) as Notification[]
    items.value = list.filter((item) => item && typeof item.id === 'string')
    state.value = items.value.length ? 'success' : 'empty'
    unreadCount.value = unread.value
  } catch (cause) {
    state.value = 'error'
    error.value = cause instanceof Error ? cause.message : '通知加载失败'
  }
}

async function markRead(item: Notification) {
  if (item.read_at || busyId.value) return
  busyId.value = item.id
  actionError.value = ''
  try {
    const response = await fetch(`/api/notifications/${item.id}/read`, { method: 'POST' })
    if (!response.ok) throw new Error(await message(response, '标记已读失败，请稍后重试'))
    item.read_at = new Date().toISOString()
    unreadCount.value = unread.value
  } catch (cause) {
    actionError.value = cause instanceof Error ? cause.message : '标记已读失败'
  } finally {
    busyId.value = ''
  }
}

async function markAll() {
  if (!unread.value || markingAll.value) return
  markingAll.value = true
  actionError.value = ''
  try {
    const response = await fetch('/api/notifications/read-all', { method: 'POST' })
    if (!response.ok) throw new Error(await message(response, '全部已读失败，请稍后重试'))
    const now = new Date().toISOString()
    for (const item of items.value) {
      if (!item.read_at) item.read_at = now
    }
    unreadCount.value = 0
  } catch (cause) {
    actionError.value = cause instanceof Error ? cause.message : '全部已读失败'
  } finally {
    markingAll.value = false
  }
}

/** 时间缺失或非法时显示“时间未知”，不渲染 Invalid Date。 */
function formatTime(value?: string | null) {
  if (!value) return '时间未知'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间未知'
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

onMounted(load)
</script>

<template>
  <section class="notifications">
    <header class="page-head">
      <div>
        <p class="kicker">通知</p>
        <h1>任务有结果时，在这里看到</h1>
        <p class="lede">只放摘要，不放任务正文；长任务完成、失败或取消时会写入一条通知。</p>
      </div>
      <div class="head-actions">
        <el-tag v-if="state === 'success'" effect="plain" round>{{ unread ? `${unread} 条未读` : '全部已读' }}</el-tag>
        <el-button :disabled="!unread" :loading="markingAll" @click="markAll">全部标为已读</el-button>
      </div>
    </header>

    <el-alert v-if="actionError" class="action-alert" type="error" :closable="false" show-icon :title="actionError" />

    <el-skeleton v-if="state === 'loading'" :rows="5" animated />
    <el-alert v-else-if="state === 'error'" type="error" :closable="false" show-icon :title="error">
      <el-button text type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <el-empty v-else-if="state === 'empty'" description="还没有通知。任务完成后会在这里出现。">
      <el-button @click="load">刷新</el-button>
    </el-empty>

    <ul v-else class="notice-list" aria-label="通知列表">
      <li v-for="item in items" :key="item.id" class="notice-item" :class="{ unread: !item.read_at }">
        <span class="dot" aria-hidden="true" />
        <div class="notice-main">
          <div class="notice-title">
            <strong>{{ item.title || '（无标题）' }}</strong>
            <el-tag size="small" effect="plain" type="info">{{ notificationKindText(item.kind) }}</el-tag>
            <el-tag v-if="!item.read_at" size="small" effect="plain" type="success">未读</el-tag>
            <el-tag v-else size="small" effect="plain" type="info">已读</el-tag>
          </div>
          <p v-if="item.body" class="notice-body">{{ item.body }}</p>
          <small>{{ formatTime(item.created_at) }}</small>
        </div>
        <el-button
          v-if="!item.read_at"
          class="read-button"
          size="small"
          :loading="busyId === item.id"
          :disabled="!!busyId && busyId !== item.id"
          @click="markRead(item)"
        >
          标为已读
        </el-button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.notifications { max-width: 980px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 22px; }
.kicker { margin: 0 0 6px; color: #28664f; font-size: 12px; letter-spacing: 0.14em; }
h1 { margin: 0; font-family: "Songti SC", "SimSun", Georgia, serif; font-size: clamp(24px, 3vw, 32px); line-height: 1.3; color: #1f2d26; }
.lede { margin: 10px 0 0; color: #5d6d63; max-width: 46em; line-height: 1.6; }
.head-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.action-alert { margin-bottom: 14px; }
.notice-list { list-style: none; margin: 0; padding: 0; border: 1px solid #dbe3dc; border-radius: 10px; background: #fff; overflow: hidden; }
.notice-item { display: grid; grid-template-columns: 10px minmax(0, 1fr) auto; align-items: start; gap: 14px; padding: 16px 18px; border-bottom: 1px solid #e4eae5; }
.notice-item:last-child { border-bottom: 0; }
.notice-item.unread { background: #f7fbf8; }
.dot { width: 8px; height: 8px; margin-top: 6px; border-radius: 50%; background: #cfdad2; }
.notice-item.unread .dot { background: #28664f; }
.notice-main { display: grid; gap: 5px; min-width: 0; }
.notice-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.notice-title strong { color: #22302a; font-size: 14.5px; overflow-wrap: anywhere; }
.notice-body { margin: 0; color: #52645a; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; white-space: pre-wrap; }
.notice-main small { color: #7a8a80; font-size: 12px; }
@media (max-width: 640px) {
  .page-head { flex-direction: column; }
  .notice-item { grid-template-columns: 8px minmax(0, 1fr); }
  .read-button { grid-column: 2; justify-self: start; }
}
</style>
