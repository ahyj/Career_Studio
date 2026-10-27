/**
 * 资料库“生成简历草稿”入口的显示条件。
 * 后端 resume-draft 只接受已提取出 OCR 文本的 PDF；kind 为 'ocr' 说明当前对话框读到的正是 OCR 文本，
 * 没有 OCR 文本时接口无内容可抽取，按钮必须隐藏而不是点了再报错。
 */
export function canGenerateResumeDraft(filename: string, kind: string) {
  return kind === 'ocr' && filename.toLowerCase().endsWith('.pdf')
}
