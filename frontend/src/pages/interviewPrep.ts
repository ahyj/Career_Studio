/**
 * 面试准备抽屉的纯逻辑：证据计数、缺口文本互转、只提交改动字段。
 * 抽成不依赖 Vue 的函数，组件只负责请求与渲染，便于 vitest 直接覆盖。
 * 契约见 V1.5 FUT-12：POST/GET /api/applications/{aid}/interview-preps、GET/PATCH /api/interview-preps/{id}。
 */

/** STAR 四项；没有事实依据时后端留空串，由 need_fact 标记需补事实。 */
export type InterviewStar = {
  situation: string
  task: string
  action: string
  result: string
}

/** 单个面试问题；evidence_ids 只读：前端只展示数量，保存时原样回传，不提供编辑入口。 */
export type PracticeStatus = 'todo' | 'cannot' | 'need_fact' | 'ready'

export type InterviewQuestion = {
  question: string
  evidence_ids: string[]
  star: InterviewStar
  need_fact: boolean
  // 用户自己的练习标注；默认 todo，不在前端推断“不会”。
  practice_status?: PracticeStatus
}

/** 后端返回的面试准备；本轮只有 draft，不提供 confirmed 入口。 */
export type InterviewPrep = {
  id: string
  application_id?: string
  status: string
  questions: InterviewQuestion[]
  weaknesses: string[]
  created_at?: string
  updated_at?: string
}

/** PATCH 只接受这两个字段；其余字段即使传了也会被后端 extra=forbid 拒绝。 */
export type InterviewPrepPatch = {
  questions?: InterviewQuestion[]
  weaknesses?: string[]
}

/** 只有 draft 可编辑；后端当前不产生其他状态，前端也不提供确认动作。 */
export function canEditInterviewPrep(status: string) {
  return status === 'draft'
}

/** 四个练习标注的中文文案；颜色只做辅助，语义靠文字。 */
export const PRACTICE_STATUS_OPTIONS: Array<{ value: PracticeStatus; label: string }> = [
  { value: 'todo', label: '待标注' },
  { value: 'cannot', label: '不会' },
  { value: 'need_fact', label: '需补事实' },
  { value: 'ready', label: '已准备' },
]

export function practiceStatusLabel(status?: PracticeStatus) {
  return PRACTICE_STATUS_OPTIONS.find((item) => item.value === (status || 'todo'))?.label || '待标注'
}

/** 证据只显示条数，不把内部 ID 渲染给用户。 */
export function evidenceCount(question: InterviewQuestion) {
  return question.evidence_ids?.length || 0
}

/** 缺口列表 → 多行文本，一行一条，方便用一个 textarea 编辑。 */
export function weaknessText(weaknesses: string[]) {
  return (weaknesses || []).join('\n')
}

/** 多行文本 → 缺口列表；去首尾空白并丢弃空行，避免保存出空字符串。 */
export function parseWeaknesses(text: string) {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
}

/**
 * 按后端 Schema 收窄问题字段，避免把 UI 状态或未知字段回传。
 * PATCH 是整组替换：保留 evidence_ids 原值，用户只能改问题文本。
 */
function normalizeQuestion(question: InterviewQuestion): InterviewQuestion {
  return {
    question: question.question.trim(),
    evidence_ids: [...(question.evidence_ids || [])],
    star: {
      situation: question.star?.situation || '',
      task: question.star?.task || '',
      action: question.star?.action || '',
      result: question.star?.result || '',
    },
    need_fact: Boolean(question.need_fact),
    practice_status: question.practice_status || 'todo',
  }
}

/**
 * 组装 PATCH 请求体，只带真正改动的字段。
 * 用户不能改 evidence_ids / star / need_fact；保存时原样回传生成时的事实快照。
 */
export function interviewPrepPatch(prep: InterviewPrep, questions: InterviewQuestion[], weaknesses: string[]): InterviewPrepPatch {
  const nextQuestions = questions.map(normalizeQuestion)
  const nextWeaknesses = weaknesses.map((item) => item.trim()).filter(Boolean)
  const patch: InterviewPrepPatch = {}
  if (JSON.stringify(nextQuestions) !== JSON.stringify((prep.questions || []).map(normalizeQuestion))) {
    patch.questions = nextQuestions
  }
  if (JSON.stringify(nextWeaknesses) !== JSON.stringify(prep.weaknesses || [])) {
    patch.weaknesses = nextWeaknesses
  }
  return patch
}

/** 后端错误码 → 中文提示；未知码原样返回，避免吞掉服务端信息。 */
const INTERVIEW_PREP_ERRORS: Record<string, string> = {
  application_not_found: '投递记录不存在或已删除',
  interview_prep_not_found: '面试准备不存在或已删除',
  version_not_found: '简历版本不可用，可能已进回收站',
  job_version_not_found: '岗位版本不可用，可能已进回收站',
  confirmed_version_required: '需要先确认简历版本才能生成面试准备',
  job_version_not_confirmed: '需要先确认岗位版本才能生成面试准备',
  interview_prep_not_draft: '只有草稿可以编辑',
  invalid_evidence: '问题引用的证据不属于这条投递，请重新生成',
}

/** 404/400 的内联文案；后端 detail.message 当前就是错误码。 */
export function interviewPrepErrorText(code: string) {
  return INTERVIEW_PREP_ERRORS[code] || code
}
