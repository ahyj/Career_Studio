<script setup lang="ts">
import { computed, type CSSProperties } from 'vue'
import { ElButton, ElDialog, ElEmpty } from 'element-plus'
import { templateCards, type GlyphSpec, type TemplateOption } from '../pages/documentStudio'

/**
 * 模板选择对话框（契约 §4.1）。
 *
 * 只负责「选哪一套版式」：卡片顺序、缩略图骨架、选中态都来自 documentStudio 的纯函数，
 * 组件不碰模板内容；确认时只回传 version_id，由父组件决定是「新建简历」还是「切换模板」。
 * 空模板列表时显示空态而不是空对话框，避免用户点确认拿到空 id。
 *
 * props  modelValue 对话框可见；templates 接口模板列表；selected 当前选中版本；
 *       title 标题（默认「选择简历模板」）；confirmText 确认按钮文案。
 * emits  update:modelValue 开关；update:selected 选中变化；confirm(versionId) 确认选择。
 */
const props = withDefaults(
  defineProps<{
    modelValue: boolean
    templates: TemplateOption[]
    selected: string
    title?: string
    confirmText?: string
  }>(),
  { title: '选择简历模板', confirmText: '使用此模板' },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  'update:selected': [versionId: string]
  confirm: [versionId: string]
}>()

const cards = computed(() => templateCards(props.templates, props.selected))
const selectedName = computed(() => cards.value.find((card) => card.active)?.name || '')

/** 缩略图骨架用内联 grid：版式元数据在 documentStudio.ts，组件只负责画出来。 */
function glyphStyle(glyph: GlyphSpec): CSSProperties {
  return {
    gridTemplateColumns: glyph.columns,
    gridTemplateRows: glyph.rows,
    gridTemplateAreas: glyph.areas,
  }
}

function confirm() {
  if (!props.selected) return
  emit('confirm', props.selected)
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    class="template-picker"
    width="min(800px, 92vw)"
    append-to-body
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="picker-head">
        <h2>{{ title }}</h2>
        <p class="lede">多套模板共用同一份简历内容；左右滑动查看全部，换模板只改版式，不改文字与排序。</p>
      </div>
    </template>

    <el-empty
      v-if="!templates.length"
      description="还没有可用的简历模板。等后端初始化模板后再回来选。"
    />
    <div v-else class="grid" role="group" aria-label="可用模板">
      <button
        v-for="card in cards"
        :key="card.versionId"
        type="button"
        class="card"
        :class="{ active: card.active }"
        :aria-pressed="card.active"
        @click="emit('update:selected', card.versionId)"
      >
        <!-- 缩略图就是一张 A4 纸的骨架：结构差异让各套模板一眼可分，不依赖外部图片。 -->
        <span class="glyph" :style="glyphStyle(card.glyph)" aria-hidden="true">
          <i v-for="block in card.glyph.blocks" :key="block.area" :class="block.tone" :style="{ gridArea: block.area }" />
        </span>
        <span class="text">
          <strong>{{ card.name }}</strong>
          <small>{{ card.description }}</small>
        </span>
        <span v-if="card.active" class="mark" aria-hidden="true">✓</span>
      </button>
    </div>

    <template #footer>
      <div class="footer">
        <p class="chosen">当前选择：<strong>{{ selectedName || '未选择' }}</strong></p>
        <div class="footer-actions">
          <el-button @click="emit('update:modelValue', false)">取消</el-button>
          <el-button type="primary" :disabled="!selected" @click="confirm">{{ confirmText }}</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
/* 弹窗是一张打开的纸面：卡片本身就是纸样，选中态用墨色描边而不是彩色高亮。
   焦点环交给 base.css 的全局 :focus-visible（证据蓝），这里不另画一套，
   否则键盘用户会在同一页看到两种焦点样式。 */
.picker-head {
  padding-right: 28px;
}
.picker-head h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: var(--ink);
}
.lede {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.55;
}
/* 模板卡片横排：一行放不下时横向滚动（触屏/触控板可滑，Shift+滚轮也可）。
   卡片宽度固定，避免 9 套时挤成三列小卡；滚动吸附加首尾留白让滑动有落点。 */
.grid {
  display: flex;
  gap: 14px;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 4px 2px 14px;
  scroll-snap-type: x mandatory;
  overscroll-behavior-x: contain;
  scrollbar-width: thin;
}
.card {
  flex: 0 0 200px;
  scroll-snap-align: start;
  position: relative;
  display: grid;
  justify-items: center;
  gap: 12px;
  padding: 16px 12px;
  text-align: center;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}
.card:hover {
  border-color: var(--control-line);
  background: var(--ground);
}
.card.active {
  border-color: var(--ink);
  background: var(--soft);
  box-shadow: inset 0 0 0 1px var(--ink);
}
/* 缩略图是纸样：A4 竖版比例，浅色底 + 细边，靠结构差异区分各套模板。 */
.glyph {
  width: 66px;
  height: 94px;
  padding: 6px;
  display: grid;
  gap: 4px;
  border: 1px solid var(--line);
  border-radius: 2px;
  background: var(--surface);
  box-shadow: 0 1px 2px rgb(32 35 38 / 8%);
}
.glyph i {
  display: block;
  border-radius: 1px;
  background: var(--control-line);
}
.glyph i.accent {
  background: var(--ink);
}
.glyph i.rule {
  background: #b6bbc1;
}
.text {
  display: grid;
  gap: 3px;
  min-width: 0;
}
.text strong {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}
.text small {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}
.mark {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 18px;
  height: 18px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--ink);
  color: #fff;
  font-size: 11px;
}
.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.chosen {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  text-align: left;
}
.chosen strong {
  color: var(--ink);
}
.footer-actions {
  display: flex;
  gap: 8px;
}
@media (max-width: 680px) {
  .grid {
    gap: 10px;
  }
  .card {
    flex-basis: 168px;
  }
  .footer {
    flex-direction: column;
    align-items: stretch;
  }
  .footer-actions {
    justify-content: flex-end;
  }
}
</style>
