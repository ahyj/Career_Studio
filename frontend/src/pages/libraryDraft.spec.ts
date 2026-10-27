import { describe, expect, it } from 'vitest'
import { canGenerateResumeDraft } from './libraryDraft'

describe('canGenerateResumeDraft', () => {
  it('OCR 文本 + PDF 时显示生成入口（扩展名大小写不敏感）', () => {
    expect(canGenerateResumeDraft('简历.pdf', 'ocr')).toBe(true)
    expect(canGenerateResumeDraft('简历.PDF', 'ocr')).toBe(true)
  })

  it('非 OCR 文本或非 PDF 时隐藏，避免无内容可抽取', () => {
    expect(canGenerateResumeDraft('简历.pdf', 'extract')).toBe(false)
    expect(canGenerateResumeDraft('简历.pdf', '')).toBe(false)
    expect(canGenerateResumeDraft('简历.docx', 'ocr')).toBe(false)
  })
})
