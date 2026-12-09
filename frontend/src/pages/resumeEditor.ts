/**
 * 简历编辑器纯逻辑（v2：基础信息字段模块化 + 只记录已添加模块的 layout）。
 *
 * 职责：基础信息字段定义与增删/标签开关、模块顺序增删与拖拽重排、条目增删/上下移/显隐、
 * 字数统计与完成度、照片校验与 canvas 压缩、技能标签转换。
 * 边界：不请求网络、不读写 DOM；只有 compressPhoto 在浏览器调用时才触碰
 * document/Image/FileReader，因此其余函数可以直接在 Node 环境单测。
 * 被谁调用：Resumes.vue（编辑器 UI）与 resumeSave.ts（保存载荷里的 layout 条目）。
 * 契约：docs/archive/handoffs/2026-11-01-resume-workspace-v2-contract.md §1、§2、§5。
 */
import type { ResumeItem } from './resumeSave'

/** 版式允许的 6 个模块 key；顺序即默认顺序，也是服务端白名单。 */
export type SectionKey = 'summary' | 'experience' | 'projects' | 'education' | 'skills' | 'honors'

/**
 * 版式状态。
 * v2 只保留两个字段：section_order 只含「已添加的模块」，template_version_id 是创建时选的模板。
 * 小标题/标题色/分隔线已从产品里删除，这里不再读写它们（旧数据由服务端兜底默认值）。
 */
export type LayoutSettings = {
  sectionOrder: SectionKey[]
  templateVersionId: string
}

export type SectionDefinition = {
  key: SectionKey
  /** 模块标题；后端投影与模板使用自己的默认值，前端只用于编辑界面文案。 */
  title: string
  /** 一个分区可能对应多个历史 item_type（技能曾写成 skill），读取时全部合并。 */
  itemTypes: string[]
  /** 多条目分区可增删；单条目分区（简介/技能）只允许存在一条。 */
  multiple: boolean
  /** 新增条目按钮文案；空分区提示里复用。 */
  addLabel: string
  hint: string
}

export const SECTION_ORDER: readonly SectionKey[] = ['summary', 'experience', 'projects', 'education', 'skills', 'honors']

export const SECTION_DEFINITIONS: Record<SectionKey, SectionDefinition> = {
  summary: {
    key: 'summary',
    title: '个人简介',
    itemTypes: ['summary'],
    multiple: false,
    addLabel: '添加个人简介',
    hint: '用 2–3 句话说明你最擅长什么；这是整份简历里最先被读到的段落。',
  },
  experience: {
    key: 'experience',
    title: '工作经历',
    itemTypes: ['experience'],
    multiple: true,
    addLabel: '新增工作经历',
    hint: '每段写清公司、职位、时间；要点写结果，不写岗位职责复述。',
  },
  projects: {
    key: 'projects',
    title: '项目经历',
    itemTypes: ['project'],
    multiple: true,
    addLabel: '新增项目',
    hint: '写清你负责什么、用了什么技术、拿到什么结果；技术栈用顿号分隔。',
  },
  education: {
    key: 'education',
    title: '教育经历',
    itemTypes: ['education'],
    multiple: true,
    addLabel: '新增教育经历',
    hint: '学校、学历、专业、时间，按时间倒序排列。',
  },
  skills: {
    key: 'skills',
    title: '专业技能',
    itemTypes: ['skill', 'skills'],
    multiple: false,
    addLabel: '添加专业技能',
    hint: '用顿号分隔，例如 Python、FastAPI、SQL；只列你真的用过的。',
  },
  honors: {
    key: 'honors',
    title: '荣誉证书',
    itemTypes: ['honor'],
    multiple: true,
    addLabel: '新增荣誉',
    hint: '写清荣誉/证书名称与获得时间；说明可选。',
  },
}

/* ------------------------------------------------------------------ *
 * 基础信息字段模块化
 * ------------------------------------------------------------------ */

/** 契约允许的基础信息字段；都是字符串值，额外用 fields 保存展示开关。 */
export type BasicFieldKey = 'name' | 'title' | 'city' | 'email' | 'phone' | 'age' | 'years' | 'website'

/** 单个字段的展示状态：show=是否出现在简历里，label=是否输出「标签：值」前缀。 */
export type BasicFieldState = { show: boolean; label: boolean }

export type BasicsFields = Record<BasicFieldKey, BasicFieldState>

