/**
 * 文档导出的纯函数层：模板卡片与版式缩略图元数据、预览 URL、DOCX 下载 URL、
 * 选项防抖、错误文案提取、页数提示文案。
 *
 * 为什么单独拆出来：TemplatePicker / LivePreview / DocumentPanel 只负责数据装配与渲染，
 * URL 拼接、请求体构造、防抖、文案这些「一改就影响导出结果」的逻辑放在纯函数里，
 * 才能用 vitest 直接覆盖，不用挂 DOM。
 * 依赖契约 docs/archive/handoffs/2026-11-01-resume-workspace-v2-contract.md §3、§4。
 */
import type { SaveItem } from './resumeSave'

/** 版式缩略图的色块语义：标题块用品牌绿，正文块浅绿，细线块深一档。 */
export type GlyphTone = 'accent' | 'body' | 'rule'

/** 缩略图里的一块：area 对应 CSS grid-template-areas 的区域名。 */
export type GlyphBlock = { area: string; tone: GlyphTone }

/** 一套版式的缩略图元数据：用页面骨架色块让 6 套模板一眼可分，不依赖外部图片。 */
export type GlyphSpec = { columns: string; rows: string; areas: string; blocks: GlyphBlock[] }

/** 后端 /api/templates 返回的模板条目（字段与契约 §3.1 一致）。 */
export type TemplateOption = {
  template_id: string
  name: string
  description: string
  version_id: string
  number: number
  layout: string
}

/** 画廊卡片视图模型：接口数据 + 缩略图元数据 + 选中态。 */
export type TemplateCard = {
  versionId: string
  name: string
  description: string
  layout: string
  glyph: GlyphSpec
  active: boolean
}

/** 预览/生成共用的版式参数；字符串值直接来自 el-select，避免来回转换。 */
export type StudioOptions = {
  fontSize: string
  fontFamily: string
  lineHeight: string
  marginMm: number
}

/**
 * 导出面板的版式参数（契约 §4.3）：字号/行高是 number。
 * 为什么不复用 StudioOptions：preview-html 与 documents 两个新端点提交的都是数值，
 * 面板控件直接持有数值可以少一层字符串↔数字转换；StudioOptions 只留给既有
 * preview.pdf 查询串（需要字符串原样拼进 URL）。
 */
export type DocumentOptions = {
  fontSize: number
  fontFamily: string
  lineHeight: number
  marginMm: number
}

/** preview-html 请求体（契约 §3）；缺省 template_version_id 由后端回落到第一条已发布模板。 */
export type PreviewBody = {
  template_version_id?: string
  options: { font_size: number; font_family: string; line_height: number; margin_mm: number }
  items: SaveItem[]
}

export const MARGIN_MIN_MM = 10
export const MARGIN_MAX_MM = 24
export const MARGIN_DEFAULT_MM = 16
/** PDF 预览防抖间隔：拖动滑块会连续触发，400ms 内只发一次 PDF 渲染。 */
export const PREVIEW_DEBOUNCE_MS = 400
/**
 * 实时预览防抖间隔（契约 §4.2 固定 120ms）。
 * 为什么比 PDF 预览短：preview-html 只渲染 HTML 不排版 PDF，开销小；用户要求「不要 1 秒延迟」。
 */
export const PREVIEW_HTML_DEBOUNCE_MS = 120

/**
 * 模板版式的页面骨架（当前 9 套，名称/结构对齐参考项目 resume-builder）。
 * 结构差异必须落在 grid 区域上：单栏=通栏块；双栏=通栏标题 + 侧栏；紧凑=密集细行；
 * 简约=顶部色块 + 时间线细轨；优雅=居中窄栏夹细线；开放两栏=左侧信息栏贯穿；
 * 标题背景色/浅色=整块色头；经典模板=蓝色小标题 + 细线。
 */
