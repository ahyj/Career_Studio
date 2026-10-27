import { describe, expect, it } from 'vitest'
import { alignMatchItems, summarizeData, summarizeDiffSide } from './compare'

describe('alignMatchItems', () => {
  it('按 requirement_text 对齐多份报告，并标出状态变化', () => {
    const rows = alignMatchItems([
      {
        id: 'a',
        items: [
          { requirement_text: '熟悉 Python', category: 'skill', required: true, status: 'matched' },
          { requirement_text: '英语流利', category: 'language', status: 'unknown' },
        ],
      },
      {
        id: 'b',
        items: [
          { requirement_text: '英语流利', category: 'language', status: 'matched' },
          { requirement_text: '熟悉 Python', category: 'skill', required: true, status: 'partial' },
        ],
      },
    ])

    expect(rows.map((row) => row.requirement_text)).toEqual(['熟悉 Python', '英语流利'])
    expect(rows[0].statuses).toEqual(['matched', 'partial'])
    expect(rows[0].changed).toBe(true)
    expect(rows[0].required).toBe(true)
    expect(rows[1].statuses).toEqual(['unknown', 'matched'])
    expect(rows[1].changed).toBe(true)
  })

  it('某份报告缺少该要求时留空，且不算状态变化', () => {
    const rows = alignMatchItems([
      { id: 'a', items: [{ requirement_text: 'SQL', status: 'matched' }] },
      { id: 'b', items: [] },
    ])

    expect(rows).toHaveLength(1)
    expect(rows[0].statuses).toEqual(['matched', ''])
    expect(rows[0].changed).toBe(false)
  })

  it('忽略空文本，并容忍缺失 items 的报告', () => {
    const rows = alignMatchItems([
      { id: 'a' },
      { id: 'b', items: [{ requirement_text: '  ', status: 'matched' }, { requirement_text: 'Go', status: 'matched' }] },
    ])

    expect(rows).toHaveLength(1)
    expect(rows[0].requirement_text).toBe('Go')
    expect(rows[0].statuses).toEqual(['', 'matched'])
  })
})

describe('summarizeData', () => {
  it('对象序列化为 JSON，字符串原样返回，空值显示占位符', () => {
    expect(summarizeData({ name: '张三' })).toContain('"name"')
    expect(summarizeData('纯文本')).toBe('纯文本')
    expect(summarizeData(null)).toBe('—')
  })
})

describe('summarizeDiffSide', () => {
  it('完整条目只展示 data，裸 data 对象照常展示', () => {
    expect(summarizeDiffSide({ id: 'i1', item_type: 'basics', data: { name: '张三' } })).toContain('"name"')
    expect(summarizeDiffSide({ name: '李四' })).toContain('"name"')
    expect(summarizeDiffSide('纯文本')).toBe('纯文本')
  })
})
