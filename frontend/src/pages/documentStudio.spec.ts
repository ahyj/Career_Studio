import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  MARGIN_DEFAULT_MM,
  PREVIEW_DEBOUNCE_MS,
  PREVIEW_HTML_DEBOUNCE_MS,
  TEMPLATE_GLYPHS,
  debounce,
  docxUrl,
  generatedNotice,
  glyphFor,
  pageCountLabel,
  pageCountWarning,
  previewBody,
  previewRenderUrl,
  previewUrl,
  readErrorMessage,
  templateCards,
  type StudioOptions,
  type TemplateOption,
} from './documentStudio'
import type { SaveItem } from './resumeSave'

const options: StudioOptions = { fontSize: '10.5', fontFamily: 'Microsoft YaHei', lineHeight: '1.55', marginMm: 16 }
const panelOptions = { fontSize: 10.5, fontFamily: 'SimSun', lineHeight: 1.55, marginMm: 16 }
const items: SaveItem[] = [
  { item_type: 'basics', data: { name: '张明' }, position: 0, visible: true },
  { item_type: 'layout', data: { section_order: ['experience'] }, position: 1, visible: true },
]

function template(layout: string, versionId = `v-${layout}`): TemplateOption {
  return { template_id: `t-${layout}`, name: `${layout} 模板`, description: '示例描述', version_id: versionId, number: 2, layout }
}

afterEach(() => {
  vi.useRealTimers()
})

describe('glyphFor', () => {
  it('契约中的 6 套版式都有各自骨架，且区域定义互不相同', () => {
    const layouts = ['single_column', 'two_column', 'compact', 'modern', 'elegant', 'open']
    const specs = layouts.map((layout) => glyphFor(layout))

    expect(specs.every((spec) => spec.blocks.length > 0)).toBe(true)
    expect(new Set(specs.map((spec) => `${spec.columns}|${spec.rows}|${spec.areas}`)).size).toBe(6)
  })

  it('未知版式回落到单栏骨架，而不是空白缩略图', () => {
    expect(glyphFor('not_a_layout')).toEqual(TEMPLATE_GLYPHS.single_column)
  })
})

describe('templateCards', () => {
  it('保留接口顺序，并为每张卡片带缩略图与选中态', () => {
    const cards = templateCards([template('single_column'), template('two_column'), template('modern')], 'v-two_column')

    expect(cards.map((card) => card.versionId)).toEqual(['v-single_column', 'v-two_column', 'v-modern'])
    expect(cards.map((card) => card.active)).toEqual([false, true, false])
    expect(cards[2].glyph).toEqual(glyphFor('modern'))
    expect(cards[0]).toMatchObject({ name: 'single_column 模板', description: '示例描述', layout: 'single_column' })
  })

  it('接口返回空列表时不凭空造卡片', () => {
    expect(templateCards([], 'v-any')).toEqual([])
  })
})

describe('previewUrl', () => {
  it('带全部版式参数、缓存破坏参数与 PDF 阅读器参数', () => {
    const url = previewUrl('vid-1', 'tpl-1', options, 1700000000000)

    expect(url.startsWith('/api/resume-versions/vid-1/preview.pdf?')).toBe(true)
    expect(url).toContain('template_version_id=tpl-1')
    expect(url).toContain('font_size=10.5')
    expect(url).toContain('font_family=Microsoft+YaHei')
    expect(url).toContain('line_height=1.55')
    expect(url).toContain('margin_mm=16')
    expect(url).toContain('t=1700000000000')
    expect(url.endsWith('#navpanes=0&view=FitH')).toBe(true)
  })

  it('页边距变化会改变 URL，缓存破坏参数默认取当前时间', () => {
    const narrow = previewUrl('vid-1', 'tpl-1', { ...options, marginMm: 10 }, 1)
    const wide = previewUrl('vid-1', 'tpl-1', { ...options, marginMm: 24 }, 1)
    const now = vi.spyOn(Date, 'now').mockReturnValue(1700000000123)
    const fresh = previewUrl('vid-1', 'tpl-1', options)
    now.mockRestore()

    expect(narrow).toContain('margin_mm=10')
    expect(wide).toContain('margin_mm=24')
    expect(narrow).not.toBe(wide)
    expect(fresh).toContain('t=1700000000123')
  })
})

describe('docxUrl', () => {
  it('拼出 /docx 端点并带模板版本参数', () => {
    expect(docxUrl('vid-9', 'tpl-9')).toBe('/api/resume-versions/vid-9/docx?template_version_id=tpl-9')
  })

  it('版本 id 做 URL 编码，避免特殊字符破坏路径', () => {
    expect(docxUrl('a/b', 'tpl 9')).toContain('/api/resume-versions/a%2Fb/docx?')
    expect(docxUrl('a/b', 'tpl 9')).toContain('template_version_id=tpl+9')
  })
})

