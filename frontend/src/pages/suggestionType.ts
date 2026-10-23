/**
 * 建议类型的展示与判定。
 * 独立成纯函数模块，便于用 vitest 覆盖中文映射、旧数据兜底和错误码文案，
 * 不必为了测一个标签去挂载整个 Suggestions 页面组件。
 */

/** 后端 GET /api/ai/runs/{id} 返回的建议类型；旧运行记录可能没有该字段。 */
export type SuggestionType = 'rewrite' | 'add_fact' | 'reorder' | 'summary' | 'none'

const LABELS: Record<SuggestionType, string> = {
  rewrite: '改写',
  add_fact: '新增事实',
  reorder: '调整顺序',
  summary: '摘要',
  none: '不建议修改',
}

/**
 * 返回类型标签。缺字段时显示“未标注类型”而不是猜成 rewrite，
 * 避免把“信息不足/不建议改”的历史记录误展示成可接受改写。
 */
export function suggestionTypeLabel(type?: SuggestionType) {
  return type ? LABELS[type] : '未标注类型'
}

/** none 没有可接受或可修改的新文本，只允许拒绝。 */
export function isNoneSuggestion(type?: SuggestionType) {
  return type === 'none'
}

/**
 * 把后端错误码转成“发生了什么 + 下一步”的中文提示。
 * 未知错误码原样返回，保留排查线索，不静默吞掉。
 */
export function explainAiError(code: string) {
  const texts: Record<string, string> = {
    ai_none_not_acceptable: '这条建议标记为“不建议修改”，只能拒绝。',
    ai_suggestion_not_applicable: '所选建议无法应用：其中包含“不建议修改”或已失效的条目，请只选择已接受或修改的建议。',
  }
  return texts[code] || code
}