export const TEMPLATE_GLYPHS: Record<string, GlyphSpec> = {
  single_column: {
    columns: '1fr',
    rows: '5px 1fr 1fr',
    areas: '"head" "body" "foot"',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  two_column: {
    columns: '0.9fr 1.5fr',
    rows: '5px 1fr',
    areas: '"head head" "side body"',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'side', tone: 'body' },
      { area: 'body', tone: 'body' },
    ],
  },
  compact: {
    columns: '1fr',
    rows: 'repeat(5, 1fr)',
    areas: '"a" "b" "c" "d" "e"',
    blocks: [
      { area: 'a', tone: 'accent' },
      { area: 'b', tone: 'rule' },
      { area: 'c', tone: 'rule' },
      { area: 'd', tone: 'rule' },
      { area: 'e', tone: 'rule' },
    ],
  },
  modern: {
    columns: '3px 1fr',
    rows: '9px 1fr 1fr',
    areas: '"head head" "rail body" "rail foot"',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'rail', tone: 'rule' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  elegant: {
    columns: '0.3fr 1fr 0.3fr',
    rows: '5px 2px 1fr 2px 1fr',
    areas: '". head ." ". rule1 ." ". body ." ". rule2 ." ". foot ."',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'rule1', tone: 'rule' },
      { area: 'body', tone: 'body' },
      { area: 'rule2', tone: 'rule' },
      { area: 'foot', tone: 'body' },
    ],
  },
  open: {
    columns: '0.8fr 1.4fr',
    rows: '5px 1fr 1fr',
    areas: '"side head" "side body" "side foot"',
    blocks: [
      { area: 'side', tone: 'body' },
      { area: 'head', tone: 'accent' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  // 以下 5 套为 2026-11-03 对齐参考项目新增的版式骨架。
  bizblue: {
    columns: '1fr',
    rows: '4px 4px 1fr 1fr',
    areas: '"head" "rule" "body" "foot"',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'rule', tone: 'rule' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  clean: {
    columns: '0.35fr 1fr 0.35fr',
    rows: '5px 1fr 1fr',
    areas: '". head ." ". body ." ". foot ."',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  classic: {
    columns: '0.9fr 1.5fr',
    rows: '5px 1fr 1fr',
    areas: '"head head" "side body" "side foot"',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'side', tone: 'body' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  titlebg: {
    columns: '1fr',
    rows: '12px 1fr 1fr',
    areas: '"head" "body" "foot"',
    blocks: [
      { area: 'head', tone: 'accent' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
  titlebglight: {
    columns: '3px 1fr',
    rows: '9px 1fr 1fr',
    areas: '"rail head" "rail body" "rail foot"',
    blocks: [
      { area: 'rail', tone: 'rule' },
      { area: 'head', tone: 'accent' },
      { area: 'body', tone: 'body' },
      { area: 'foot', tone: 'body' },
    ],
  },
}

/**
 * 取版式缩略图。
 * 未知 layout（例如未来新增版式、或旧数据）回落到单栏骨架：宁可少表达，也不留空白卡片。
 */
export function glyphFor(layout: string): GlyphSpec {
  return TEMPLATE_GLYPHS[layout] ?? TEMPLATE_GLYPHS.single_column
}

/**
 * 组装画廊卡片。
 * 顺序沿用接口顺序（后端已按发布顺序返回），选中态由当前模板版本决定，
 * 让「哪一套正在预览」不依赖组件里的字符串比较。
 */
export function templateCards(templates: TemplateOption[], activeVersionId: string): TemplateCard[] {
  return templates.map((template) => ({
    versionId: template.version_id,
    name: template.name,
    description: template.description,
    layout: template.layout,
    glyph: glyphFor(template.layout),
    active: template.version_id === activeVersionId,
  }))
}

/**
 * 构造 PDF 预览 URL。
 * 参数与生成 PDF 时提交的 options 同名，保证「预览看到的版式 = 导出的版式」；
 * t 是缓存破坏参数（每次刷新都要变，否则 iframe 复用旧 PDF），bust 可注入便于测试。
 */
export function previewUrl(
  versionId: string,
  templateVersionId: string,
  options: StudioOptions,
  bust: number | string = Date.now(),
): string {
  const query = new URLSearchParams({
    template_version_id: templateVersionId,
    font_size: options.fontSize,
    font_family: options.fontFamily,
    line_height: options.lineHeight,
    margin_mm: String(options.marginMm),
    t: String(bust),
  })
  // navpanes/view 是 PDF 阅读器参数，去掉侧栏并按页宽展示，预览更接近 A4 纸面。
  return `/api/resume-versions/${encodeURIComponent(versionId)}/preview.pdf?${query}#navpanes=0&view=FitH`
}

/**
 * 构造 DOCX 下载 URL（契约 §4：GET /api/resume-versions/{vid}/docx）。
 * DOCX 只接受 confirmed 版本，调用方必须先保证 versionId 来自确认版本列表。
 */
export function docxUrl(versionId: string, templateVersionId: string): string {
  const query = new URLSearchParams({ template_version_id: templateVersionId })
  return `/api/resume-versions/${encodeURIComponent(versionId)}/docx?${query}`
}

/**
 * 构造实时预览端点 URL（契约 §3）。
 * 为什么是 POST：要带上未保存的本地条目，GET 放不下 200 条 item 且会撑爆 URL 长度。
 */
export function previewRenderUrl(versionId: string): string {
  return `/api/resume-versions/${encodeURIComponent(versionId)}/preview-html`
}

/**
 * 构造 preview-html 请求体（契约 §3）。
 * 参数与「生成 PDF」提交的 options 同名同值，保证实时预览与最终导出版式一致；
 * 空 templateVersionId 省略而不是传空串，交给后端回落第一条已发布模板（同 preview 端点）。
 */
export function previewBody(input: {
  items: SaveItem[]
  templateVersionId?: string
  options: DocumentOptions
}): PreviewBody {
  const body: PreviewBody = {
    options: {
      font_size: input.options.fontSize,
      font_family: input.options.fontFamily,
      line_height: input.options.lineHeight,
      margin_mm: input.options.marginMm,
    },
    items: input.items,
  }
  if (input.templateVersionId) body.template_version_id = input.templateVersionId
  return body
}

/**
 * 从失败响应里取后端错误信息（后端统一 `{code, message, details?}` 包在 detail 里）。
 * 解析失败一律回落 fallback：错误提示不能因为响应不是 JSON 就变成空白。
 */
export async function readErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body = await response.json()
    return typeof body?.detail?.message === 'string' ? body.detail.message : fallback
  } catch {
    return fallback
  }
}

/**
 * 防抖包装。
 * 用于版式控件：字号/字体/行高/页边距任一变化都调用 run，只有最后一次真正刷新预览。
 * cancel 必须在组件卸载时调用，避免卸载后 setState。
 */
export function debounce<A extends unknown[]>(fn: (...args: A) => void, wait = PREVIEW_DEBOUNCE_MS) {
  let timer: ReturnType<typeof setTimeout> | null = null
  return {
    run: (...args: A) => {
      if (timer !== null) clearTimeout(timer)
      timer = setTimeout(() => {
        timer = null
        fn(...args)
      }, wait)
    },
    cancel: () => {
      if (timer !== null) clearTimeout(timer)
      timer = null
    },
  }
}

/** 页数标签；未知或 0 页返回空串，避免预览栏出现「0 页」这种假信息。 */
export function pageCountLabel(pages: number | null | undefined): string {
  return pages && pages > 0 ? `${pages} 页` : ''
}

/** 超过 2 页的提醒；1–2 页不打扰用户，返回空串。 */
export function pageCountWarning(pages: number | null | undefined): string {
  return pages && pages > 2 ? '内容超过 2 页，建议精简到 1–2 页再投递。' : ''
}

/** 生成完成提示；页数缺失按 1 页兜底，超 2 页追加精简建议。 */
export function generatedNotice(pages: number | null | undefined): string {
  if (pages && pages > 2) return `PDF 已生成，共 ${pages} 页；超过 2 页，建议精简后重新生成`
  return `PDF 已生成，共 ${pages || 1} 页`
}
