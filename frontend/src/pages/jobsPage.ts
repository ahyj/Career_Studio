/**
 * 岗位页纯函数：左侧列表客户端分页、JD 图片校验与压缩、分类文案。
 *
 * 为什么单独抽出来：分页边界（空列表、越界页、选中项跳页）和图片限制
 * （类型/体积/最长边）是最容易写错的地方；页面只负责渲染，这里集中判断并好写单测。
 * 后端暂未返回 company / jd_image 时，所有入参都按可选处理，缺字段一律降级为空。
 */

/** 左侧岗位列表每页条数：8 条正好占满一屏，不出现长列滚动。 */
export const PAGE_SIZE = 8

/** JD 图片压缩参数（契约：最长边 ≤1600、JPEG 0.85、data URL ≤800k）。 */
export const JD_IMAGE_MAX_EDGE = 1600
export const JD_IMAGE_QUALITY = 0.85
export const JD_IMAGE_MAX_BYTES = 800 * 1024
/** 原图先粗筛：超过 8MB 的截图压缩收益低且易卡住主线程，直接让用户先裁剪。 */
export const JD_IMAGE_INPUT_MAX_BYTES = 8 * 1024 * 1024
export const JD_IMAGE_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp']

/** JD 原文的两种输入方式：文字与图片可以同时保存，模式只决定当前编辑哪一份。 */
export type JdMode = 'text' | 'image'

/** 总页数：空列表也占 1 页，页面不会出现“第 1/0 页”。 */
export function pageCount(total: number, size = PAGE_SIZE): number {
  const safeSize = Math.max(1, Math.trunc(size) || PAGE_SIZE)
  const safeTotal = Math.max(0, Math.trunc(total) || 0)
  return Math.max(1, Math.ceil(safeTotal / safeSize))
}

/** 把任意页码收敛到 1..总页数：列表增删后旧页码仍可用。 */
export function clampPage(page: number, total: number, size = PAGE_SIZE): number {
  const last = pageCount(total, size)
  const wanted = Number.isFinite(page) ? Math.trunc(page) : 1
  return Math.min(Math.max(1, wanted), last)
}

/** 取某一页的数据；页码越界时自动收敛，避免渲染出空白页。 */
export function pageSlice<T>(items: readonly T[], page: number, size = PAGE_SIZE): T[] {
  const safeSize = Math.max(1, Math.trunc(size) || PAGE_SIZE)
  const current = clampPage(page, items.length, safeSize)
  const start = (current - 1) * safeSize
  return items.slice(start, start + safeSize)
}

/** 条目下标落在第几页（0 基下标）；找不到（-1）按第 1 页处理。 */
export function pageOfIndex(index: number, size = PAGE_SIZE): number {
  const safeSize = Math.max(1, Math.trunc(size) || PAGE_SIZE)
  if (!Number.isFinite(index) || index < 0) return 1
  return Math.floor(Math.trunc(index) / safeSize) + 1
}

/**
 * 校验待上传的 JD 图片。
 * 返回空串表示可用；否则返回给用户看的中文原因（页面就地提示，不发请求）。
 */
export function validateJdImageFile(file?: { type?: string; size?: number } | null): string {
  if (!file) return '没有读到图片文件，请重新选择'
  if (!JD_IMAGE_MIME_TYPES.includes((file.type || '').toLowerCase())) return '只支持 JPG / PNG / WebP 图片'
  if ((file.size ?? 0) > JD_IMAGE_INPUT_MAX_BYTES) return '图片超过 8MB，请先裁剪或换一张更小的截图'
  return ''
}

/**
 * 估算 data URL 的实际字节数（base64 四位表示三字节）。
 * shortcut: 只做体积估算，不做解码校验；最终长度仍以后端校验为准，失败会返回 422。
 */
export function dataUrlBytes(dataUrl: string): number {
  const comma = dataUrl.indexOf(',')
  const base64 = comma >= 0 ? dataUrl.slice(comma + 1) : dataUrl
  const padding = base64.endsWith('==') ? 2 : base64.endsWith('=') ? 1 : 0
  return Math.max(0, Math.floor((base64.length * 3) / 4) - padding)
}

