import { describe, expect, it } from 'vitest'
import type { ResumeItem } from './resumeSave'
import {
  BASIC_FIELDS,
  MAX_PHOTO_CHARS,
  addBasicsField,
  addSection,
  addSectionItem,
  bulletsOf,
  countResumeChars,
  createBasicsData,
  createItem,
  defaultBasicsFields,
  defaultLayout,
  ensureBasicsItem,
  hasSectionItems,
  itemHasContent,
  layoutItemData,
  moveItem,
  moveSection,
  normalizeSectionOrder,
  photoError,
  photoTooLarge,
  readBasicsFields,
  readLayout,
  reindexPositions,
  removeBasicsField,
  removeItemById,
  removeSection,
  removeSectionItems,
  reorderSections,
  resumeCompletion,
  sectionItems,
  skillTextOf,
  sortItemsByPosition,
  tagsToText,
  toggleBasicsFieldLabel,
  toggleItemVisible,
  type LayoutSettings,
} from './resumeEditor'

function make(
  id: string,
  itemType: string,
  data: Record<string, unknown> = {},
  position = 0,
  visible = true,
): ResumeItem {
  return { id, item_type: itemType, data, position, visible }
}

describe('readLayout', () => {
  it('没有 layout 条目时按已有条目推导模块顺序，空模块不出现', () => {
    const layout = readLayout([make('b', 'basics'), make('e', 'experience', {}, 1), make('s', 'skills', {}, 2)])
    expect(layout.sectionOrder).toEqual(['experience', 'skills'])
    expect(layout.templateVersionId).toBe('')
    expect(readLayout([make('b', 'basics')]).sectionOrder).toEqual([])
  })

  it('新 layout 只保留传入顺序，不补全缺失模块', () => {
    const layout = readLayout([
      make('l', 'layout', { section_order: ['skills', 'unknown', 42, 'skills', 'education'], template_version_id: 'tpl-2' }),
    ])
    expect(layout.sectionOrder).toEqual(['skills', 'education'])
    expect(layout.templateVersionId).toBe('tpl-2')
  })

  it('旧版 layout（无 template_version_id）过滤掉没有内容的模块', () => {
    const layout = readLayout([
      make('l', 'layout', { section_order: ['summary', 'experience', 'projects', 'education', 'skills', 'honors'], title_color: '#111111' }),
      make('e', 'experience', {}, 1),
    ])
    expect(layout.sectionOrder).toEqual(['experience'])
    expect(layout.templateVersionId).toBe('')
  })

  it('新增但没有条目的模块仍保留在顺序里（用户刚点「添加模块」）', () => {
    const layout = readLayout([make('l', 'layout', { section_order: ['projects'], template_version_id: '' })])
    expect(layout.sectionOrder).toEqual(['projects'])
  })

  it('只认第一条 layout 条目', () => {
    const layout = readLayout([
      make('l1', 'layout', { section_order: ['education'], template_version_id: 'a' }),
      make('l2', 'layout', { section_order: ['skills'], template_version_id: 'b' }),
    ])
    expect(layout.sectionOrder).toEqual(['education'])
    expect(layout.templateVersionId).toBe('a')
  })
})

describe('layoutItemData', () => {
  it('只输出 section_order 与 template_version_id，可被 readLayout 无损读回', () => {
    const layout: LayoutSettings = { sectionOrder: ['education', 'summary'], templateVersionId: 'tpl-1' }
    const data = layoutItemData(layout)
    expect(Object.keys(data).sort()).toEqual(['section_order', 'template_version_id'])
    expect(data.section_order).toEqual(['education', 'summary'])
    expect(data.template_version_id).toBe('tpl-1')
    const restored = readLayout([make('l', 'layout', data)])
    expect(restored).toEqual(layout)
  })

  it('默认 layout 写出空模块顺序', () => {
    expect(layoutItemData(defaultLayout())).toEqual({ section_order: [], template_version_id: '' })
  })
})

