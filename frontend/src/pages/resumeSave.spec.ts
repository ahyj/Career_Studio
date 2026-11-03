import { describe, expect, it } from 'vitest'
import { buildSaveItems, type ResumeItem } from './resumeSave'
import { defaultLayout, layoutItemData, readLayout, type LayoutSettings } from './resumeEditor'

const basics: ResumeItem = { id: 'item-basics', item_type: 'basics', data: { name: '旧姓名', email: 'a@example.com' }, position: 0, visible: true }
const work: ResumeItem = { id: 'item-work', item_type: 'experience', data: { company: '示例公司' }, position: 1, visible: true }
const honor: ResumeItem = { id: 'item-honor', item_type: 'honor', data: { title: '优秀员工', period: '2024' }, position: 2, visible: true }
const layoutItem: ResumeItem = {
  id: 'item-layout',
  item_type: 'layout',
  data: layoutItemData(defaultLayout()),
  position: 3,
  visible: true,
}

describe('buildSaveItems', () => {
  it('保留全部条目，只把 basics 的姓名替换为输入框值', () => {
    const result = buildSaveItems([basics, work], '新姓名')
    expect(result).toHaveLength(2)
    expect(result[0]).toEqual({ item_type: 'basics', data: { name: '新姓名', email: 'a@example.com' }, position: 0, visible: true })
    expect(result[1]).toEqual({ item_type: 'experience', data: { company: '示例公司' }, position: 1, visible: true })
  })

  it('基础信息提交时丢弃旧版 photo_shape：v2 照片固定方形', () => {
    const legacy: ResumeItem = {
      id: 'item-basics',
      item_type: 'basics',
      data: { name: '旧姓名', photo: 'data:image/jpeg;base64,AA', photo_shape: 'round' },
      position: 0,
      visible: true,
    }
    const result = buildSaveItems([legacy], '新姓名')
    expect(result[0].data).toEqual({ name: '新姓名', photo: 'data:image/jpeg;base64,AA' })
  })

  it('没有 basics 时新增一条 position 0 的 basics 条目', () => {
    const result = buildSaveItems([work], '新姓名')
    expect(result).toHaveLength(2)
    expect(result[1]).toEqual({ item_type: 'basics', data: { name: '新姓名' }, position: 0, visible: true })
  })

  it('提交对象只包含契约字段，不携带条目 id', () => {
    const result = buildSaveItems([basics], '新姓名')
    expect(Object.keys(result[0]).sort()).toEqual(['data', 'item_type', 'position', 'visible'])
  })

  it('传入 layout 时追加 layout 条目，honor 条目原样保留', () => {
    const layout: LayoutSettings = { sectionOrder: ['honors', 'experience'], templateVersionId: 'tpl-2' }
    const result = buildSaveItems([honor], '新姓名', layout)
    const savedLayout = result.find((item) => item.item_type === 'layout')
    expect(savedLayout?.data).toEqual({ section_order: ['honors', 'experience'], template_version_id: 'tpl-2' })
    expect(result.find((item) => item.item_type === 'honor')).toEqual({ item_type: 'honor', data: { title: '优秀员工', period: '2024' }, position: 2, visible: true })
  })

  it('已有 layout 条目时原地替换 data，不产生重复 layout 条目', () => {
    const layout: LayoutSettings = { sectionOrder: ['summary'], templateVersionId: 'tpl-9' }
    const result = buildSaveItems([basics, layoutItem], '新姓名', layout)
    expect(result.filter((item) => item.item_type === 'layout')).toHaveLength(1)
    expect(readLayout(result)).toEqual(layout)
  })

  it('不传 layout 时 layout 条目内容原样提交，不改变既有调用方语义', () => {
    const result = buildSaveItems([basics, layoutItem], '新姓名')
    expect(result.find((item) => item.item_type === 'layout')?.data).toEqual(layoutItem.data)
  })
})
