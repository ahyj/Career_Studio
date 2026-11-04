/**
 * 对比页的纯函数。
 *
 * 为什么单独抽出来：多份报告“按 requirement_text 对齐”和“data 可能是对象”的
 * 处理是最容易出错、也最值得测试的部分；组件只负责渲染。
 * 后端字段按可选处理：compare 接口与 /api/matches 同构，但字段可能随批次演进，
 * 缺失时降级为“未知/—”，不让整页崩掉。
 */

/** 匹配报告里的一条要求；只声明对齐需要的字段。 */
export type CompareItem = {
  requirement_text?: string | null
  category?: string | null
  required?: boolean | null
  status?: string | null
}

/** 参与对齐的最小报告结构。 */
export type CompareMatch = {
  id: string
  items?: CompareItem[] | null
}

export type AlignedRow = {
  requirement_text: string
  category: string
  required: boolean
  /** 与传入 matches 同序；空串表示该报告没有这条要求。 */
  statuses: string[]
  /** 至少两份报告都有该要求，且状态不完全一致。 */
  changed: boolean
}

/**
 * 按 requirement_text 把多份报告的条目对齐成行。
 *
 * 对齐键用 trim 后的原文：同一岗位版本的要求文本就是稳定标识，报告本身只存
 * requirement_id，跨版本/跨岗位对比时 id 不同但文本相同，必须按文本对齐。
 * 行顺序按首次出现顺序，保证列头与行内容不随报告顺序抖动。
 */
export function alignMatchItems(matches: CompareMatch[]): AlignedRow[] {
  const rows = new Map<string, AlignedRow>()
  matches.forEach((match, index) => {
    for (const item of match.items ?? []) {
      const text = (item.requirement_text ?? '').trim()
      if (!text) continue
      let row = rows.get(text)
      if (!row) {
        row = { requirement_text: text, category: '', required: false, statuses: matches.map(() => ''), changed: false }
        rows.set(text, row)
      }
      row.statuses[index] = item.status ?? ''
      // 任意一份报告标了硬性，就按硬性展示；分类同理取第一个非空值。
      if (item.required) row.required = true
      if (!row.category && item.category) row.category = item.category
    }
  })
  for (const row of rows.values()) {
    const present = row.statuses.filter((status) => status !== '')
    row.changed = new Set(present).size > 1
  }
  return [...rows.values()]
}

/**
 * 把条目 data 变成可读摘要。
 * data 可能是对象、数组、字符串或 null；对象走 JSON，字符串原样展示，
 * 避免对字符串再做一次 JSON.stringify 多出一层引号。
 */
export function summarizeData(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

/**
 * diff 的 before/after 可能是条目 data，也可能是完整条目（含 id/item_type/data）。
 * 完整条目只展示 data，避免把 id、position 等内部字段刷满屏幕。
 */
export function summarizeDiffSide(value: unknown): string {
  if (value !== null && typeof value === 'object' && 'data' in (value as Record<string, unknown>)) {
    return summarizeData((value as { data?: unknown }).data)
  }
  return summarizeData(value)
}
