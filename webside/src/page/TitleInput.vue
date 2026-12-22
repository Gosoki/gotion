<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { releaseKeys } from '@/lib/typeahead'

const p = defineProps<{ modelValue: string; placeholder: string; editable: boolean; autofocus?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [v: string]; enter: [rest: string, typed?: string]; down: []; pasted: [lines: string] }>()
const el = ref<HTMLElement | null>(null)
let composing = false as boolean
const read = () => (el.value?.textContent ?? '').replace(/\n/g, ' ')
// 正在输入时不回写 DOM，否则光标会跳；别人改了标题在失焦后再显示
watch(() => p.modelValue, (v) => { if (el.value && document.activeElement !== el.value && read() !== v) el.value.textContent = v })
onMounted(() => {
  el.value!.textContent = p.modelValue
  if (!p.autofocus) return
  const [first = '', ...rest] = releaseKeys().split('\n')
  if (first) { el.value!.textContent = p.modelValue + first; emit('update:modelValue', read()) }
  if (rest.length) emit('enter', '', rest.join('\n'))
  else focus(true)
})
/** 离开时不再提交（每次输入都已提交过），只等保存完再显示最终标题：别人在这期间改的名不能被旧内容顶回去 */
const settle = () => setTimeout(() => { if (el.value && document.activeElement !== el.value) el.value.textContent = p.modelValue }, 400)
const input = () => { if (!composing) { if (!read()) el.value!.textContent = ''; emit('update:modelValue', read()) } }
function offset() {
  const s = getSelection()
  if (!s?.rangeCount || !el.value) return 0
  const r = s.getRangeAt(0).cloneRange()
  r.selectNodeContents(el.value)
  r.setEnd(s.getRangeAt(0).endContainer, s.getRangeAt(0).endOffset)
  return r.toString().length
}
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  if (e.key === 'Enter') {
    e.preventDefault()
    const all = read(), i = offset(), rest = all.slice(i)
    if (rest) { el.value!.textContent = all.slice(0, i); emit('update:modelValue', all.slice(0, i)) }
    emit('enter', rest)
  } else if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) {
    // ⌘→、⇧→ 之类是移动或选择，不离开标题
  } else if (e.key === 'ArrowDown' || (e.key === 'ArrowRight' && offset() === read().length && getSelection()?.isCollapsed)) {
    // 多行标题里先在标题内移动
    const s = getSelection()!, r = s.getRangeAt(0).getBoundingClientRect(), b = el.value!.getBoundingClientRect()
    if (e.key === 'ArrowDown' && r.height && b.bottom - r.bottom > r.height * .6) return
    e.preventDefault()
    emit('down')
  }
}
function paste(e: ClipboardEvent) {
  e.preventDefault()
  const [first = '', ...rest] = (e.clipboardData?.getData('text/plain') ?? '').replace(/\r/g, '').split('\n')
  document.execCommand('insertText', false, first.replace(/^#+\s+/, ''))
  if (rest.join('').trim()) emit('pasted', rest.join('\n'))
}
function focus(end = true) {
  const e = el.value
  if (!e) return
  e.focus({ preventScroll: true })
  const r = document.createRange()
  r.selectNodeContents(e)
  r.collapse(!end)
  getSelection()?.removeAllRanges()
  getSelection()?.addRange(r)
}
defineExpose({ focus })
</script>

<template>
  <h1 ref="el" class="title" :contenteditable="editable ? 'plaintext-only' : 'false'" role="textbox" :aria-label="placeholder" :data-ph="placeholder" spellcheck="false" @input="input" @keydown="key" @paste="paste" @compositionstart="composing = true" @compositionend="composing = false; input()" @blur="settle" />
</template>

<style scoped>
.title { font-size: 40px; line-height: 1.2; font-weight: 700; letter-spacing: -.022em; outline: none; overflow-wrap: anywhere; min-height: 1.2em; }
.title:empty::before { content: attr(data-ph); color: var(--fg-4); pointer-events: none; }
@media (max-width: 760px) { .title { font-size: 30px; } }
</style>
