<script setup lang="ts">
/** 在普通文本框里敲 [[ 或 @ 时弹出的链接菜单。焦点一直留在文本框里。 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { place } from '@/ui/floating'
import LinkList from './LinkList.vue'
import type { Draft } from './links'

const p = defineProps<{ input: HTMLTextAreaElement; draft: Draft; self?: string }>()
const q = ref<string | null>(null), box = ref<HTMLElement | null>(null), list = ref<InstanceType<typeof LinkList> | null>(null)
const soft = ref(false)  // 用 @ 打开的：没搜到时回车照常保存，不会顺手新建
let from = 0, shut = -1
function scan() {
  // 中文输入法下按方括号出来的是【【
  const at = p.input.selectionStart, s = p.input.value.slice(0, at), hard = /(?:\[\[|【【)([^[\]【】\n]{0,60})$/.exec(s)
  // @ 前面是字母数字时多半是邮箱；后面有空格就当成普通文字
  const m = hard ?? /(?<![\w.+-])[@＠]([^\s@＠[\]]{0,30})$/.exec(s)
  if (!m || document.activeElement !== p.input) { q.value = null; shut = -1; return }
  from = m.index
  soft.value = !hard
  q.value = shut === from ? null : m[1]!
}
function pick(id: string, title: string) {
  const el = p.input, end = el.selectionStart, tail = el.value.slice(end).replace(/^(\]\]|】】)/, ''), s = `[[${p.draft.label(id, title)}]]`
  el.value = el.value.slice(0, from) + s + tail
  el.setSelectionRange(from + s.length, from + s.length)
  q.value = null
  el.dispatchEvent(new Event('input', { bubbles: true }))
  el.focus({ preventScroll: true })
}
function key(e: KeyboardEvent) {
  if (q.value === null || e.isComposing) return
  if (e.key === 'Escape') { shut = from; q.value = null } else if (!list.value?.key(e.key === 'Tab' ? new KeyboardEvent('keydown', { key: 'Enter' }) : e)) return
  e.preventDefault()
  e.stopImmediatePropagation()
}
const close = () => { q.value = null }
const EV = ['input', 'click', 'keyup'] as const
onMounted(() => { EV.forEach((k) => p.input.addEventListener(k, scan)); p.input.addEventListener('keydown', key, true); p.input.addEventListener('blur', close); scan() })
onBeforeUnmount(() => { EV.forEach((k) => p.input.removeEventListener(k, scan)); p.input.removeEventListener('keydown', key, true); p.input.removeEventListener('blur', close); stop?.() })
let stop: (() => void) | undefined
watch(box, (el) => { stop?.(); stop = el ? place(p.input, el, 'bottom-start', 4) : undefined })
</script>

<template>
  <Teleport to="body"><div v-if="q !== null" ref="box" class="pop lm" data-hint @pointerdown.prevent @mousedown.prevent><LinkList ref="list" :q="q" :soft="soft" :self="self" @pick="pick" /></div></Teleport>
</template>

<style scoped>
.lm { width: 330px; padding-top: 5px; }
</style>
