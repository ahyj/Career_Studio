/**
 * 简历保存载荷构造。
 * 从编辑器本地条目生成 PUT /api/resume-versions/{vid}/items 的 items 数组，
 * 只保留后端契约字段，避免把只读的条目 id 回传。
 */

export type ResumeItem = { id: string; item_type: string; data: Record<string, unknown>; position: number; visible: boolean }
export type SaveItem = Omit<ResumeItem, 'id'>

/**
 * 构造提交条目。
 * 后端 PUT 是整体替换语义，因此必须带当前版本的全部条目；
 * basics 的姓名以输入框为准，其余条目数据原样提交。
 * 没有 basics 时补一条 position 0 的条目，保证姓名有落点。
 */
export function buildSaveItems(items: ResumeItem[], name: string): SaveItem[] {
  const result: SaveItem[] = items.map((item) => ({
    item_type: item.item_type,
    data: item.item_type === 'basics' ? { ...item.data, name } : item.data,
    position: item.position,
    visible: item.visible,
  }))
  if (!result.some((item) => item.item_type === 'basics')) {
    result.push({ item_type: 'basics', data: { name }, position: 0, visible: true })
  }
  return result
}