export type BasicFieldDefinition = {
  key: BasicFieldKey
  label: string
  placeholder: string
  maxlength: number
  /** email/tel 用对应输入类型，移动端能拉起正确键盘。 */
  inputType?: 'email' | 'tel'
  /** 姓名是投影锚点：不可移除，也不提供「显示标签」开关。 */
  removable: boolean
  /**
   * 是否提供「显示标签」开关。
   * 后端 contact 拼接里没有 title：求职意向走模板副标题槽，给 title 开关没有效果，
   * 所以 name/title 都不显示这个开关（见 2026-11-01 Lead 对齐说明）。
   */
  labelToggle: boolean
  /** 新简历默认是否出现在基础信息里；年龄/工作年限默认不显示，交给用户自己加。 */
  defaultShow: boolean
  /** 默认是否带「标签：值」前缀；姓名默认不带。 */
  defaultLabel: boolean
}

export const BASIC_FIELDS: readonly BasicFieldDefinition[] = [
  { key: 'name', label: '姓名', placeholder: '你的名字', maxlength: 40, removable: false, labelToggle: false, defaultShow: true, defaultLabel: false },
  { key: 'title', label: '求职意向', placeholder: '例如 后端工程师', maxlength: 60, removable: true, labelToggle: false, defaultShow: true, defaultLabel: true },
  { key: 'city', label: '所在城市', placeholder: '例如 上海', maxlength: 40, removable: true, labelToggle: true, defaultShow: false, defaultLabel: true },
  { key: 'email', label: '邮箱', placeholder: 'you@example.com', maxlength: 120, inputType: 'email', removable: true, labelToggle: true, defaultShow: true, defaultLabel: true },
  { key: 'phone', label: '电话', placeholder: '选填', maxlength: 40, inputType: 'tel', removable: true, labelToggle: true, defaultShow: true, defaultLabel: true },
  { key: 'age', label: '年龄', placeholder: '例如 28', maxlength: 10, removable: true, labelToggle: true, defaultShow: false, defaultLabel: true },
  { key: 'years', label: '工作年限', placeholder: '例如 5 年', maxlength: 20, removable: true, labelToggle: true, defaultShow: false, defaultLabel: true },
  { key: 'website', label: '主页/博客', placeholder: 'GitHub、博客或作品集链接', maxlength: 200, removable: true, labelToggle: true, defaultShow: false, defaultLabel: true },
]

const BASIC_FIELD_KEYS = BASIC_FIELDS.map((field) => field.key)

export function isBasicFieldKey(value: unknown): value is BasicFieldKey {
  return typeof value === 'string' && (BASIC_FIELD_KEYS as readonly string[]).includes(value)
}

/** 契约默认值：姓名无标签，年龄/工作年限默认不展示。 */
export function defaultBasicsFields(): BasicsFields {
  const fields = {} as BasicsFields
  for (const definition of BASIC_FIELDS) {
    fields[definition.key] = { show: definition.defaultShow, label: definition.defaultLabel }
  }
  return fields
}

/**
 * 读取 basics.data.fields 并补缺省。
 * 旧数据没有 fields：按契约默认值处理（年龄/工作年限不显示），不能因为缺字段就把整份基础信息清空。
 */
export function readBasicsFields(raw: unknown): BasicsFields {
  const fields = defaultBasicsFields()
  const record = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  for (const definition of BASIC_FIELDS) {
    const entry = record[definition.key]
    if (!entry || typeof entry !== 'object') continue
    const state = entry as Record<string, unknown>
    fields[definition.key] = {
      show: typeof state.show === 'boolean' ? state.show : definition.defaultShow,
      label: typeof state.label === 'boolean' ? state.label : definition.defaultLabel,
    }
  }
  return fields
}

/** 新 basics 条目骨架：全部字段空字符串 + 默认展示状态；不放 summary（由「个人简介」模块负责）。 */
export function createBasicsData(): Record<string, unknown> {
  const data: Record<string, unknown> = {}
  for (const definition of BASIC_FIELDS) data[definition.key] = ''
  data.fields = defaultBasicsFields()
  return data
}

/** 取 basics.data 的字段状态；缺失时回落到契约默认值。 */
export function basicsFieldsOf(data: Record<string, unknown>): BasicsFields {
  return readBasicsFields(data.fields)
}

/** 写回 fields：保持 data 其它字段不变，避免丢内容。 */
function withBasicsFields(data: Record<string, unknown>, fields: BasicsFields): Record<string, unknown> {
  return { ...data, fields }
}

