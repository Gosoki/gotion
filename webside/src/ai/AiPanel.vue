<script setup lang="ts">
/** 编辑器里的 AI：改写选中的文字，或在光标处写新内容。结果先预览，确认后才放进正文。 */
import type { Editor } from '@tiptap/core'
import { ArrowUp, Check, CheckCheck, ChevronRight, CopyPlus, FileText, Languages, ListTodo, Maximize2, MessageCircleQuestion, Minimize2, PenLine, RotateCcw, Sparkles, SpellCheck, Square, Trash2, Wand } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ApiError } from '@/lib/api'
import { t } from '@/lib/i18n'
import { openMenu, menu, toast } from '@/store/ui'
import { currentRange, nodesIn } from '@/editor/blocks'
import { aiToHtml, mdPreview, toMarkdown } from '@/editor/markdown'
import { LANGS, stream } from './stream'

const p = defineProps<{ editor: Editor; title: string }>(), emit = defineEmits<{ close: [] }>()
const e = p.editor, s0 = e.state.selection
/** 选中的只是一段里的几个字，还是整块整块的 */
const range = { from: s0.from, to: s0.to }, picked = !s0.empty, blocks = currentRange(e.state), inline = picked && s0.$from.sameParent(s0.$to) && s0.$from.parent.isTextblock
const md = (l: any[]) => toMarkdown({ content: l })
const source = picked ? (inline ? e.state.doc.textBetween(range.from, range.to, '\n') : md(nodesIn(e.state.doc, blocks!).map((n) => n.toJSON()))) : ''
const whole = () => `# ${p.title}\n\n${md(e.getJSON().content ?? [])}`, before = () => `# ${p.title}\n\n${md(e.state.doc.cut(0, blocks ? blocks.to : range.from).toJSON().content ?? [])}`

