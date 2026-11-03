<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  PREVIEW_HTML_DEBOUNCE_MS,
  debounce,
  previewBody,
  previewRenderUrl,
  readErrorMessage,
} from '../pages/documentStudio'
import type { SaveItem } from '../pages/resumeSave'

/**
 * 简历实时预览（契约 §4.2）：服务端渲染 HTML，再内联进组件自己的 shadow root。
 *
 * 为什么不用 iframe：iframe 换内容要重新加载文档，会闪白/重新排版；shadow root 只做
 * 内容替换，样式又与应用 CSS 隔离。为什么不在前端拼简历字段：投影和模板只在服务端，
 * 前端复制一份必然和导出 PDF 漂移。
 *
 * 行为约定：props 深度变化 → 120ms 防抖 → POST preview-html → DOMParser 取 style 与 body
 * 注入 shadow root；序号丢弃过期响应（连打时只让最后一次落地）；首次显示 loading，
 * 后续更新不清空不闪烁；失败保留上一次内容并在顶部挂错误条。
 * A4 纸面宽固定 794px，按容器宽度 transform: scale() 自适应，ResizeObserver 跟随容器。
 *
 * props  versionId 版本 id（必填）；items 未保存的本地条目；templateVersionId 模板版本；
 *        fontSize/fontFamily/lineHeight/marginMm 版式参数（与导出共用同一组值）。
 * emits  rendered(heightPx) 缩放后的视觉高度，父级可据此调整外层布局。
 * expose reload() 立即重渲染（跳过防抖），用于「刷新预览」按钮。
 */

/** A4 在 96dpi 下的宽度与高度：预览页面的设计基准尺寸，缩放都相对宽度计算。 */
const A4_WIDTH_PX = 794
const A4_HEIGHT_PX = 1123

/**
 * shadow root 内部基础样式：host 只做容器，.sheet 才是那张 A4 纸。
 * min-height 用 A4 高度：内容少时也保持一张整纸的观感；内容超出时自然向下延伸（多页场景）。
 */
const BASE_CSS = `:host{display:block;width:100%}.sheet{width:${A4_WIDTH_PX}px;min-height:${A4_HEIGHT_PX}px;background:#fff;transform-origin:top left;}`

const props = withDefaults(
  defineProps<{
    versionId: string
    items: SaveItem[]
    templateVersionId?: string
    fontSize?: number
    fontFamily?: string
    lineHeight?: number
    marginMm?: number
    /** 用户在预览栏选择的缩放倍率；1 = 自适应右栏，>1 放大并在预览内滚动。 */
    zoom?: number
  }>(),
  { templateVersionId: '', fontSize: 10.5, fontFamily: 'Microsoft YaHei', lineHeight: 1.55, marginMm: 16, zoom: 1 },
)

const emit = defineEmits<{ rendered: [heightPx: number]; pages: [count: number] }>()

const stage = ref<HTMLElement | null>(null)
const host = ref<HTMLElement | null>(null)
const loading = ref(false)
const hasRendered = ref(false)
const errorText = ref('')

let root: ShadowRoot | null = null
let observer: ResizeObserver | null = null
let requestSeq = 0
let disposed = false
let lastWidth = 0

const scheduleRender = debounce(() => {
  void render()
}, PREVIEW_HTML_DEBOUNCE_MS)

// items/layout/版式任一变化都排进同一防抖：连续输入只发最后一次请求。
watch(
  () => [props.versionId, props.items, props.templateVersionId, props.fontSize, props.fontFamily, props.lineHeight, props.marginMm],
  scheduleRender.run,
  { deep: true },
)

// 缩放只改 transform 与容器尺寸，不重新请求模板 HTML。
watch(
  () => props.zoom,
  () => {
    measure()
  },
)