/**
 * 添加字段 = 把 show 打开。
 * 值保留：移除字段只是隐藏，重新添加时之前填过的内容还在，减少重复输入。
 */
export function addBasicsField(data: Record<string, unknown>, key: BasicFieldKey): Record<string, unknown> {
  const fields = basicsFieldsOf(data)
  if (fields[key].show) return data
  return withBasicsFields(data, { ...fields, [key]: { ...fields[key], show: true } })
}

/** 移除字段 = show=false，值保留；姓名不可移除（服务端忽略 name 的 show=false，前端也不要给出假象）。 */
export function removeBasicsField(data: Record<string, unknown>, key: BasicFieldKey): Record<string, unknown> {
  const definition = BASIC_FIELDS.find((candidate) => candidate.key === key)
  if (!definition?.removable) return data
  const fields = basicsFieldsOf(data)
  if (!fields[key].show) return data
  return withBasicsFields(data, { ...fields, [key]: { ...fields[key], show: false } })
}

/** 切换「显示标签」：只影响预览里是否带「电话：」这类前缀；没有开关的字段直接忽略。 */
export function toggleBasicsFieldLabel(
  data: Record<string, unknown>,
  key: BasicFieldKey,
  label?: boolean,
): Record<string, unknown> {
  const definition = BASIC_FIELDS.find((candidate) => candidate.key === key)
  if (!definition?.labelToggle) return data
  const fields = basicsFieldsOf(data)
  const next = typeof label === 'boolean' ? label : !fields[key].label
  return withBasicsFields(data, { ...fields, [key]: { ...fields[key], label: next } })
}

/* ------------------------------------------------------------------ *
 * layout：模块顺序 + 模板
 * ------------------------------------------------------------------ */

export function isSectionKey(value: unknown): value is SectionKey {
  return typeof value === 'string' && (SECTION_ORDER as readonly string[]).includes(value)
}

/**
 * 只保留已知、去重后的 key，并保持传入顺序；不补全缺失 key。
 * v2 的 section_order 只包含「已添加的模块」，补全会让空模块重新出现。
 */
export function normalizeSectionOrder(raw: unknown): SectionKey[] {
  const order: SectionKey[] = []
  if (Array.isArray(raw)) {
    for (const value of raw) {
      if (isSectionKey(value) && !order.includes(value)) order.push(value)
    }
  }
  return order
}

export function defaultLayout(): LayoutSettings {
  return { sectionOrder: [], templateVersionId: '' }
}

/** 某个模块是否已有条目；用于判断模块卡片是否值得出现。 */
export function hasSectionItems(items: Array<Pick<ResumeItem, 'item_type'>>, section: SectionKey): boolean {
  const types = SECTION_DEFINITIONS[section].itemTypes
  return items.some((item) => types.includes(item.item_type))
}

/**
 * 读取 layout 条目。
 * 只认第一条 layout 条目（与契约一致）。
 * 没有 layout 条目时按「已有条目」推导顺序：接口直接创建的简历也能看到内容，空模块不会出现。
 * 旧版 layout 写满 6 个 key 且没有 template_version_id：同样只保留有内容的模块。
 */
export function readLayout(items: Array<Pick<ResumeItem, 'item_type' | 'data'>>): LayoutSettings {
  const item = items.find((candidate) => candidate.item_type === 'layout')
  const data = item?.data
  if (!data || typeof data !== 'object') {
    return {
      sectionOrder: SECTION_ORDER.filter((key) => hasSectionItems(items, key)),
      templateVersionId: '',
    }
  }
  const order = normalizeSectionOrder(data.section_order)
  // 旧数据没有 template_version_id 这个 key；它同时意味着 section_order 是「全量 6 个」的旧语义。
  const legacy = !('template_version_id' in data)
  return {
    sectionOrder: legacy ? order.filter((key) => hasSectionItems(items, key)) : order,
    templateVersionId: typeof data.template_version_id === 'string' ? data.template_version_id : '',
  }
}

export function orderedSectionKeys(layout: LayoutSettings): SectionKey[] {
  return normalizeSectionOrder(layout.sectionOrder)
}

/** 序列化为 layout 条目 data；只输出契约 §1.2 的两个字段，旧版式字段不再写入。 */
export function layoutItemData(layout: LayoutSettings): Record<string, unknown> {
  return {
    section_order: orderedSectionKeys(layout),
    template_version_id: layout.templateVersionId,
  }
}

