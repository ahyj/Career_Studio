/**
 * 简历保存载荷构造。
 * 从编辑器本地条目生成 PUT /api/resume-versions/{vid}/items 的 items 数组，
 * 只保留后端契约字段，避免把只读的条目 id 回传。
 * 契约：docs/archive/handoffs/2026-11-01-resume-workspace-v2-contract.md §1.1、§1.2。
 */
import { layoutItemData, type LayoutSettings } from './resumeEditor'

export type ResumeItem = { id: string; item_type: string; data: Record<string, unknown>; position: number; visible: boolean }
export type SaveItem = Omit<ResumeItem, 'id'>

/**
 * 构造提交条目。
 * 后端 PUT 是整体替换语义，因此必须带当前版本的全部条目；
 * basics 的姓名以输入框为准，其余条目数据原样提交。
 * 没有 basics 时补一条 position 0 的条目，保证姓名有落点。
 *
 * 传入 layout 时把当前 layout 写进唯一一条 layout 条目：
 * layout 也是版本条目的一部分，整体替换语义下“没提交”等于“删掉”，
 * 所以模板选择与模块顺序必须落到条目上，不能只留在组件本地。
 * v2 的 layout 只有 section_order + template_version_id 两个字段。
 */
export function buildSaveItems(items: ResumeItem[], name: string, layout?: LayoutSettings): SaveItem[] {
  const result: SaveItem[] = items.map((item) => ({
    item_type: item.item_type,
    data: item.item_type === 'basics' ? basicsDataForSave(item.data, name) : item.data,
    position: item.position,
    visible: item.visible,
  }))
  if (!result.some((item) => item.item_type === 'basics')) {
    result.push({ item_type: 'basics', data: { name }, position: 0, visible: true })
  }
  if (layout) {
    const data = layoutItemData(layout)
    const index = result.findIndex((item) => item.item_type === 'layout')
    if (index >= 0) {
      result[index] = { ...result[index], data, visible: true }
    } else {
      result.push({ item_type: 'layout', data, position: result.length, visible: true })
    }
  }
  return result
}

/**
 * 基础信息提交前清洗：姓名以输入框为准，并去掉旧版 photo_shape。
 * 照片 v2 固定方形（契约 §1.1「前端不再写入 photo_shape」）；
 * 旧数据里的 round 若继续回传，服务端会继续按圆形渲染，与产品要求不符。
 */
function basicsDataForSave(data: Record<string, unknown>, name: string): Record<string, unknown> {
  const { photo_shape: _legacyShape, ...rest } = data
  return { ...rest, name }
}