async function render() {
  if (!props.versionId || disposed) return
  const seq = (requestSeq += 1)
  loading.value = true
  try {
    const response = await fetch(previewRenderUrl(props.versionId), {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(
        previewBody({
          items: props.items,
          templateVersionId: props.templateVersionId,
          options: {
            fontSize: props.fontSize,
            fontFamily: props.fontFamily,
            lineHeight: props.lineHeight,
            marginMm: props.marginMm,
          },
        }),
      ),
    })
    if (!response.ok) throw new Error(await readErrorMessage(response, '预览渲染失败，请检查后端渲染服务'))
    const html = await response.text()
    if (seq !== requestSeq || disposed) return
    applyHtml(html)
    errorText.value = ''
    hasRendered.value = true
  } catch (cause) {
    // 失败时只挂错误条，上一次成功的内容继续显示：预览变空白比报错更难排查。
    if (seq !== requestSeq || disposed) return
    errorText.value = cause instanceof Error ? cause.message : '预览渲染失败'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function applyHtml(html: string) {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  const styles = Array.from(doc.querySelectorAll('style'))
    .map((node) => node.textContent ?? '')
    .join('\n')
  const sheet = window.document.createElement('div')
  sheet.className = 'sheet'
  // 直接搬解析出的 body 元素：模板 CSS 的 body{} / .lines h2 才能命中，
  // body 上的 class 与内联 CSS 变量（--accent/--line）也原样保留。
  sheet.appendChild(doc.body)
  const style = window.document.createElement('style')
  style.textContent = `${BASE_CSS}\n${styles}`
  root?.replaceChildren(style, sheet)
  measure()
  // 首帧时预览 shell 可能还没完成布局（clientHeight=0），下一帧再量一次，避免一页纸被裁。
  requestAnimationFrame(() => {
    if (!disposed) measure()
  })
}

/**
 * 缩放后同步页面尺寸：
 * - 未缩放时页面自适应右栏，内容 ≤1 页不出滚动条；内容超过 1 页时内部滚动；
 * - 用户点放大/缩小时，页面按 zoom 倍率变大变小；超出预览框后由预览框滚动。
 * shadow 内容不参与父级布局，所以 stage 与 host 的尺寸都必须在这里手动写回。
 */
function measure() {
  const sheet = root?.querySelector<HTMLElement>('.sheet')
  const hostEl = host.value
  const stageEl = stage.value
  if (!sheet || !hostEl || !stageEl) return
  const styles = getComputedStyle(stageEl)
  const paddingX = (parseFloat(styles.paddingLeft) || 0) + (parseFloat(styles.paddingRight) || 0)
  const paddingY = (parseFloat(styles.paddingTop) || 0) + (parseFloat(styles.paddingBottom) || 0)
  const availableWidth = Math.max(0, (stageEl.clientWidth || A4_WIDTH_PX) - paddingX)
  const widthScale = Math.min(1, availableWidth / A4_WIDTH_PX)
  // 右栏高度 = 预览 shell 的可视高度；减去 stage 内边距后按 A4 高度折算，避免整页被裁掉。
  const shellHeight = stageEl.closest('.preview-shell')?.clientHeight ?? 0
  const heightScale = shellHeight > paddingY ? (shellHeight - paddingY) / A4_HEIGHT_PX : 1
  const fitScale = Math.max(0.15, Math.min(widthScale, heightScale))
  const zoom = Math.min(2.5, Math.max(0.5, Number(props.zoom) || 1))
  const scale = fitScale * zoom
  sheet.style.transform = `scale(${scale})`
  const pageHeight = Math.ceil(A4_HEIGHT_PX * scale)
  const pageWidth = Math.ceil(A4_WIDTH_PX * scale)
  hostEl.style.width = `${pageWidth}px`
  hostEl.style.margin = pageWidth < availableWidth ? '0 auto' : '0'
  const contentHeight = Math.ceil(sheet.scrollHeight * scale)
  hostEl.style.height = `${contentHeight}px`
  // 预览框高度取“一页 A4”和 shell 高度的较小值：缩小后不铺满，放大后可滚动。
  const stageHeight = shellHeight > paddingY ? Math.min(pageHeight + paddingY, shellHeight) : pageHeight + paddingY
  stageEl.style.height = `${Math.max(120, stageHeight)}px`
  stageEl.style.overflowY = pageHeight + paddingY > stageHeight + 1 || contentHeight > pageHeight + 1 ? 'auto' : 'hidden'
  stageEl.style.overflowX = pageWidth + paddingX > stageEl.clientWidth ? 'auto' : 'hidden'
  const pages = Math.max(1, Math.ceil(sheet.scrollHeight / A4_HEIGHT_PX))
  emit('rendered', contentHeight)
  emit('pages', pages)
}

function reload() {
  scheduleRender.cancel()
  void render()
}

onMounted(() => {
  const hostEl = host.value
  if (!hostEl) return
  root = hostEl.attachShadow({ mode: 'open' })
  observer = new ResizeObserver((entries) => {
    // 只对宽度变化响应：高度是本组件写回去的，跟着高度重算会自我触发。
    const width = entries[0]?.contentRect.width ?? 0
    if (width === lastWidth) return
    lastWidth = width
    measure()
  })
  if (stage.value) observer.observe(stage.value)
  void render()
})

onBeforeUnmount(() => {
  disposed = true
  // 卸载后不能再发请求/改状态：取消未触发的防抖并断开 ResizeObserver。
  scheduleRender.cancel()
  observer?.disconnect()
  observer = null
  root = null
})

defineExpose({ reload })
</script>

<template>
  <div class="live-preview">
    <p v-if="errorText" class="error-bar" role="alert">{{ errorText }}</p>
    <div ref="stage" class="stage" role="region" aria-label="简历实时预览" :aria-busy="loading">
      <div ref="host" class="paper" />
      <div v-if="loading && !hasRendered" class="first-loading">正在渲染预览…</div>
    </div>
  </div>
</template>

<style scoped>
/* 只改外壳观感：浅灰工作台托住白色纸张，shadow root 内的服务端 HTML 一律不动。
   工作台上不放底纹/渐变（规范 §3：不用装饰效果），纸张靠留白与一层很浅的落影区分。 */
.live-preview {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  min-width: 0;
}
.stage {
  position: relative;
  min-width: 0;
  padding: 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--soft);
}
/* min-width:0 必须留在纸面上：shadow 里的 A4 纸固定 794px，否则会把父级轨道撑出横向滚动。 */
.paper {
  width: 100%;
  min-width: 0;
  overflow: hidden;
  border-radius: 2px;
  background: var(--surface);
  box-shadow: 0 6px 18px rgb(32 35 38 / 10%);
}
.first-loading {
  position: absolute;
  inset: 20px;
  display: grid;
  place-items: center;
  border-radius: 2px;
  background: var(--surface);
  color: var(--muted);
  font-size: 13px;
}
/* 错误条只解释失败，不遮住上一次成功的内容；用提醒棕而不是大面积红色。 */
.error-bar {
  margin: 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--state-warn-bg);
  color: var(--warn);
  font-size: 12px;
  line-height: 1.55;
}
@media (max-width: 680px) {
  .stage {
    padding: 12px;
  }
  .first-loading {
    inset: 12px;
  }
}
</style>
