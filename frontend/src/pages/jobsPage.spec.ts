import { describe, expect, it } from 'vitest'
import {
  JD_IMAGE_INPUT_MAX_BYTES,
  PAGE_SIZE,
  clampPage,
  companyLabel,
  dataUrlBytes,
  fitWithin,
  initialJdMode,
  pageCount,
  pageOfIndex,
  pageSlice,
  requirementPlaceholder,
  validateJdImageFile,
} from './jobsPage'

describe('pageCount / clampPage', () => {
  it('空列表也占 1 页，满页不多算一页', () => {
    expect(pageCount(0)).toBe(1)
    expect(pageCount(PAGE_SIZE)).toBe(1)
    expect(pageCount(PAGE_SIZE + 1)).toBe(2)
    expect(pageCount(PAGE_SIZE * 2)).toBe(2)
    expect(pageCount(-3)).toBe(1)
  })

  it('页码收敛到 1..总页数，非法值按第 1 页', () => {
    expect(clampPage(0, 20)).toBe(1)
    expect(clampPage(-5, 20)).toBe(1)
    expect(clampPage(2, 20)).toBe(2)
    expect(clampPage(9, 20)).toBe(3)
    expect(clampPage(Number.NaN, 20)).toBe(1)
    expect(clampPage(5, 0)).toBe(1)
  })
})

describe('pageSlice', () => {
  const items = Array.from({ length: PAGE_SIZE * 2 + 3 }, (_, index) => index + 1)

  it('按页切片，末页只返回剩余条目', () => {
    expect(pageSlice(items, 1)).toHaveLength(PAGE_SIZE)
    expect(pageSlice(items, 1)[0]).toBe(1)
    expect(pageSlice(items, 3)).toEqual([17, 18, 19])
  })

  it('页码越界时返回最后一页，不返回空白页', () => {
    expect(pageSlice(items, 99)).toEqual([17, 18, 19])
    expect(pageSlice(items, 0)).toHaveLength(PAGE_SIZE)
    expect(pageSlice([], 4)).toEqual([])
  })
})

describe('pageOfIndex', () => {
  it('把条目下标换算成页码，越界下标按第 1 页', () => {
    expect(pageOfIndex(0)).toBe(1)
    expect(pageOfIndex(PAGE_SIZE - 1)).toBe(1)
    expect(pageOfIndex(PAGE_SIZE)).toBe(2)
    expect(pageOfIndex(PAGE_SIZE * 2 + 1)).toBe(3)
    expect(pageOfIndex(-1)).toBe(1)
  })
})

describe('validateJdImageFile', () => {
  it('接受 JPG / PNG / WebP', () => {
    expect(validateJdImageFile({ type: 'image/jpeg', size: 1024 })).toBe('')
    expect(validateJdImageFile({ type: 'image/png', size: 1024 })).toBe('')
    expect(validateJdImageFile({ type: 'IMAGE/WEBP', size: 1024 })).toBe('')
  })

  it('拒绝其它格式、超大文件与缺失文件', () => {
    expect(validateJdImageFile({ type: 'image/gif', size: 1024 })).toContain('JPG')
    expect(validateJdImageFile({ type: 'application/pdf', size: 1024 })).toContain('JPG')
    expect(validateJdImageFile({ type: 'image/png', size: JD_IMAGE_INPUT_MAX_BYTES + 1 })).toContain('8MB')
    expect(validateJdImageFile(null)).toContain('重新选择')
  })
})

describe('dataUrlBytes', () => {
  it('按 base64 长度估算字节数，忽略前缀与补位', () => {
    // 4 个 base64 字符 = 3 字节；末尾 == 表示补齐 2 字节。
    expect(dataUrlBytes('data:image/jpeg;base64,AAAA')).toBe(3)
    expect(dataUrlBytes('data:image/jpeg;base64,AAA=')).toBe(2)
    expect(dataUrlBytes('data:image/jpeg;base64,')).toBe(0)
  })
})

describe('fitWithin', () => {
  it('横图/竖图都按最长边等比缩放，小图不放大', () => {
    expect(fitWithin(3200, 1600, 1600)).toEqual({ width: 1600, height: 800 })
    expect(fitWithin(1600, 3200, 1600)).toEqual({ width: 800, height: 1600 })
    expect(fitWithin(800, 600, 1600)).toEqual({ width: 800, height: 600 })
    expect(fitWithin(0, 0, 1600)).toEqual({ width: 1, height: 1 })
  })
})

describe('initialJdMode', () => {
  it('只有图片无文字才进图片模式，文字优先', () => {
    expect(initialJdMode('', 'data:image/png;base64,AAAA')).toBe('image')
    expect(initialJdMode('  ', 'data:image/png;base64,AAAA')).toBe('image')
    expect(initialJdMode('岗位职责…', 'data:image/png;base64,AAAA')).toBe('text')
    expect(initialJdMode('岗位职责…', null)).toBe('text')
    expect(initialJdMode(undefined, undefined)).toBe('text')
  })
})

describe('companyLabel', () => {
  it('有公司时用「公司 · 岗位名」，空公司省略分隔符', () => {
    expect(companyLabel('示例科技', '后端工程师')).toBe('示例科技 · 后端工程师')
    expect(companyLabel('', '后端工程师')).toBe('后端工程师')
    expect(companyLabel('   ', '后端工程师')).toBe('后端工程师')
    expect(companyLabel('示例科技', '')).toBe('示例科技')
    expect(companyLabel(null, null)).toBe('未命名岗位')
  })
})

describe('requirementPlaceholder', () => {
  it('按分类给示例，未知分类用通用提示', () => {
    expect(requirementPlaceholder('skill')).toContain('Python')
    expect(requirementPlaceholder('experience')).toContain('5 年以上')
    expect(requirementPlaceholder('education')).toContain('本科')
    expect(requirementPlaceholder('certificate')).toContain('证书')
    expect(requirementPlaceholder('other')).toContain('到岗')
    expect(requirementPlaceholder('unknown')).toContain('能核对')
  })
})