describe('previewRenderUrl', () => {
  it('拼出 POST /preview-html 端点，并对版本 id 做 URL 编码', () => {
    expect(previewRenderUrl('vid-1')).toBe('/api/resume-versions/vid-1/preview-html')
    expect(previewRenderUrl('a/b')).toBe('/api/resume-versions/a%2Fb/preview-html')
  })
})

describe('previewBody', () => {
  it('把面板数值参数映射成契约的 snake_case，并原样带上未保存条目', () => {
    const body = previewBody({ items, templateVersionId: 'tpl-1', options: panelOptions })

    expect(body).toEqual({
      template_version_id: 'tpl-1',
      options: { font_size: 10.5, font_family: 'SimSun', line_height: 1.55, margin_mm: 16 },
      items,
    })
  })

  it('模板 id 为空时省略该字段，交给后端回落第一条已发布模板', () => {
    const body = previewBody({ items, templateVersionId: '', options: panelOptions })

    expect('template_version_id' in body).toBe(false)
    expect(JSON.parse(JSON.stringify(body)).options.margin_mm).toBe(16)
  })

  it('返回体可直接 JSON 序列化（fetch body 用）', () => {
    const serialized = JSON.stringify(previewBody({ items, templateVersionId: 'tpl-1', options: panelOptions }))

    expect(serialized).toContain('"item_type":"basics"')
    expect(serialized).toContain('"font_size":10.5')
  })
})

describe('readErrorMessage', () => {
  it('取后端统一错误结构里的 detail.message', async () => {
    const response = new Response(JSON.stringify({ detail: { code: 'template_not_found', message: '模板不存在' } }), {
      status: 400,
    })

    expect(await readErrorMessage(response, '默认错误')).toBe('模板不存在')
  })

  it('响应不是 JSON 时回落 fallback，而不是把错误提示变成空白', async () => {
    const response = new Response('<html>500</html>', { status: 500 })

    expect(await readErrorMessage(response, '默认错误')).toBe('默认错误')
  })
})

describe('debounce', () => {
  it('防抖间隔内的多次触发只执行最后一次', () => {
    vi.useFakeTimers()
    const spy = vi.fn()
    const { run } = debounce(spy, PREVIEW_DEBOUNCE_MS)

    run()
    vi.advanceTimersByTime(200)
    run()
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS - 100)
    expect(spy).not.toHaveBeenCalled()
    vi.advanceTimersByTime(100)
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('cancel 后不再触发，用于组件卸载', () => {
    vi.useFakeTimers()
    const spy = vi.fn()
    const { run, cancel } = debounce(spy, 400)

    run()
    cancel()
    vi.advanceTimersByTime(1000)
    expect(spy).not.toHaveBeenCalled()
  })

  it('透传最后一次调用的参数', () => {
    vi.useFakeTimers()
    const spy = vi.fn((value: number) => value)
    const { run } = debounce(spy, 400)

    run(10)
    run(16)
    vi.advanceTimersByTime(400)
    expect(spy).toHaveBeenCalledWith(16)
  })
})

describe('页数提示文案', () => {
  it('页数标签只对已知正数生效', () => {
    expect(pageCountLabel(1)).toBe('1 页')
    expect(pageCountLabel(3)).toBe('3 页')
    expect(pageCountLabel(0)).toBe('')
    expect(pageCountLabel(null)).toBe('')
    expect(pageCountLabel(undefined)).toBe('')
  })

  it('超过 2 页才提示精简，1–2 页不打扰', () => {
    expect(pageCountWarning(2)).toBe('')
    expect(pageCountWarning(1)).toBe('')
    expect(pageCountWarning(3)).toContain('超过 2 页')
  })

  it('生成完成提示按页数分档，缺失页数按 1 页兜底', () => {
    expect(generatedNotice(1)).toBe('PDF 已生成，共 1 页')
    expect(generatedNotice(null)).toBe('PDF 已生成，共 1 页')
    expect(generatedNotice(3)).toBe('PDF 已生成，共 3 页；超过 2 页，建议精简后重新生成')
  })
})

describe('页边距常量', () => {
  it('默认 16mm，落在 10–24mm 的滑块区间内', () => {
    expect(MARGIN_DEFAULT_MM).toBe(16)
    expect(MARGIN_DEFAULT_MM).toBeGreaterThanOrEqual(10)
    expect(MARGIN_DEFAULT_MM).toBeLessThanOrEqual(24)
  })
})

describe('实时预览防抖常量', () => {
  it('契约 §4.2 固定 120ms，且比 PDF 预览防抖更短', () => {
    expect(PREVIEW_HTML_DEBOUNCE_MS).toBe(120)
    expect(PREVIEW_HTML_DEBOUNCE_MS).toBeLessThan(PREVIEW_DEBOUNCE_MS)
  })
})
