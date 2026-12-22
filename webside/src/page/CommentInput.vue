<script setup lang="ts">
/** 评论输入框：纯文本 + @成员 / @页面 + 附件。回车发送，Shift+回车换行。 */
import { ArrowUp, AtSign, Paperclip, X } from '@lucide/vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { releaseKeys } from '@/lib/typeahead'
import { fuzzy, pickFiles } from '@/lib/util'
import { uploadFile } from '@/store/files'
import { listed, rec, ws } from '@/store/records'
import { isMobile, toastError } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { CommentSeg } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'

const p = defineProps<{ pageId: string; placeholder?: string; initial?: CommentSeg[]; focus?: boolean; send: (b: CommentSeg[]) => Promise<unknown>; cancelable?: boolean }>()
const emit = defineEmits<{ cancel: [] }>()
const el = ref<HTMLElement | null>(null), files = ref<CommentSeg[]>((p.initial ?? []).filter((s) => s.t === 'file')), empty = ref(true), busy = ref(false)
const chip = (kind: 'user' | 'page', id: string, name: string) => { const s = document.createElement('span'); s.contentEditable = 'false'; s.dataset.kind = kind; s.dataset.id = id; s.className = 'chip'; s.textContent = (kind === 'user' ? '@' : '') + name; return s }
onMounted(() => {
  for (const s of p.initial ?? []) if (s.t === 'text') el.value!.append(s.v ?? ''); else if (s.t !== 'file') el.value!.append(chip(s.t, s.id!, (s.v ?? '')))
  // 按下评论快捷键到输入框出现之间敲的字，原样补进来；其中有回车就等于发送
  const [typed = '', sent] = p.focus ? releaseKeys().split('\n') : ['']
  if (typed) el.value!.append(typed)
  changed()
  if (p.focus) focus()
  if (sent !== undefined) void submit()
})
function focus() { void nextTick(() => { el.value?.focus({ preventScroll: true }); const r = document.createRange(); r.selectNodeContents(el.value!); r.collapse(false); const s = getSelection()!; s.removeAllRanges(); s.addRange(r) }) }
defineExpose({ focus })
function read(): CommentSeg[] {
  const out: CommentSeg[] = []
  const text = (v: string) => { const l = out.at(-1); if (l?.t === 'text') l.v += v; else out.push({ t: 'text', v }) }
  const walk = (n: Node) => {
    if (n.nodeType === 3) text((n.textContent ?? '').replace(/\u00a0/g, ' '))
    else if (n instanceof HTMLElement) {
      if (n.dataset.kind) out.push({ t: n.dataset.kind as 'user', id: n.dataset.id, v: n.textContent!.replace(/^@/, '') })
      else if (n.tagName === 'BR') { if (n.nextSibling) text('\n') } else { if (n.tagName === 'DIV' && out.length) text('\n'); n.childNodes.forEach(walk) }
    }
  }
  el.value!.childNodes.forEach(walk)
  const last = out.at(-1)
  if (last?.t === 'text') last.v = last.v!.replace(/\s+$/, '')
  return [...out.filter((s) => s.t !== 'text' || s.v), ...files.value]
}
async function submit() {
  const b = read()
  if (busy.value || !b.some((s) => s.t !== 'text' || s.v!.trim())) return
  busy.value = true
  const ok = await p.send(b)
  busy.value = false
  if (ok && el.value) { el.value.textContent = ''; files.value = []; changed() }
}

// ── @ 提及 ───────────────────────────────────────────────
const at = ref<{ rect: DOMRect; q: string } | null>(null), sel = ref(0)
const list = computed(() => {
  if (!at.value) return []
  const s = at.value.q
  const users = ws.members.map((m) => ({ kind: 'user' as const, id: m.id, name: m.name, user: m, s: Math.max(fuzzy(s, m.name), fuzzy(s, m.email) - 5) + 8 }))
  const pages = [...rec.values()].filter((x) => listed(x) && x.title).map((x) => ({ kind: 'page' as const, id: x.id, name: pageTitle(x), page: x, s: s ? fuzzy(s, x.title) : x.updated_at / 1e14 }))
  return [...users.filter((x) => x.s >= 8), ...pages.filter((x) => x.s >= 0)].sort((a, b) => b.s - a.s).slice(0, 8)
})
function before(): { node: Text; at: number; q: string } | null {
  const s = getSelection(), n = s?.anchorNode
  if (!s?.isCollapsed || n?.nodeType !== 3 || !el.value?.contains(n)) return null
  const m = /(?:^|\s|[\u2018-\u2026\u3000-\u9fff\uff00-\uffef])[@＠]([^\s@＠]{0,24})$/.exec(n.textContent!.slice(0, s.anchorOffset))
  return m ? { node: n as Text, at: s.anchorOffset - m[1]!.length - 1, q: m[1]! } : null
}
function changed() {
  empty.value = !el.value!.textContent?.trim() && !el.value!.querySelector('.chip')
  const b = before()
  if (b) { const r = document.createRange(); r.setStart(b.node, b.at); r.setEnd(b.node, b.at + 1); at.value = { rect: r.getBoundingClientRect(), q: b.q }; sel.value = 0 } else at.value = null
}
function pick(x: (typeof list.value)[number]) {
  const b = before()
  if (!b) return
  const r = document.createRange()
  r.setStart(b.node, b.at); r.setEnd(b.node, b.at + 1 + b.q.length); r.deleteContents()
  const c = chip(x.kind, x.id, x.name), sp = document.createTextNode('\u00a0')
  r.insertNode(sp); r.insertNode(c)
  const s = getSelection()!
  s.collapse(sp, 1)
  at.value = null
  changed()
}
function mention() { focus(); setTimeout(() => { document.execCommand('insertText', false, empty.value ? '@' : ' @'); changed() }, 20) }
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  if (at.value && list.value.length) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel.value = (sel.value + (e.key === 'ArrowDown' ? 1 : -1) + list.value.length) % list.value.length; return }
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pick(list.value[sel.value]!); return }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); at.value = null; return }
  }
  if (e.key === 'Enter' && !e.shiftKey && (!isMobile.value || e.metaKey || e.ctrlKey)) { e.preventDefault(); void submit() } else if (e.key === 'Enter') { e.preventDefault(); document.execCommand('insertLineBreak') } else if (e.key === 'Escape' && p.cancelable) { e.preventDefault(); e.stopPropagation(); emit('cancel') }
}
async function attach(l?: File[]) {
  for (const f of l ?? (await pickFiles('', true))) try { const u = await uploadFile(f, p.pageId); files.value = [...files.value, { t: 'file', url: u.url, name: u.name, mime: u.mime }] } catch (e) { toastError(e) }
}
function paste(e: ClipboardEvent) {
  e.preventDefault()
  const f = [...(e.clipboardData?.files ?? [])]
  if (f.length) { void attach(f); return }
  document.execCommand('insertText', false, e.clipboardData?.getData('text/plain') ?? '')
}
</script>