/** 添加模块：只追加到 section_order 末尾，顺序即添加顺序。 */
export function addSection(layout: LayoutSettings, key: SectionKey): LayoutSettings {
  if (layout.sectionOrder.includes(key)) return layout
  return { ...layout, sectionOrder: [...orderedSectionKeys(layout), key] }
}

/** 移除模块：只改 section_order；条目由 removeSectionItems 负责，调用方一起用。 */
export function removeSection(layout: LayoutSettings, key: SectionKey): LayoutSettings {
  if (!layout.sectionOrder.includes(key)) return layout
  return { ...layout, sectionOrder: orderedSectionKeys(layout).filter((candidate) => candidate !== key) }
}

/** 上移/下移模块：键盘与移动端可达的排序方式。 */
export function moveSection(layout: LayoutSettings, key: SectionKey, direction: -1 | 1): LayoutSettings {
  const order = orderedSectionKeys(layout)
  const index = order.indexOf(key)
  const target = index + direction
  if (index < 0 || target < 0 || target >= order.length) return layout
  const next = order.slice()
  ;[next[index], next[target]] = [next[target], next[index]]
  return { ...layout, sectionOrder: next }
}

/**
 * 拖拽重排：把 from 位置的模块插到 to 位置。
 * 用下标而不是 key 做参数：拖拽事件只给「拖到了第几个卡片」，避免组件里再算一遍 key 位置。
 */
export function reorderSections(layout: LayoutSettings, from: number, to: number): LayoutSettings {
  const order = orderedSectionKeys(layout)
  if (from === to || from < 0 || to < 0 || from >= order.length || to >= order.length) return layout
  const next = order.slice()
  const [moved] = next.splice(from, 1)
  next.splice(to, 0, moved)
  return { ...layout, sectionOrder: next }
}

/** 移除模块时连带删除该模块的所有条目，并重排 position。 */
export function removeSectionItems(items: ResumeItem[], section: SectionKey): ResumeItem[] {
  const types = SECTION_DEFINITIONS[section].itemTypes
  return reindexPositions(items.filter((item) => !types.includes(item.item_type)))
}

/* ------------------------------------------------------------------ *
 * 条目读写
 * ------------------------------------------------------------------ */

/** 按 position 升序复制一份；position 相同时保持原数组顺序（Array.sort 在 ES2019+ 稳定）。 */
export function sortItemsByPosition(items: ResumeItem[]): ResumeItem[] {
  return items.slice().sort((left, right) => left.position - right.position)
}

/** 重排 position 为数组下标。移动/增删后必须整体重排，否则两条目会拿到相同 position。 */
export function reindexPositions(items: ResumeItem[]): ResumeItem[] {
  return items.map((item, index) => ({ ...item, position: index }))
}

/** 取某个分区的条目，按 position 排序；item_type 用分区定义的别名集合匹配。 */
export function sectionItems(items: ResumeItem[], section: SectionKey): ResumeItem[] {
  const types = SECTION_DEFINITIONS[section].itemTypes
  return sortItemsByPosition(items.filter((item) => types.includes(item.item_type)))
}

/**
 * 保证有且只有一条 basics 条目。
 * 基础信息表单直接绑定 basics.data，没有落点就会把所有输入丢掉；
 * 本地补的条目用临时 id，首次保存后后端整体替换会换回服务端 id。
 */
export function ensureBasicsItem(items: ResumeItem[], localId: string): ResumeItem[] {
  if (items.some((item) => item.item_type === 'basics')) return items
  const basics: ResumeItem = {
    id: localId,
    item_type: 'basics',
    data: createBasicsData(),
    position: 0,
    visible: true,
  }
  return reindexPositions([basics, ...items])
}

/** 新建条目时给各分区一份可编辑的空骨架，字段名与投影契约一致。 */
export function createItem(section: SectionKey, localId: string): ResumeItem {
  const data: Record<string, unknown> =
    section === 'experience'
      ? { title: '', organization: '', period: '', bullets: [] }
      : section === 'projects'
        ? { name: '', period: '', tech: '', bullets: [] }
        : section === 'education'
          ? { school: '', degree: '', major: '', period: '' }
          : section === 'honors'
            ? { title: '', description: '', period: '' }
            : { text: '' }
  return { id: localId, item_type: SECTION_ITEM_TYPES[section], data, position: 0, visible: true }
}

const SECTION_ITEM_TYPES: Record<SectionKey, string> = {
  summary: 'summary',
  experience: 'experience',
  projects: 'project',
  education: 'education',
  skills: 'skills',
  honors: 'honor',
}

