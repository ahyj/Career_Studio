<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'

/**
 * 轻量富文本编辑器（不引额外依赖）。
 *
 * 只提供简历段落真正需要的格式：加粗/斜体/下划线/无序列表/有序列表/撤销/重做。
 * 保存的是受限 HTML；服务端 `_rich_text` 会再做白名单收敛，预览/PDF 只渲染安全标签。
 * 为什么用 contenteditable 而不是引入编辑器库：项目约定不新增依赖，且这里只需要
 * 行内格式与列表；复杂富文本不属于简历场景。
 *
 * props  modelValue 受限 HTML；placeholder 占位；disabled 只读。
 * emits  update:modelValue 内容变化（input 即回传，父级自行防抖保存）。
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    disabled?: boolean
  }>(),
  { placeholder: '', disabled: false },
)

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const editor = ref<HTMLElement | null>(null)
const focused = ref(false)

const ALLOWED = /<\/?(?:b|strong|i|em|u|ul|ol|li|br|p|div)\b/i

function escapeHtml(value: string): string {
  return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')
}

/** 旧数据是纯文本：转义后把换行换成 <br>；已经是受限 HTML 的原样放回。 */
function toHtml(value: string): string {
  const text = value || ''
  if (!text) return ''
  return ALLOWED.test(text) ? text : escapeHtml(text).replace(/\n/g, '<br>')
}

function write(value: string) {
  const html = toHtml(value)
  if (editor.value && editor.value.innerHTML !== html) editor.value.innerHTML = html
}

onMounted(() => write(props.modelValue))

watch(
  () => props.modelValue,
  (value) => {
    // 用户正在输入时不覆盖 DOM，否则光标会跳到开头。
    if (!focused.value) write(value)
  },
)

function onInput() {
  emit('update:modelValue', editor.value?.innerHTML || '')
}

function run(command: string) {
  if (props.disabled || !editor.value) return
  editor.value.focus()
  document.execCommand(command, false)
  onInput()
}
</script>

<template>
  <div class="rich-editor" :class="{ disabled }">
    <div class="rich-toolbar" role="toolbar" aria-label="段落格式">
      <button type="button" class="rt-btn" title="加粗" aria-label="加粗" :disabled="disabled" @mousedown.prevent="run('bold')"><b>B</b></button>
      <button type="button" class="rt-btn" title="倾斜" aria-label="倾斜" :disabled="disabled" @mousedown.prevent="run('italic')"><i>I</i></button>
      <button type="button" class="rt-btn" title="下划线" aria-label="下划线" :disabled="disabled" @mousedown.prevent="run('underline')"><u>U</u></button>
      <span class="rt-sep" aria-hidden="true"></span>
      <button type="button" class="rt-btn" title="无序列表" aria-label="无序列表" :disabled="disabled" @mousedown.prevent="run('insertUnorderedList')">•</button>
      <button type="button" class="rt-btn" title="有序列表" aria-label="有序列表" :disabled="disabled" @mousedown.prevent="run('insertOrderedList')">1.</button>
      <span class="rt-sep" aria-hidden="true"></span>
      <button type="button" class="rt-btn" title="撤销" aria-label="撤销" :disabled="disabled" @mousedown.prevent="run('undo')">↶</button>
      <button type="button" class="rt-btn" title="重做" aria-label="重做" :disabled="disabled" @mousedown.prevent="run('redo')">↷</button>
    </div>
    <div
      ref="editor"
      class="rich-body"
      role="textbox"
      aria-multiline="true"
      :aria-label="placeholder || '段落内容'"
      :contenteditable="disabled ? 'false' : 'true'"
      tabindex="0"
      :data-placeholder="placeholder"
      @input="onInput"
      @focus="focused = true"
      @blur="focused = false"
    />
  </div>
</template>

<style scoped>
.rich-editor {
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  overflow: hidden;
}

.rich-editor:focus-within {
  border-color: var(--control-line);
}

.rich-toolbar {
  display: flex;
  align-items: center;
  gap: 1px;
  padding: 4px 6px;
  border-bottom: 1px solid var(--line);
  background: var(--soft);
  flex-wrap: wrap;
}

.rt-btn {
  display: grid;
  min-width: 26px;
  height: 24px;
  place-items: center;
  padding: 0 5px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ink);
  font-size: 12px;
  cursor: pointer;
}

.rt-btn:hover:not(:disabled) {
  background: var(--line);
}

.rt-btn:disabled {
  color: var(--muted);
  cursor: not-allowed;
}

.rt-sep {
  width: 1px;
  height: 14px;
  margin: 0 3px;
  background: var(--line);
}

.rich-body {
  min-height: 88px;
  padding: 8px 10px;
  outline: none;
  color: var(--ink);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.rich-body:empty::before {
  color: var(--muted);
  content: attr(data-placeholder);
  pointer-events: none;
}

.rich-body :deep(ul),
.rich-body :deep(ol) {
  margin: 4px 0 4px 18px;
  padding: 0;
}

.rich-editor.disabled {
  opacity: 0.75;
}
</style>
