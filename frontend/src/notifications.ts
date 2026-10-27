/**
 * 站内通知的读取与未读数。
 *
 * 为什么单独成模块：侧栏角标（App.vue）与 /notifications 页面都要用未读数，
 * 放在页面里侧栏拿不到；同时把“网络失败/字段缺失”的降级集中在一处。
 *
 * 契约：GET /api/notifications 返回最新 50 条；字段可能缺失，一律按可选处理。
 */
import { ref } from 'vue'

export type Notification = {
  id: string
  kind?: string | null
  title?: string | null
  body?: string | null
  read_at?: string | null
  created_at?: string | null
}

/** 未读通知数；null 表示未取到（未登录或网络失败），此时侧栏不显示角标。 */
export const unreadCount = ref<number | null>(null)

// 通知 kind 由后端定义；当前 worker 写入 task_succeeded/task_failed/task_cancelled，
// 未知值原样展示，不假装认识。
const KIND_TEXT: Record<string, string> = {
  task_succeeded: '任务完成',
  task_failed: '任务失败',
  task_cancelled: '任务已取消',
  system: '系统',
  reminder: '提醒',
}

/** 把通知 kind 翻译成中文；缺失时用“通知”兜底。 */
export function notificationKindText(kind?: string | null): string {
  if (!kind) return '通知'
  return KIND_TEXT[kind] || kind
}

/**
 * 拉取通知并更新未读数。
 * 失败时把 unreadCount 置空而不是保留旧值：宁可暂时不显示角标，也不显示过期数字。
 */
export async function refreshUnread(): Promise<void> {
  try {
    const response = await fetch('/api/notifications')
    if (!response.ok) {
      unreadCount.value = null
      return
    }
    const data = await response.json()
    const list: Notification[] = Array.isArray(data) ? data : []
    unreadCount.value = list.filter((item) => item && !item.read_at).length
  } catch {
    unreadCount.value = null
  }
}
