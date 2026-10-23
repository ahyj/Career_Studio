import { describe, expect, it } from 'vitest'
import { explainAiError, isNoneSuggestion, suggestionTypeLabel } from './suggestionType'

describe('suggestionTypeLabel', () => {
  it('五种建议类型都映射成中文标签', () => {
    expect(suggestionTypeLabel('rewrite')).toBe('改写')
    expect(suggestionTypeLabel('add_fact')).toBe('新增事实')
    expect(suggestionTypeLabel('reorder')).toBe('调整顺序')
    expect(suggestionTypeLabel('summary')).toBe('摘要')
    expect(suggestionTypeLabel('none')).toBe('不建议修改')
  })

  it('旧数据缺少 suggestion_type 时显示未标注类型，不猜成改写', () => {
    expect(suggestionTypeLabel(undefined)).toBe('未标注类型')
  })
})

describe('isNoneSuggestion', () => {
  it('只有 none 被视为不建议修改', () => {
    expect(isNoneSuggestion('none')).toBe(true)
    expect(isNoneSuggestion('rewrite')).toBe(false)
    expect(isNoneSuggestion(undefined)).toBe(false)
  })
})

describe('explainAiError', () => {
  it('把 none 与 apply 的错误码翻成可执行的中文提示', () => {
    expect(explainAiError('ai_none_not_acceptable')).toContain('只能拒绝')
    expect(explainAiError('ai_suggestion_not_applicable')).toContain('无法应用')
  })

  it('未知错误码原样返回，保留排查线索', () => {
    expect(explainAiError('ai_provider_error')).toBe('ai_provider_error')
  })
})
