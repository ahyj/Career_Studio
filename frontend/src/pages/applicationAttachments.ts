/**
 * 投递记录的 JD 截图工具：校验、等比压缩为 data URL。
 *
 * 为什么单独放这里：投递页只需要图片校验与压缩，不应再依赖已下线的岗位页
 * `jobsPage.ts`；页面只负责文件选择与提示，纯计算/浏览器 canvas 逻辑集中在这里。
 */
export const JD_IMAGE_MAX_EDGE = 1600
export const JD_IMAGE_QUALITY = 0.85
export const JD_IMAGE_MAX_BYTES = 800 * 1024
export const JD_IMAGE_INPUT_MAX_BYTES = 8 * 1024 * 1024
export const JD_IMAGE_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp']

export function validateJdImageFile(file?: { type?: string; size?: number } | null): string {
  if (!file) return '没有读到图片文件，请重新选择'
  if (!JD_IMAGE_MIME_TYPES.includes((file.type || '').toLowerCase())) return '只支持 JPG / PNG / WebP 图片'
  if ((file.size ?? 0) > JD_IMAGE_INPUT_MAX_BYTES) return '图片超过 8MB，请先裁剪或换一张更小的截图'
  return ''
}

function dataUrlBytes(dataUrl: string): number {
  const comma = dataUrl.indexOf(',')
  const base64 = comma >= 0 ? dataUrl.slice(comma + 1) : dataUrl
  const padding = base64.endsWith('==') ? 2 : base64.endsWith('=') ? 1 : 0
  return Math.max(0, Math.floor((base64.length * 3) / 4) - padding)
}

function fitWithin(width: number, height: number, maxEdge = JD_IMAGE_MAX_EDGE): { width: number; height: number } {
  const longest = Math.max(width, height)
  if (!Number.isFinite(longest) || longest <= 0) return { width: 1, height: 1 }
  if (longest <= maxEdge) return { width: Math.max(1, Math.round(width)), height: Math.max(1, Math.round(height)) }
  const scale = maxEdge / longest
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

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

function drawJpeg(source: CanvasImageSource, width: number, height: number, quality: number): string {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d')
  if (!context) throw new Error('当前浏览器不支持 canvas，无法压缩图片')
  context.drawImage(source, 0, 0, width, height)
  return canvas.toDataURL('image/jpeg', quality)
}

/** 压缩用户上传的 JD 截图；超过 800KB 继续缩边，最多 6 次。 */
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