export function addSectionItem(items: ResumeItem[], section: SectionKey, localId: string): ResumeItem[] {
  const definition = SECTION_DEFINITIONS[section]
  // 单条目分区（个人简介/技能）重复新增会让投影互相覆盖：简介取最后一条，技能会被合并成怪列表。
  if (!definition.multiple && items.some((item) => definition.itemTypes.includes(item.item_type))) return items
  return reindexPositions([...items, createItem(section, localId)])
}

export function removeItemById(items: ResumeItem[], itemId: string): ResumeItem[] {
  return reindexPositions(items.filter((item) => item.id !== itemId))
}

/**
 * 分区内上移/下移一条条目。
 * 分区之间不能互移：模块顺序由模块卡片拖拽控制，条目跨模块会让 item_type 与所在分区不一致。
 * 交换数组槽位后整体重排 position，保证服务端按 position 读取时顺序稳定。
 */
export function moveItem(items: ResumeItem[], itemId: string, direction: -1 | 1): ResumeItem[] {
  const item = items.find((candidate) => candidate.id === itemId)
  if (!item) return items
  const definition = Object.values(SECTION_DEFINITIONS).find((candidate) => candidate.itemTypes.includes(item.item_type))
  if (!definition) return items
  const siblings = sectionItems(items, definition.key)
  const index = siblings.findIndex((candidate) => candidate.id === itemId)
  const target = index + direction
  if (index < 0 || target < 0 || target >= siblings.length) return items
  const next = items.slice()
  const from = next.findIndex((candidate) => candidate.id === itemId)
  const to = next.findIndex((candidate) => candidate.id === siblings[target].id)
  ;[next[from], next[to]] = [next[to], next[from]]
  return reindexPositions(next)
}

/** 显示/隐藏条目；basics 不参与隐藏——隐藏后姓名与联系方式会在投影里变成空串。 */
export function toggleItemVisible(items: ResumeItem[], itemId: string, visible?: boolean): ResumeItem[] {
  return items.map((item) => {
    if (item.id !== itemId || item.item_type === 'basics') return item
    return { ...item, visible: typeof visible === 'boolean' ? visible : !item.visible }
  })
}

/**
 * 读取要点列表。
 * 不过滤空字符串：编辑器里“新增要点”会先插入空行，过滤掉会让新行立刻消失。
 * 契约允许 bullets 是 list 或单个字符串，这里统一成可编辑的行数组。
 */
export function bulletsOf(item: ResumeItem): string[] {
  const raw = item.data.bullets
  if (Array.isArray(raw)) return raw.map((bullet) => String(bullet))
  if (typeof raw === 'string' && raw.trim()) return [raw]
  return []
}

export function tagsToText(raw: unknown): string {
  if (Array.isArray(raw)) return raw.map((tag) => String(tag).trim()).filter(Boolean).join('、')
  return typeof raw === 'string' ? raw : ''
}

/** 技能字符串按契约接受的分隔符切成标签；空项丢弃。 */
export function textToTags(text: string): string[] {
  return text
    .split(/[、，,;；\n]/)
    .map((tag) => tag.trim())
    .filter(Boolean)
}

/** 技能条目编辑值：优先原始文本（避免每次拆分导致光标跳动），回退到历史 skills 数组。 */
export function skillTextOf(item: ResumeItem): string {
  if (typeof item.data.text === 'string') return item.data.text
  return tagsToText(item.data.skills)
}

/**
 * 统计简历正文字数。
 * 只统计可见条目：隐藏内容不进预览，也不该用字数给用户错误压力。
 * 排除 layout（版式不是事实）、照片 data URL（会把字数撑到几十万）与字段开关（布尔状态不是正文）。
 */
export function countResumeChars(items: ResumeItem[]): number {
  const SKIP_KEYS = new Set(['photo', 'photo_shape', 'fields'])

  function textLength(value: unknown): number {
    if (typeof value === 'string') return value.replace(/\s/g, '').length
    if (Array.isArray(value)) return value.reduce<number>((sum, part) => sum + textLength(part), 0)
    if (value && typeof value === 'object') {
      return Object.entries(value as Record<string, unknown>).reduce(
        (sum, [key, part]) => (SKIP_KEYS.has(key) ? sum : sum + textLength(part)),
        0,
      )
    }
    return 0
  }

  return items
    .filter((item) => item.visible && item.item_type !== 'layout')
    .reduce((sum, item) => sum + textLength(item.data), 0)
}

