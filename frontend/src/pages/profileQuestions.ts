/**
 * 岗位对比页“补全资料”的纯逻辑。
 *
 * 契约（V1.5 FUT-13）：
 * - GET /api/matches/{mid}/profile-questions → { match_id, questions:[{ requirement_id, requirement_text, question, status }] }
 * - POST /api/matches/{mid}/profile-draft body { answers:[{ requirement_id, text }] } → { resume_id, version_id, item_count }
 *
 * 为什么抽出来：答案裁剪、空答案过滤、脏字段容错是最容易出错的部分；
 * 组件只负责请求、弹窗状态与跳转，便于 vitest 直接覆盖。
 */

/** 一条待补全问题；requirement_id 同时是提交答案时的关联键。 */
export type ProfileQuestion = {
  requirement_id: string
  requirement_text: string
  question: string
  status: string
}

/** 提交给 profile-draft 的一条答案；空文本不提交。 */
export type ProfileAnswer = {
  requirement_id: string
  text: string
}

/**
 * 把后端返回的 questions 收敛成可渲染列表。
 *
 * 容错理由：字段可能缺失或类型不对（历史数据/契约演进），缺 requirement_id 或
 * question 的条目既无法提交也无法展示，直接丢弃；重复 requirement_id 只保留第一条，
 * 避免同一要求渲染两张卡片、提交时产生两条冲突答案。
 */
export function normalizeProfileQuestions(input: unknown): ProfileQuestion[] {
  if (!Array.isArray(input)) return []
  const rows: ProfileQuestion[] = []
  const seen = new Set<string>()
  for (const item of input) {
    if (!item || typeof item !== 'object') continue
    const row = item as Record<string, unknown>
    const requirementId = typeof row.requirement_id === 'string' ? row.requirement_id.trim() : ''
    const question = typeof row.question === 'string' ? row.question.trim() : ''
    if (!requirementId || !question || seen.has(requirementId)) continue
    seen.add(requirementId)
    rows.push({
      requirement_id: requirementId,
      requirement_text: typeof row.requirement_text === 'string' ? row.requirement_text.trim() : '',
      question,
      status: typeof row.status === 'string' ? row.status : '',
    })
  }
  return rows
}

/**
 * 按问题顺序组装答案，只保留去空白后非空的条目。
 *
 * 后端要求至少一条答案才生成草稿；前端把“只输空格”也视为未回答，
 * 避免提交后被后端 400 拒绝，也避免生成没有内容的草稿。
 */
export function buildProfileAnswers(questions: ProfileQuestion[], texts: Record<string, string>): ProfileAnswer[] {
  return questions
    .map((question) => ({ requirement_id: question.requirement_id, text: (texts[question.requirement_id] ?? '').trim() }))
    .filter((answer) => answer.text.length > 0)
}
