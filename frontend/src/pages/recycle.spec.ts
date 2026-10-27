import { describe, expect, it } from 'vitest'
import { groupRecycleItems, remainingDays, remainingText, recycleErrorText } from './recycle'

describe('groupRecycleItems', () => {
  it('按 简历/岗位/文件 固定顺序分组，未知 kind 归到其他', () => {
    const groups = groupRecycleItems([
      { kind: 'file', id: 'f1', title: 'a.pdf' },
      { kind: 'resume', id: 'r1' },
      { kind: 'job', id: 'j1' },
      { kind: 'note', id: 'n1' },
    ])

    expect(groups.map((group) => group.kind)).toEqual(['resume', 'job', 'file', 'other'])
    expect(groups[0].items.map((item) => item.id)).toEqual(['r1'])
  })

  it('丢弃缺 kind 或缺 id 的条目，并容忍 items 不是数组', () => {
    expect(groupRecycleItems(undefined)).toEqual([])

    const groups = groupRecycleItems([
      { kind: 'resume' },
      { kind: 'resume', id: '' },
      { id: 'r3' },
      { kind: 'resume', id: 'r2' },
    ])
    expect(groups).toHaveLength(1)
    expect(groups[0].items.map((item) => item.id)).toEqual(['r2'])
  })
})

describe('remainingDays / remainingText', () => {
  it('向上取整剩余天数，过期与未知分开表达', () => {
    const now = Date.parse('2026-10-27T00:00:00Z')

    expect(remainingDays('2026-10-30T00:00:00Z', now)).toBe(3)
    // 不足一天按一天算，避免用户看到“还剩 0 天”却还没过期。
    expect(remainingDays('2026-10-27T12:00:00Z', now)).toBe(1)
    expect(remainingDays('2026-10-26T00:00:00Z', now)).toBe(-1)
    expect(remainingText(3)).toBe('剩 3 天')
    expect(remainingText(-1)).toBe('已过期')
  })

  it('缺字段或非法日期返回 null，不误报已过期', () => {
    expect(remainingDays(null)).toBeNull()
    expect(remainingDays('not-a-date')).toBeNull()
    expect(remainingText(null)).toBe('有效期未知')
  })
})

describe('recycleErrorText', () => {
  it('object_in_use 翻译成可操作提示，未知码用兜底文案', () => {
    expect(recycleErrorText('object_in_use', '失败')).toContain('引用')
    expect(recycleErrorText('unknown_code', '失败')).toBe('失败')
  })
})