<template>
  <div class="ci" @click.self="focus">
    <div ref="el" class="tx" contenteditable="true" role="textbox" aria-multiline="true" :aria-label="placeholder ?? t('写评论')" :data-ph="empty ? (placeholder ?? t('写评论…')) : ''" @input="changed" @keyup="changed" @click="changed" @keydown="key" @paste="paste" />
    <div v-if="files.length" class="fs"><span v-for="(f, i) in files" :key="i"><img v-if="f.mime?.startsWith('image/')" :src="f.url + '?w=160'" alt=""><template v-else><Paperclip :size="12" />{{ f.name }}</template><button type="button" :aria-label="t('移除')" @click="files = files.filter((_, j) => j !== i)"><X :size="11" /></button></span></div>
    <div class="bt"><button type="button" class="icon-btn sm" :aria-label="t('提及')" @mousedown.prevent @click="mention"><AtSign :size="15" /></button><button type="button" class="icon-btn sm" :aria-label="t('添加附件')" @click="attach()"><Paperclip :size="15" /></button><span class="grow" /><button v-if="cancelable" type="button" class="btn sm ghost" @click="emit('cancel')">{{ t('取消') }}</button><button type="button" class="go" :disabled="busy || (empty && !files.length)" :aria-label="t('发送')" @click="submit"><ArrowUp :size="15" :stroke-width="2.5" /></button></div>
    <Popover v-if="at && list.length" :anchor="at.rect" :width="260" :autofocus="false" @close="at = null"><div class="al"><button v-for="(x, i) in list" :key="x.id" :class="{ on: sel === i }" @pointermove="sel = i" @mousedown.prevent="pick(x)"><Avatar v-if="x.kind === 'user'" :user="x.user" :size="20" /><PageIcon v-else :icon="x.page.icon" :kind="x.page.kind" :size="17" /><span class="ellipsis">{{ x.name }}</span></button></div></Popover>
  </div>
</template>

<style scoped>
.ci { border: 1px solid var(--line-2); border-radius: var(--r-3); background: var(--bg); padding: 8px 8px 6px 11px; cursor: text; transition: border-color .12s; }
.ci:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.tx { outline: none; min-height: 21px; max-height: 220px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
.tx[data-ph]:not([data-ph=""])::before { content: attr(data-ph); color: var(--fg-3); float: left; height: 0; pointer-events: none; }
.tx :deep(.chip) { color: var(--accent-text); background: var(--accent-soft); border-radius: 4px; padding: 0 4px; font-weight: 500; }
.bt { display: flex; align-items: center; gap: 2px; margin: 4px 0 0 -5px; }
.go { width: 24px; height: 24px; border-radius: 50%; background: var(--accent); color: var(--accent-fg); display: grid; place-items: center; margin-left: 4px; } .go:disabled { background: var(--bg-active); color: var(--fg-3); cursor: default; }
.fs { display: flex; flex-wrap: wrap; gap: 6px; padding-top: 6px; } .fs span { position: relative; display: flex; align-items: center; gap: 5px; background: var(--bg-soft); border-radius: var(--r-2); padding: 4px 8px; font-size: 12.5px; max-width: 200px; } .fs img { height: 52px; margin: -4px -8px; border-radius: var(--r-2); } .fs button { display: grid; background: var(--fg-2); color: var(--bg); border-radius: 50%; padding: 2px; position: absolute; top: -5px; right: -5px; }
.al { padding: 5px; } .al button { display: flex; align-items: center; gap: 8px; width: 100%; height: 32px; padding: 0 8px; border-radius: var(--r-2); } .al .on { background: var(--bg-hover); }
</style>