describe('normalizeSectionOrder', () => {
  it('只保留已知 key 并去重，不补全缺失 key', () => {
    expect(normalizeSectionOrder(undefined)).toEqual([])
    expect(normalizeSectionOrder(['honors', 'honors', 'nope', 'summary'])).toEqual(['honors', 'summary'])
  })
})

describe('hasSectionItems', () => {
  it('按分区别名判断是否有条目', () => {
    const items = [make('s', 'skill', {}, 0), make('p', 'project', {}, 1)]
    expect(hasSectionItems(items, 'skills')).toBe(true)
    expect(hasSectionItems(items, 'projects')).toBe(true)
    expect(hasSectionItems(items, 'experience')).toBe(false)
  })
})

describe('模块顺序操作', () => {
  const layout: LayoutSettings = { sectionOrder: ['summary', 'experience', 'projects'], templateVersionId: 'tpl' }

  it('addSection 只追加到末尾，重复添加不改变顺序', () => {
    const added = addSection(layout, 'skills')
    expect(added.sectionOrder).toEqual(['summary', 'experience', 'projects', 'skills'])
    expect(addSection(added, 'skills')).toBe(added)
  })

  it('removeSection 只移除顺序，不碰条目', () => {
    expect(removeSection(layout, 'experience').sectionOrder).toEqual(['summary', 'projects'])
    expect(removeSection(layout, 'education')).toBe(layout)
  })

  it('moveSection 交换相邻模块，越界保持原样', () => {
    expect(moveSection(layout, 'experience', -1).sectionOrder).toEqual(['experience', 'summary', 'projects'])
    expect(moveSection(layout, 'projects', 1)).toBe(layout)
    expect(moveSection(layout, 'summary', -1)).toBe(layout)
  })

  it('reorderSections 按下标把模块插到目标位置', () => {
    expect(reorderSections(layout, 2, 0).sectionOrder).toEqual(['projects', 'summary', 'experience'])
    expect(reorderSections(layout, 0, 2).sectionOrder).toEqual(['experience', 'projects', 'summary'])
    expect(reorderSections(layout, 1, 1)).toBe(layout)
    expect(reorderSections(layout, 0, 9)).toBe(layout)
  })

  it('removeSectionItems 删除该模块全部条目并重排 position', () => {
    const items = [
      make('b', 'basics', {}, 0),
      make('e1', 'experience', {}, 1),
      make('s', 'summary', {}, 2),
      make('e2', 'experience', {}, 3),
    ]
    const result = removeSectionItems(items, 'experience')
    expect(result.map((item) => [item.id, item.position])).toEqual([
      ['b', 0],
      ['s', 1],
    ])
  })
})

