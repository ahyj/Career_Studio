import { describe, expect, it } from 'vitest'
import { canEditCoverLetter, coverLetterErrorText, coverLetterPatch, latestCoverLetter, paragraphSources, type CoverLetter } from './coverLetter'

function letter(overrides: Partial<CoverLetter>): CoverLetter {
  return { id: 'l1', title: '求职信', content: '正文', status: 'draft', ...overrides }
}

describe('latestCoverLetter', () => {
  it('按 updated_at 取最新，忽略后端返回顺序', () => {
    const older = letter({ id: 'old', updated_at: '2026-10-20T08:00:00Z' })
    const newer = letter({ id: 'new', updated_at: '2026-10-27T08:00:00Z' })
    expect(latestCoverLetter([older, newer])?.id).toBe('new')
  })

  it('缺少 updated_at 时回退 created_at；都缺失或非法时保持原顺序', () => {
    const byCreated = letter({ id: 'created', created_at: '2026-10-26T08:00:00Z' })
    const noDate = letter({ id: 'none' })
    expect(latestCoverLetter([noDate, byCreated])?.id).toBe('created')
    expect(latestCoverLetter([noDate, letter({ id: 'bad', created_at: 'not-a-date' })])?.id).toBe('none')
  })

  it('空列表返回 null', () => {
    expect(latestCoverLetter([])).toBeNull()
  })
})

describe('paragraphSources', () => {
  it('统计条目与要求数量，缺字段按 0', () => {
    expect(paragraphSources({ text: 'a', source_item_ids: ['i1', 'i2'], source_requirement_ids: ['r1'] })).toEqual({ items: 2, requirements: 1 })
    expect(paragraphSources({ text: 'b' })).toEqual({ items: 0, requirements: 0 })
  })
})

describe('canEditCoverLetter', () => {
  it('仅 draft 可编辑', () => {
    expect(canEditCoverLetter('draft')).toBe(true)
    expect(canEditCoverLetter('confirmed')).toBe(false)
    expect(canEditCoverLetter('')).toBe(false)
  })
})

describe('coverLetterErrorText', () => {
  it('已知错误码转中文，未知码原样返回', () => {
    expect(coverLetterErrorText('cover_letter_not_draft')).toBe('只有草稿可以编辑')
    expect(coverLetterErrorText('application_not_found')).toBe('投递记录不存在或已删除')
    expect(coverLetterErrorText('some_new_code')).toBe('some_new_code')
  })
})

describe('coverLetterPatch', () => {
  it('只提交改动字段', () => {
    const original = letter({ title: '旧标题', content: '旧正文' })
    expect(coverLetterPatch(original, '新标题', '旧正文')).toEqual({ title: '新标题' })
    expect(coverLetterPatch(original, '旧标题', '新正文')).toEqual({ content: '新正文' })
  })

  it('无改动时返回空对象，调用方据此跳过请求', () => {
    const original = letter({ title: '标题', content: '正文' })
    expect(coverLetterPatch(original, '标题', '正文')).toEqual({})
  })
})