/** 等比缩到最长边不超过 maxEdge；小图不放大。 */
export function fitWithin(width: number, height: number, maxEdge = JD_IMAGE_MAX_EDGE): { width: number; height: number } {
  const longest = Math.max(width, height)
  if (!Number.isFinite(longest) || longest <= 0) return { width: 1, height: 1 }
  if (longest <= maxEdge) return { width: Math.max(1, Math.round(width)), height: Math.max(1, Math.round(height)) }
  const scale = maxEdge / longest
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

/** 解码用户选的图片文件；失败说明不是可用的位图，交给页面提示。 */
function loadImage(file: Blob): Promise<{ width: number; height: number; source: CanvasImageSource }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const image = new Image()
    image.onload = () => {
      URL.revokeObjectURL(url)
      resolve({ width: image.naturalWidth, height: image.naturalHeight, source: image })
    }
    image.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('图片解码失败，请换一张 JPG / PNG / WebP 截图'))
    }
    image.src = url
  })
}

/** 把位图按目标尺寸画到 canvas 并导出 JPEG data URL。 */
function drawJpeg(source: CanvasImageSource, width: number, height: number, quality: number): string {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d')
  if (!context) throw new Error('当前浏览器不支持 canvas，无法压缩图片')
  context.drawImage(source, 0, 0, width, height)
  return canvas.toDataURL('image/jpeg', quality)
}

/**
 * 压缩 JD 截图：先按最长边 1600 缩放，再以 JPEG 0.85 导出；
 * 体积仍超过 800KB 时继续按 80% 缩边重试，最多 6 次后报错，避免无限循环。
 * 只在浏览器里调用（依赖 canvas），单测只覆盖上面的纯计算部分。
 */
export async function compressJdImageFile(
  file: Blob,
  maxEdge = JD_IMAGE_MAX_EDGE,
  quality = JD_IMAGE_QUALITY,
  maxBytes = JD_IMAGE_MAX_BYTES,
): Promise<string> {
  const image = await loadImage(file)
  let { width, height } = fitWithin(image.width, image.height, maxEdge)
  for (let attempt = 0; attempt < 6; attempt += 1) {
    const dataUrl = drawJpeg(image.source, width, height, quality)
    if (dataUrlBytes(dataUrl) <= maxBytes) return dataUrl
    width = Math.max(1, Math.round(width * 0.8))
    height = Math.max(1, Math.round(height * 0.8))
  }
  throw new Error('图片压缩后仍超过 800KB，请换一张更小的 JD 截图')
}

/**
 * 打开岗位时的默认模式：只有图片、没有文字时才进图片模式。
 * 这样已有文字 JD 的岗位不会被强制切走。
 */
export function initialJdMode(jdText?: string | null, jdImage?: string | null): JdMode {
  return jdImage && !(jdText || '').trim() ? 'image' : 'text'
}

/** 报告/列表头部文案：「公司 · 岗位名」；公司为空时只显示岗位名。 */
export function companyLabel(company?: string | null, title?: string | null): string {
  const name = (company || '').trim()
  const heading = (title || '').trim()
  if (name && heading) return `${name} · ${heading}`
  return name || heading || '未命名岗位'
}

const REQUIREMENT_PLACEHOLDER: Record<string, string> = {
  skill: '例如：熟练使用 Python 与 SQL 做数据处理',
  experience: '例如：5 年以上后端开发经验',
  education: '例如：本科及以上，计算机相关专业',
  certificate: '例如：持有 CET-6 或同等英语证书',
  other: '例如：可接受每周到岗 4 天',
}

/** 要求描述的示例占位符：按分类给例子，比统一的“请输入”更容易写对。 */
export function requirementPlaceholder(category?: string): string {
  return REQUIREMENT_PLACEHOLDER[category || ''] || '一行写一条能核对的要求'
}