describe('基础信息字段', () => {
  it('默认值：姓名不带标签，年龄/工作年限默认不显示', () => {
    const fields = defaultBasicsFields()
    expect(fields.name).toEqual({ show: true, label: false })
    expect(fields.phone).toEqual({ show: true, label: true })
    expect(fields.age.show).toBe(false)
    expect(fields.years.show).toBe(false)
  })

  it('读取 fields：缺失按默认值，非法值逐字段回落', () => {
    expect(readBasicsFields(undefined).email).toEqual({ show: true, label: true })
    const fields = readBasicsFields({ name: { show: true, label: true }, age: { show: true, label: 'yes' }, phone: 'bad' })
    // name 默认 label=false，但显式传入 true 时尊重数据；label 非布尔回落默认。
    expect(fields.name.label).toBe(true)
    expect(fields.age).toEqual({ show: true, label: true })
    expect(fields.phone).toEqual({ show: true, label: true })
  })

  it('createBasicsData 生成全部空字段与默认展示状态（新建只显示 4 个）', () => {
    const data = createBasicsData()
    expect(data.name).toBe('')
    expect(data.years).toBe('')
    expect(data.website).toBe('')
    expect(readBasicsFields(data.fields)).toEqual(defaultBasicsFields())
    const shown = BASIC_FIELDS.filter((field) => readBasicsFields(data.fields)[field.key].show).map((field) => field.key)
    expect(shown).toEqual(['name', 'title', 'email', 'phone'])
  })

  it('addBasicsField 打开 show 并保留已有值', () => {
    const data = { ...createBasicsData(), age: '28' }
    const next = addBasicsField(data, 'age')
    expect(readBasicsFields(next.fields).age.show).toBe(true)
    expect(next.age).toBe('28')
    expect(addBasicsField(next, 'age')).toBe(next)
  })

  it('removeBasicsField 只隐藏不删值，姓名不可移除', () => {
    const data = { ...createBasicsData(), phone: '13800000000' }
    const next = removeBasicsField(data, 'phone')
    expect(readBasicsFields(next.fields).phone.show).toBe(false)
    expect(next.phone).toBe('13800000000')
    expect(removeBasicsField(data, 'name')).toBe(data)
  })

  it('只有 contact 字段有标签开关：name/title 没有（title 不在 contact 拼接里）', () => {
    expect(BASIC_FIELDS.filter((field) => field.labelToggle).map((field) => field.key)).toEqual(['city', 'email', 'phone', 'age', 'years', 'website'])
  })

  it('toggleBasicsFieldLabel 切换标签开关，没有开关的字段原样返回', () => {
    const data = createBasicsData()
    expect(readBasicsFields(toggleBasicsFieldLabel(data, 'email').fields).email.label).toBe(false)
    expect(readBasicsFields(toggleBasicsFieldLabel(data, 'email', true).fields).email.label).toBe(true)
    expect(toggleBasicsFieldLabel(data, 'name')).toBe(data)
    expect(toggleBasicsFieldLabel(data, 'title')).toBe(data)
  })
})

describe('sectionItems', () => {
  it('只取本分区条目并按 position 排序，skills 与 skill 两种历史类型合并', () => {
    const items = [
      make('exp-b', 'experience', {}, 5),
      make('skill-a', 'skill', {}, 2),
      make('edu', 'education', {}, 1),
      make('exp-a', 'experience', {}, 3),
      make('skill-b', 'skills', {}, 4),
    ]
    expect(sectionItems(items, 'experience').map((item) => item.id)).toEqual(['exp-a', 'exp-b'])
    expect(sectionItems(items, 'skills').map((item) => item.id)).toEqual(['skill-a', 'skill-b'])
    expect(sectionItems(items, 'education').map((item) => item.id)).toEqual(['edu'])
  })
})

describe('ensureBasicsItem', () => {
  it('缺少 basics 时补一条 position 0 的条目并重排其余条目', () => {
    const result = ensureBasicsItem([make('exp', 'experience', {}, 3)], 'local-basics')
    expect(result[0]).toMatchObject({ id: 'local-basics', item_type: 'basics', position: 0 })
    expect(result[1]).toMatchObject({ id: 'exp', position: 1 })
    expect(readBasicsFields(result[0].data.fields)).toEqual(defaultBasicsFields())
  })

  it('已有 basics 时不重复添加', () => {
    const items = [make('basics', 'basics'), make('exp', 'experience', {}, 1)]
    expect(ensureBasicsItem(items, 'local-basics')).toBe(items)
  })
})

describe('createItem', () => {
  it('各分区新建条目字段名与投影契约一致', () => {
    expect(createItem('experience', 'x')).toMatchObject({
      item_type: 'experience',
      data: { title: '', organization: '', period: '', bullets: [] },
      visible: true,
    })
    expect(createItem('projects', 'x').data).toEqual({ name: '', period: '', tech: '', bullets: [] })
    expect(createItem('education', 'x').data).toEqual({ school: '', degree: '', major: '', period: '' })
    expect(createItem('honors', 'x').data).toEqual({ title: '', description: '', period: '' })
    expect(createItem('summary', 'x').item_type).toBe('summary')
    expect(createItem('skills', 'x').item_type).toBe('skills')
  })
})

