import { describe, expect, it } from 'vitest'
import { buildSaveItems, type ResumeItem } from './resumeSave'

const basics: ResumeItem = { id: 'item-basics', item_type: 'basics', data: { name: '旧姓名', email: 'a@example.com' }, position: 0, visible: true }
const work: ResumeItem = { id: 'item-work', item_type: 'work', data: { company: '示例公司' }, position: 1, visible: true }

describe('buildSaveItems', () => {
  it('保留全部条目，只把 basics 的姓名替换为输入框值', () => {
    const result = buildSaveItems([basics, work], '新姓名')
    expect(result).toHaveLength(2)
    expect(result[0]).toEqual({ item_type: 'basics', data: { name: '新姓名', email: 'a@example.com' }, position: 0, visible: true })
    expect(result[1]).toEqual({ item_type: 'work', data: { company: '示例公司' }, position: 1, visible: true })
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
})