/** 条目里是否有用户写的正文（用于「移除模块有内容需确认」与完成度）。 */
export function itemHasContent(item: Pick<ResumeItem, 'data'>): boolean {
  const SKIP_KEYS = new Set(['photo', 'photo_shape', 'fields'])
  function hasText(value: unknown): boolean {
    if (typeof value === 'string') return value.trim().length > 0
    if (Array.isArray(value)) return value.some((part) => hasText(part))
    if (value && typeof value === 'object') {
      return Object.entries(value as Record<string, unknown>).some(([key, part]) => !SKIP_KEYS.has(key) && hasText(part))
    }
    return false
  }
  return hasText(item.data)
}

export type ResumeCompletion = { percent: number; missing: string[] }

/**
 * 完成度：给页头一个「还差什么」的提示，而不是一个装饰性百分比。
 * 权重：姓名 30、至少一项联系方式 30、已添加模块有内容 40（按模块均分）。
 * 没有任何模块时提示「至少一个模块」，避免用户以为填完姓名就算完成。
 */
export function resumeCompletion(items: ResumeItem[], layout: LayoutSettings): ResumeCompletion {
  const basics = items.find((item) => item.item_type === 'basics')
  const data = basics?.data ?? {}
  const fields = basicsFieldsOf(data)
  const text = (value: unknown) => (typeof value === 'string' ? value.trim() : '')
  const missing: string[] = []
  let percent = 0

  if (text(data.name)) percent += 30
  else missing.push('姓名')

  const contactKeys: BasicFieldKey[] = ['phone', 'email', 'city', 'title', 'years', 'age']
  if (contactKeys.some((key) => fields[key].show && text(data[key]))) percent += 30
  else missing.push('联系方式')

  const sections = orderedSectionKeys(layout)
  if (!sections.length) {
    missing.push('至少一个模块')
  } else {
    const filled = sections.filter((key) => sectionItems(items, key).some((item) => item.visible && itemHasContent(item))).length
    percent += Math.round((40 * filled) / sections.length)
    if (filled < sections.length) missing.push('模块内容')
  }

  return { percent, missing }
}

/* ------------------------------------------------------------------ *
 * 照片：固定方形，不再有形状设置
 * ------------------------------------------------------------------ */

export const MAX_PHOTO_CHARS = 800_000
const PHOTO_MAX_EDGE = 420
const PHOTO_QUALITY = 0.85
export const PHOTO_ACCEPT = 'image/jpeg,image/png,image/webp'

/** 上传前校验文件类型；返回空串表示通过，否则是给用户看的原因。 */
export function photoError(file: { type: string }): string {
  const allowed = PHOTO_ACCEPT.split(',')
  return allowed.includes(file.type) ? '' : '只支持 JPG / PNG / WebP 图片'
}

export function photoTooLarge(dataUrl: string): boolean {
  return dataUrl.length > MAX_PHOTO_CHARS
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('照片读取失败，请重试'))
    reader.readAsDataURL(file)
  })
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('照片解析失败，请换一张图片'))
    image.src = src
  })
}

/**
 * 压缩照片为 data URL：最长边 ≤ 420px、JPEG quality 0.85。
 * 为什么在浏览器压缩：照片内联进条目数据，原图 base64 会轻易超过服务端 800k 字符上限，
 * 也会拖慢每次保存与预览；压缩后仍超限则明确报错，让用户换小图而不是静默丢图。
 * 注意 PNG 透明区域转 JPEG 会变黑，先铺白底。
 */
export async function compressPhoto(file: File): Promise<string> {
  const reason = photoError(file)
  if (reason) throw new Error(reason)
  const source = await readFileAsDataUrl(file)
  const image = await loadImage(source)
  const width = image.naturalWidth || image.width
  const height = image.naturalHeight || image.height
  const scale = Math.min(1, PHOTO_MAX_EDGE / Math.max(width, height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(width * scale))
  canvas.height = Math.max(1, Math.round(height * scale))
  const context = canvas.getContext('2d')
  if (!context) throw new Error('当前浏览器不支持照片压缩，请换用 JPG 图片')
  context.fillStyle = '#ffffff'
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  const dataUrl = canvas.toDataURL('image/jpeg', PHOTO_QUALITY)
  if (photoTooLarge(dataUrl)) throw new Error('照片压缩后仍然过大，请换一张更小的图片')
  return dataUrl
}