describe('addSectionItem', () => {
  it('多条目分区追加新条目并把 position 放到末尾', () => {
    const items = [make('edu', 'education', {}, 0)]
    const result = addSectionItem(items, 'honors', 'local-honor')
    expect(result).toHaveLength(2)
    expect(result[1]).toMatchObject({ id: 'local-honor', item_type: 'honor', position: 1 })
  })

  it('单条目分区已有条目时不再新增', () => {
    const items = [make('s', 'summary', { text: '已有' }, 0)]
    expect(addSectionItem(items, 'summary', 'local-summary')).toBe(items)
    const skills = [make('sk', 'skills', { text: 'Python' }, 0)]
    expect(addSectionItem(skills, 'skills', 'local-skills')).toBe(skills)
  })
})

describe('removeItemById', () => {
  it('删除条目后重排 position', () => {
    const items = [make('a', 'education', {}, 0), make('b', 'education', {}, 1), make('c', 'education', {}, 2)]
    const result = removeItemById(items, 'b')
    expect(result.map((item) => [item.id, item.position])).toEqual([
      ['a', 0],
      ['c', 1],
    ])
  })
})

describe('moveItem', () => {
  const items = [
    make('edu', 'education', {}, 0),
    make('exp-a', 'experience', {}, 1),
    make('exp-b', 'experience', {}, 2),
    make('exp-c', 'experience', {}, 3),
  ]

  it('分区内上移互换位置并重排 position', () => {
    const result = moveItem(items, 'exp-b', -1)
    expect(sectionItems(result, 'experience').map((item) => item.id)).toEqual(['exp-b', 'exp-a', 'exp-c'])
    expect(result.map((item) => item.position)).toEqual([0, 1, 2, 3])
  })

  it('分区内下移互换位置', () => {
    const result = moveItem(items, 'exp-a', 1)
    expect(sectionItems(result, 'experience').map((item) => item.id)).toEqual(['exp-b', 'exp-a', 'exp-c'])
  })

  it('已是最上/最下时保持原样', () => {
    expect(moveItem(items, 'exp-a', -1)).toBe(items)
    expect(moveItem(items, 'exp-c', 1)).toBe(items)
  })

  it('不存在的条目或不可排序类型（basics）不移动', () => {
    expect(moveItem(items, 'missing', 1)).toBe(items)
    const withBasics = [make('basics', 'basics', {}, 0), ...items]
    expect(moveItem(withBasics, 'basics', 1)).toBe(withBasics)
  })
})

describe('toggleItemVisible', () => {
  it('翻转 visible，basics 不可隐藏', () => {
    const items = [make('basics', 'basics'), make('exp', 'experience', {}, 1)]
    expect(toggleItemVisible(items, 'exp')[1].visible).toBe(false)
    expect(toggleItemVisible(items, 'basics')[0].visible).toBe(true)
    expect(toggleItemVisible(items, 'exp', false)[1].visible).toBe(false)
  })
})

describe('bulletsOf', () => {
  it('要点支持数组、单个字符串与缺失三种历史形态', () => {
    expect(bulletsOf(make('a', 'experience', { bullets: ['一', '二'] }))).toEqual(['一', '二'])
    expect(bulletsOf(make('b', 'experience', { bullets: '只有一条' }))).toEqual(['只有一条'])
    expect(bulletsOf(make('c', 'experience', {}))).toEqual([])
  })
})

describe('技能标签', () => {
  it('tagsToText 支持历史数组与原始文本', () => {
    expect(tagsToText(['Python', 'FastAPI'])).toBe('Python、FastAPI')
    expect(tagsToText('Python、FastAPI')).toBe('Python、FastAPI')
    expect(tagsToText(undefined)).toBe('')
  })

  it('skillTextOf 优先原始文本，回退历史 skills 数组', () => {
    expect(skillTextOf(make('s', 'skills', { text: 'Python、SQL', skills: ['旧'] }))).toBe('Python、SQL')
    expect(skillTextOf(make('s', 'skills', { skills: ['Python', 'SQL'] }))).toBe('Python、SQL')
    expect(skillTextOf(make('s', 'skills', {}))).toBe('')
  })
})

