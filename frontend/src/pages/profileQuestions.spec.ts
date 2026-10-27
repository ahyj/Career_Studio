import { describe, expect, it } from 'vitest'
import { buildProfileAnswers, normalizeProfileQuestions } from './profileQuestions'

describe('normalizeProfileQuestions', () => {
  it('保留合法条目并裁剪文本，缺失文本降级为空串', () => {
    const rows = normalizeProfileQuestions([
      { requirement_id: ' r1 ', requirement_text: ' 熟悉 Python ', question: ' 你用过哪些项目？ ', status: 'unknown' },
      { requirement_id: 'r2', question: '有没有量化结果？' },
    ])

    expect(rows).toEqual([
      { requirement_id: 'r1', requirement_text: '熟悉 Python', question: '你用过哪些项目？', status: 'unknown' },
      { requirement_id: 'r2', requirement_text: '', question: '有没有量化结果？', status: '' },
    ])
  })

  it('丢弃缺少 requirement_id 或 question 的条目', () => {
    const rows = normalizeProfileQuestions([
      { requirement_id: '', question: '空 id' },
      { requirement_id: 'r1', question: '   ' },
      { question: '缺 id' },
      { requirement_id: 'r2', question: '有效问题' },
    ])

    expect(rows.map((row) => row.requirement_id)).toEqual(['r2'])
  })

  it('重复 requirement_id 只保留第一条，非数组输入返回空列表', () => {
    const rows = normalizeProfileQuestions([
      { requirement_id: 'r1', question: '第一条' },
      { requirement_id: 'r1', question: '重复条目' },
    ])

    expect(rows).toHaveLength(1)
    expect(rows[0].question).toBe('第一条')
    expect(normalizeProfileQuestions(null)).toEqual([])
    expect(normalizeProfileQuestions({ questions: [] })).toEqual([])
  })
})

describe('buildProfileAnswers', () => {
  const questions = [
    { requirement_id: 'r1', requirement_text: '熟悉 Python', question: '问题一', status: 'unknown' },
    { requirement_id: 'r2', requirement_text: '英语流利', question: '问题二', status: 'missing_evidence' },
    { requirement_id: 'r3', requirement_text: '带团队', question: '问题三', status: 'unknown' },
  ]

  it('只提交非空答案，并去掉首尾空白', () => {
    const answers = buildProfileAnswers(questions, { r1: '  用 Python 做过爬虫  ', r2: '   ', r3: '带过 3 人小组' })

    expect(answers).toEqual([
      { requirement_id: 'r1', text: '用 Python 做过爬虫' },
      { requirement_id: 'r3', text: '带过 3 人小组' },
    ])
  })

  it('全部为空时返回空列表，调用方据此禁用提交', () => {
    expect(buildProfileAnswers(questions, {})).toEqual([])
    expect(buildProfileAnswers(questions, { r1: ' ', r2: '\n' })).toEqual([])
  })
})
