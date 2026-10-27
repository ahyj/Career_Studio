/**
 * 求职信抽屉的纯逻辑：列表取最新、段落引用计数、只提交改动字段。
 * 抽成不依赖 Vue 的函数，组件只负责请求与渲染，便于 vitest 直接覆盖。
 * 契约见 V1.5 FUT-11：POST/GET /api/applications/{aid}/cover-letters、GET/PATCH /api/cover-letters/{id}。
 */

/** 一段正文及其事实来源；source IDs 只读，前端不改写。 */
export type CoverLetterParagraph = {
  text: string
  source_item_ids?: string[]
  source_requirement_ids?: string[]
}

/** 后端返回的求职信；status 为 draft 时才允许编辑。 */
export type CoverLetter = {
  id: string
  title: string
  content: string
  paragraphs?: CoverLetterParagraph[]
  status: string
  created_at?: string
  updated_at?: string
}

/**
 * 从列表里取最新一封。
 * 不依赖后端排序：按 updated_at、缺失时回退 created_at 倒序；日期非法视为最旧。
 */
export function latestCoverLetter(list: CoverLetter[]): CoverLetter | null {
  if (!list.length) return null
  const time = (letter: CoverLetter) => Date.parse(letter.updated_at || letter.created_at || '') || 0
  return [...list].sort((a, b) => time(b) - time(a))[0]
}

/** 每段引用了多少条资料条目/岗位要求，用于展示可追溯性，不做可编辑输入。 */
export function paragraphSources(paragraph: CoverLetterParagraph) {
  return {
    items: paragraph.source_item_ids?.length || 0,
    requirements: paragraph.source_requirement_ids?.length || 0,
  }
}

/** 只有 draft 可编辑；其他状态一律只读，前端不提供确认动作。 */
export function canEditCoverLetter(status: string) {
  return status === 'draft'
}

/** 后端错误码 → 中文提示；未知码原样返回，避免吞掉服务端信息。 */
const COVER_LETTER_ERRORS: Record<string, string> = {
  application_not_found: '投递记录不存在或已删除',
  cover_letter_not_found: '求职信不存在或已删除',
  version_not_found: '简历版本不可用，可能已进回收站',
  job_version_not_found: '岗位版本不可用，可能已进回收站',
  confirmed_version_required: '需要先确认简历版本才能生成求职信',
  job_version_not_confirmed: '需要先确认岗位版本才能生成求职信',
  invalid_paragraph_source: '段落引用指向了不存在的条目或要求',
  cover_letter_not_draft: '只有草稿可以编辑',
}

/** 404/400 的内联文案；后端 detail.message 当前就是错误码。 */
export function coverLetterErrorText(code: string) {
  return COVER_LETTER_ERRORS[code] || code
}

/**
 * 组装 PATCH 请求体，只带真正改动的字段。
 * 不传 paragraphs：正文改动不应覆盖服务端生成时固定的段落引用快照。
 */
export function coverLetterPatch(letter: CoverLetter, title: string, content: string) {
  const patch: { title?: string; content?: string } = {}
  if (title !== letter.title) patch.title = title
  if (content !== letter.content) patch.content = content
  return patch
}