describe('countResumeChars', () => {
  it('只统计可见条目的非空白字符，排除 layout、照片与字段开关', () => {
    const items = [
      make('basics', 'basics', {
        name: '张三',
        city: '上海',
        photo: 'data:image/jpeg;base64,AAAAAAAA',
        fields: { name: { show: true, label: false } },
      }),
      make('summary', 'summary', { text: ' 你好 世界 ' }),
      make('hidden', 'experience', { title: '隐藏经历' }, 2, false),
      make('layout', 'layout', { section_order: [], template_version_id: '' }, 3, true),
    ]
    expect(countResumeChars(items)).toBe(8)
  })

  it('没有内容时为 0', () => {
    expect(countResumeChars([])).toBe(0)
  })
})

describe('itemHasContent', () => {
  it('只有正文才算内容，照片与字段开关不算', () => {
    expect(itemHasContent(make('a', 'basics', { name: '张三' }))).toBe(true)
    expect(itemHasContent(make('a', 'basics', { name: '  ', photo: 'data:image/jpeg;base64,AA' }))).toBe(false)
    expect(itemHasContent(make('e', 'experience', { bullets: [''] }))).toBe(false)
    expect(itemHasContent(make('e', 'experience', { bullets: ['', '写了结果'] }))).toBe(true)
  })
})

describe('resumeCompletion', () => {
  const basics = make('b', 'basics', { name: '张三', email: 'a@example.com' })

  it('姓名 30 + 联系方式 30 + 模块内容 40', () => {
    const layout: LayoutSettings = { sectionOrder: ['summary', 'experience'], templateVersionId: 'tpl' }
    const items = [basics, make('s', 'summary', { text: '擅长后端' }, 1), make('e', 'experience', { title: '工程师' }, 2)]
    expect(resumeCompletion(items, layout)).toEqual({ percent: 100, missing: [] })
  })

  it('缺姓名、无模块时给出还差什么', () => {
    const completion = resumeCompletion([make('b', 'basics', {})], defaultLayout())
    expect(completion.percent).toBe(0)
    expect(completion.missing).toEqual(['姓名', '联系方式', '至少一个模块'])
  })

  it('模块空内容按比例扣分并提示模块内容', () => {
    const layout: LayoutSettings = { sectionOrder: ['summary', 'experience'], templateVersionId: 'tpl' }
    const completion = resumeCompletion([basics, make('s', 'summary', { text: '擅长后端' }, 1)], layout)
    expect(completion.percent).toBe(80)
    expect(completion.missing).toEqual(['模块内容'])
  })
})

describe('照片规则', () => {
  it('只接受 JPG/PNG/WebP', () => {
    expect(photoError({ type: 'image/jpeg' })).toBe('')
    expect(photoError({ type: 'image/png' })).toBe('')
    expect(photoError({ type: 'image/gif' })).not.toBe('')
  })

  it('data URL 长度超过 800k 字符视为超限', () => {
    expect(photoTooLarge('a'.repeat(MAX_PHOTO_CHARS))).toBe(false)
    expect(photoTooLarge('a'.repeat(MAX_PHOTO_CHARS + 1))).toBe(true)
  })
})

describe('排序与重排', () => {
  it('sortItemsByPosition 返回副本且不改原数组顺序', () => {
    const items = [make('b', 'education', {}, 2), make('a', 'education', {}, 1)]
    expect(sortItemsByPosition(items).map((item) => item.id)).toEqual(['a', 'b'])
    expect(items.map((item) => item.id)).toEqual(['b', 'a'])
  })

  it('reindexPositions 按数组顺序重排 position', () => {
    const result = reindexPositions([make('a', 'education', {}, 9), make('b', 'education', {}, 9)])
    expect(result.map((item) => item.position)).toEqual([0, 1])
  })
})
