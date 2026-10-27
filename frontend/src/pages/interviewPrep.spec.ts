import { describe, expect, it } from 'vitest'
import {
  canEditInterviewPrep,
  evidenceCount,
  interviewPrepErrorText,
  interviewPrepPatch,
  parseWeaknesses,
  weaknessText,
  type InterviewPrep,
  type InterviewQuestion,
} from './interviewPrep'

function question(overrides: Partial<InterviewQuestion> = {}): InterviewQuestion {
  return {
    question: '请介绍你最有代表性的项目',
    evidence_ids: ['item-1'],
    star: { situation: '项目背景', task: '负责范围', action: '具体动作', result: '量化结果' },
    need_fact: false,
    practice_status: 'todo',
    ...overrides,
  }
}

function prep(overrides: Partial<InterviewPrep> = {}): InterviewPrep {
  return { id: 'p1', status: 'draft', questions: [question()], weaknesses: ['缺少结果'], ...overrides }
}

describe('canEditInterviewPrep', () => {
  it('仅 draft 可编辑，不提供 confirmed 入口', () => {
    expect(canEditInterviewPrep('draft')).toBe(true)
    expect(canEditInterviewPrep('confirmed')).toBe(false)
    expect(canEditInterviewPrep('')).toBe(false)
  })
})

describe('evidenceCount', () => {
  it('只统计证据条数，不暴露 ID 文本', () => {
    expect(evidenceCount(question({ evidence_ids: ['a', 'b'] }))).toBe(2)
    expect(evidenceCount(question({ evidence_ids: [] }))).toBe(0)
  })
})

describe('weaknessText / parseWeaknesses', () => {
  it('列表与多行文本互转，空行和首尾空白被丢弃', () => {
    expect(weaknessText(['缺少结果', '缺少量化'])).toBe('缺少结果\n缺少量化')
    expect(parseWeaknesses('  缺少结果 \n\n 缺少量化 \n')).toEqual(['缺少结果', '缺少量化'])
  })
})

describe('interviewPrepPatch', () => {
  it('无改动时返回空对象，调用方据此跳过请求', () => {
    expect(interviewPrepPatch(prep(), [question()], ['缺少结果'])).toEqual({})
  })

  it('只改问题文本时只提交 questions，并保留证据/STAR/need_fact', () => {
    const patch = interviewPrepPatch(prep(), [question({ question: '  新的问题  ' })], ['缺少结果'])
    expect(patch.weaknesses).toBeUndefined()
    expect(patch.questions?.[0]).toEqual({
      question: '新的问题',
      evidence_ids: ['item-1'],
      star: { situation: '项目背景', task: '负责范围', action: '具体动作', result: '量化结果' },
      need_fact: false,
      practice_status: 'todo',
    })
  })

  it('练习标注变化进入 PATCH，且保留用户标注', () => {
    const patch = interviewPrepPatch(prep(), [question({ practice_status: 'cannot' })], ['缺少结果'])
    expect(patch.questions?.[0].practice_status).toBe('cannot')
  })

  it('只改缺口时只提交 weaknesses，并去空行', () => {
    const patch = interviewPrepPatch(prep(), [question()], ['缺少结果', '  ', '缺少量化'])
    expect(patch.questions).toBeUndefined()
    expect(patch.weaknesses).toEqual(['缺少结果', '缺少量化'])
  })
})

describe('interviewPrepErrorText', () => {
  it('已知错误码转中文，未知码原样返回', () => {
    expect(interviewPrepErrorText('interview_prep_not_draft')).toBe('只有草稿可以编辑')
    expect(interviewPrepErrorText('application_not_found')).toBe('投递记录不存在或已删除')
    expect(interviewPrepErrorText('some_new_code')).toBe('some_new_code')
  })
})