const q = ref(''), out = ref(''), busy = ref(false), err = ref(''), at = ref(0), input = ref<HTMLTextAreaElement | null>(null), box = ref<HTMLElement | null>(null), pos = ref({ left: 0, top: 0, width: 560 })
interface Act { icon: any; label: string; task?: string; text?: () => string; more?: (ev: Event) => void }
const acts = computed<Act[]>(() => {
  const l: Act[] = picked ? [
    { icon: Wand, label: t('改进文字'), task: 'improve' }, { icon: SpellCheck, label: t('改正错字和语法'), task: 'fix' }, { icon: Minimize2, label: t('写短一点'), task: 'shorter' }, { icon: Maximize2, label: t('写长一点'), task: 'longer' },
    { icon: PenLine, label: t('改语气'), more: (ev) => openMenu(ev, [{ label: t('正式'), run: () => run('formal', source) }, { label: t('轻松'), run: () => run('casual', source) }]) },
    { icon: Languages, label: t('翻译成'), more: (ev) => openMenu(ev, LANGS().map(([v, label]) => ({ label, run: () => run('translate', source, v) }))) },
    { icon: FileText, label: t('总结'), task: 'summarize' }, { icon: MessageCircleQuestion, label: t('解释一下'), task: 'explain' }, { icon: ListTodo, label: t('列出待办'), task: 'todos' },
  ] : [
    { icon: PenLine, label: t('接着写'), task: 'continue', text: before }, { icon: FileText, label: t('总结这一页'), task: 'summarize', text: whole }, { icon: ListTodo, label: t('列出这一页的待办'), task: 'todos', text: whole },
    { icon: Languages, label: t('把这一页翻译成'), more: (ev) => openMenu(ev, LANGS().map(([v, label]) => ({ label, run: () => run('translate', whole(), v) }))) },
  ]
  const k = q.value.trim().toLowerCase()
  return k ? l.filter((x) => x.label.toLowerCase().includes(k)) : l
})
let ctl: AbortController | undefined, last: Record<string, string> | null = null
async function run(task: string, text: string, arg = '', draft = '') {
  ctl?.abort()
  const mine = (ctl = new AbortController())
  last = { task, text, arg, draft }
  q.value = err.value = out.value = ''
  busy.value = true
  void nextTick(() => input.value?.focus())
  try { out.value = await stream('/ai/write', last, (x) => { out.value = x; void nextTick(place) }, { signal: mine.signal }) } catch (x) { if ((x as Error).name !== 'AbortError') err.value = (x as ApiError).message } finally { if (ctl === mine) { busy.value = false; void nextTick(place) } }
}
function send() {
  const v = q.value.trim()
  if (busy.value) return
  if (out.value) { if (v) void run('custom', last?.text ?? source, v, out.value); else apply(picked ? 'replace' : 'below'); return }
  const a = acts.value[at.value]
  if (a && (!v || !q.value.includes('\n'))) { pick(a); return }
  if (v) void run('custom', picked ? source : '', v)
}
function pick(a: Act, ev?: Event) { if (a.more) a.more(ev ?? ({ currentTarget: box.value!.querySelectorAll('.a')[at.value] } as unknown as Event)); else void run(a.task!, a.text?.() ?? source) }
function apply(how: 'replace' | 'below') {
  const one = inline && !/\n/.test(out.value), html = one ? aiToHtml(out.value).replace(/^\s*<p>|<\/p>\s*$/g, '') : aiToHtml(out.value)
  const size = e.state.doc.content.size, clamp = (n: number) => Math.min(n, size)
  const c = e.chain().focus()
  if (how === 'replace' && one) c.insertContentAt({ from: clamp(range.from), to: clamp(range.to) }, html)
  else if (how === 'replace' && blocks) c.insertContentAt({ from: clamp(blocks.from), to: clamp(blocks.to) }, html)
  else {
    const n = blocks && !picked ? e.state.doc.nodeAt(blocks.from) : null, blank = n?.type.name === 'paragraph' && !n.content.size
    c.insertContentAt(blank ? { from: blocks!.from, to: blocks!.to } : clamp(blocks?.to ?? range.to), html)
  }
  c.run()
  emit('close')
}
async function copy() { await navigator.clipboard?.writeText(out.value); toast(t('已复制')) }
function key(ev: KeyboardEvent) {
  if (ev.isComposing) return
  if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); if (busy.value) { ctl?.abort(); busy.value = false } else { emit('close'); e.commands.focus() } } else if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); send() } else if (!out.value && (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') && acts.value.length) { ev.preventDefault(); at.value = (at.value + (ev.key === 'ArrowDown' ? 1 : -1) + acts.value.length) % acts.value.length }
}
function place() {
  const doc = e.view.dom.getBoundingClientRect(), c = e.view.coordsAtPos(Math.min(picked ? range.to : range.from, e.state.doc.content.size)), h = box.value?.offsetHeight ?? 200
  const width = Math.min(Math.max(320, Math.min(doc.width, 680)), innerWidth - 16)
  pos.value = { width, left: Math.max(8, Math.min(doc.left, innerWidth - width - 8)), top: Math.max(8, Math.min(c.bottom + 8, innerHeight - h - 12)) }
}
/** 焦点到了输入框，原来的选区就看不见了：另外画出来。面板开着时别人改了文档，范围跟着挪 */
function paint() {
  if (!picked || !('highlights' in CSS)) return
  const a = e.view.domAtPos(range.from), b = e.view.domAtPos(range.to), r = document.createRange()
  r.setStart(a.node, a.offset); r.setEnd(b.node, b.offset)
  CSS.highlights.set('gotion-ai', new Highlight(r))
}
const follow = ({ transaction: tr }: { transaction: any }) => { if (!tr.docChanged) return; for (const r of [range, blocks]) if (r) { r.from = tr.mapping.map(r.from, 1); r.to = Math.max(r.from, tr.mapping.map(r.to, -1)) } void nextTick(paint) }
const down = (ev: PointerEvent) => { if (!box.value?.contains(ev.target as Node) && !menu.value && !(ev.target as Element).closest('.menu') && !out.value && !busy.value) emit('close') }
onMounted(() => { e.on('transaction', follow); paint(); place(); void nextTick(() => { place(); input.value?.focus() }); addEventListener('pointerdown', down, true); addEventListener('scroll', place, true); addEventListener('resize', place) })
onBeforeUnmount(() => { ctl?.abort(); e.off('transaction', follow); if ('highlights' in CSS) CSS.highlights.delete('gotion-ai'); removeEventListener('pointerdown', down, true); removeEventListener('scroll', place, true); removeEventListener('resize', place) })
</script>

<template>
  <Teleport to="body">
    <div ref="box" class="ai" role="dialog" aria-label="AI" :style="{ left: pos.left + 'px', top: pos.top + 'px', width: pos.width + 'px' }" @keydown="key">
      <div v-if="out || err" class="res scroll"><div v-if="out" class="aimd" v-html="mdPreview(out)" /><p v-if="err" class="er">{{ err }}</p></div>
      <div class="in"><Sparkles :size="16" class="sp" :class="{ busy }" /><textarea ref="input" v-model="q" rows="1" :aria-label="t('告诉 AI 要做什么')" :placeholder="busy ? t('正在写…') : out ? t('哪里要改，直接说；回车采用') : picked ? t('怎么改这段文字？') : t('想写什么？')" @input="at = 0" />
        <button v-if="busy" class="icon-btn sm" :aria-label="t('停止')" @click="ctl?.abort(); busy = false"><Square :size="13" fill="currentColor" /></button><button v-else class="icon-btn sm" :aria-label="t('发送')" :disabled="!q.trim()" @click="out ? send() : run('custom', picked ? source : '', q.trim())"><ArrowUp :size="16" /></button></div>
      <div v-if="!busy && (out || err)" class="bt">
        <template v-if="out"><button v-if="picked" class="btn sm primary" @click="apply('replace')"><Check :size="14" />{{ t('替换选中内容') }}</button><button class="btn sm" :class="{ primary: !picked }" @click="apply('below')"><component :is="picked ? CopyPlus : CheckCheck" :size="14" />{{ picked ? t('插到下面') : t('采用') }}</button><button class="btn sm ghost" @click="copy">{{ t('复制') }}</button></template>
        <span class="grow" /><button class="btn sm ghost" @click="last && run(last.task!, last.text!, last.arg, last.draft)"><RotateCcw :size="13" />{{ t('重来') }}</button><button class="btn sm ghost" @click="emit('close')"><Trash2 :size="13" />{{ t('放弃') }}</button>
      </div>
      <div v-else-if="!busy && acts.length" class="ls"><button v-for="(a, i) in acts" :key="a.label" class="a" :class="{ on: at === i }" @pointermove="at = i" @click="pick(a, $event)"><component :is="a.icon" :size="15" /><span class="grow">{{ a.label }}</span><ChevronRight v-if="a.more" :size="14" /></button></div>
    </div>
  </Teleport>
</template>

<style scoped>
.ai { position: fixed; z-index: 47; background: var(--bg-raise); border-radius: var(--r-3); box-shadow: var(--shadow-3); font: 14px/1.5 var(--font); overflow: hidden; animation: pop .12s var(--ease); }
.in { display: flex; align-items: center; gap: 9px; padding: 8px 9px 8px 13px; } .sp { color: var(--accent-text); flex: none; } .busy { animation: beat 1.1s ease-in-out infinite; } @keyframes beat { 50% { opacity: .35; scale: .86; } }
textarea { flex: 1; min-width: 0; border: 0; background: none; outline: none; resize: none; font: 14.5px/1.5 var(--font); color: var(--fg); field-sizing: content; max-height: 130px; }
.res { max-height: min(340px, 44vh); padding: 13px 16px 4px; border-bottom: 1px solid var(--line); } .er { color: var(--danger); padding-bottom: 9px; }
.bt { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 0 9px 9px; }
.ls { border-top: 1px solid var(--line); padding: 5px; } .a { display: flex; align-items: center; gap: 10px; width: 100%; height: 31px; padding: 0 9px; border-radius: var(--r-2); text-align: left; } .a svg { color: var(--fg-3); } .a.on { background: var(--bg-hover); }
@media (prefers-reduced-motion: reduce) { .busy { animation: none; } }
@media (max-width: 760px) { textarea { font-size: 16px; } }
</style>
