/**
 * 回收站的纯函数。
 *
 * 为什么单独抽出来：后端 items 的 kind、id 与日期字段可能缺失或非法，
 * “分组”和“剩余天数”是最容易出错的边界；页面只负责渲染，这里集中降级并便于测试。
 */

/** 回收站条目；契约要求 kind/id/title/deleted_at/expires_at，但按可选字段防御。 */
export type RecycleItem = {
  kind?: string | null
  id?: string | null
  title?: string | null
  deleted_at?: string | null
  expires_at?: string | null
}

/** 页面渲染用的条目：kind 与 id 都存在，恢复/彻底删除才有意义。 */
export type RecycleRow = RecycleItem & { kind: string; id: string }

export type RecycleGroup = {
  kind: string
  label: string
  items: RecycleRow[]
}

const KIND_LABELS: Record<string, string> = { resume: '简历', job: '岗位', file: '文件' }
/** 固定展示顺序，避免不同账号看到的分组顺序漂移。 */
const KIND_ORDER = ['resume', 'job', 'file']

type MaybeItem = RecycleItem | null | undefined

function hasId(item: MaybeItem): item is RecycleRow {
  return (
    item != null &&
    typeof item.kind === 'string' &&
    item.kind.length > 0 &&
    typeof item.id === 'string' &&
    item.id.length > 0
  )
}

/**
 * 按 kind 分组：已知 kind 按 简历/岗位/文件 排序，未知 kind 统一归到“其他”。
 * 缺 id 的条目无法恢复/删除，直接丢弃，避免按钮发出非法请求。
 */
export function groupRecycleItems(items: unknown): RecycleGroup[] {
  const list = Array.isArray(items) ? (items as MaybeItem[]) : []
  const valid = list.filter(hasId)
  const groups: RecycleGroup[] = []
  for (const kind of KIND_ORDER) {
    const rows = valid.filter((item) => item.kind === kind)
    if (rows.length) groups.push({ kind, label: KIND_LABELS[kind], items: rows })
  }
  const others = valid.filter((item) => !KIND_ORDER.includes(item.kind ?? ''))
  if (others.length) groups.push({ kind: 'other', label: '其他', items: others })
  return groups
}

/**
 * 剩余天数：向上取整，避免“还剩 0 天”被误读为已过期。
 * 返回 null 表示 expires_at 缺失/非法（显示“有效期未知”）；<=0 表示已过期。
 */
export function remainingDays(expiresAt?: string | null, now = Date.now()): number | null {
  if (!expiresAt) return null
  const time = new Date(expiresAt).getTime()
  if (Number.isNaN(time)) return null
  return Math.ceil((time - now) / 86_400_000)
}

/** 把剩余天数翻译成页面文案；null 不显示“已过期”，避免把缺失字段当成过期。 */
export function remainingText(days: number | null): string {
  if (days === null) return '有效期未知'
  if (days <= 0) return '已过期'
  return `剩 ${days} 天`
}

const ERROR_TEXT: Record<string, string> = {
  object_in_use: '该对象仍被投递等数据引用，不能彻底删除；请先解除引用',
  recycle_item_not_found: '回收站里已找不到该对象，请刷新列表',
}

/** 把后端业务码翻译成可操作的中文；未知码沿用后端 message 或调用方兜底。 */
export function recycleErrorText(code: string, fallback: string): string {
  return ERROR_TEXT[code] || fallback
}
