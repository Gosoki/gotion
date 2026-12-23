<script setup lang="ts">
/**
 * 协作编辑器。页面正文与同步块共用：docId 是 Yjs 文档，pageId 决定权限、上传归属和子页面位置。
 * 传入 state（历史版本、公开页面）时是不联网的只读渲染。
 */
import { Extension } from '@tiptap/core'
import Collaboration, { isChangeOrigin } from '@tiptap/extension-collaboration'
import { Placeholder } from '@tiptap/extensions'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, Selection, TextSelection } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import { Editor, EditorContent } from '@tiptap/vue-3'
import { absolutePositionToRelativePosition, relativePositionToAbsolutePosition, yCursorPlugin, ySyncPluginKey, yXmlFragmentToProseMirrorRootNode } from '@tiptap/y-tiptap'
import { computed, defineAsyncComponent, inject, nextTick, onBeforeUnmount, onMounted, provide, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'
import * as Y from 'yjs'
import { shortId } from '@/lib/ids'
import { holdKeys, releaseKeys, typeInto } from '@/lib/typeahead'
import { t } from '@/lib/i18n'
import { byTitle } from '@/database/links'
import { isUrl, pageIdOf } from '@/lib/links'
import { debounce } from '@/lib/util'
import { activeThread, discussionsOf, draft, useDiscussions } from '@/store/discussions'
import { openPage, clickMode, publicView, type OpenMode } from '@/store/nav'
import { outlines, viewers, words, type Heading } from '@/store/presence'
import { rec } from '@/store/records'
import { session } from '@/store/session'
import { isMobile, openMenu, type Anchor } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import { offline } from '@/store/socket'
import { announce, openDoc, type DocHandle } from '@/store/ydocs'
import IconPicker from '@/ui/IconPicker.vue'
import { emojiContent } from '@/store/emojis'
import BlockHandle from './BlockHandle.vue'
import BubbleBar from './BubbleBar.vue'
import { blockMenu } from './blockMenu'
import { BlockSelection, currentRange, selectRange } from './blocks'
import { CTX } from './context'
import { diffDocs } from './diff'
import { Keys } from './keys'
import { SafariCaret } from './safariCaret'
import { looksMarkdown, mdToHtml, mdToPaste, toMarkdown } from './markdown'
import MobileBar from './MobileBar.vue'
import PasteMenu from './PasteMenu.vue'
import { loadGrammars, schemaExtensions } from './schema'
import { Suggest } from './suggest'
import { Suggesting } from './suggesting'
import { suggesting } from '@/store/suggesting'
import Suggestions from './Suggestions.vue'
import { UndoSteps } from './undoSteps'
import SuggestMenu from './SuggestMenu.vue'
import TableTools from './TableTools.vue'
import { isOpen, setOpen } from './toggles'
import { insertFiles } from './uploads'
import { nodeViews } from './views'
import '@/styles/editor.css'

const AiPanel = defineAsyncComponent(() => import('@/ai/AiPanel.vue'))
const p = withDefaults(defineProps<{ id: string; pageId?: string; editable?: boolean; nested?: boolean; spellcheck?: boolean; state?: Uint8Array; /** 与这个更早的状态对比，标出改动 */ base?: Uint8Array; placeholder?: string }>(), { editable: true })
const emit = defineEmits<{ empty: [v: boolean]; refs: [s: Set<string>]; thread: [id: string]; title: []; compose: []; diff: [d: { added: number; removed: number }] }>()
const pid = p.pageId ?? p.id
const openMode = inject<ComputedRef<OpenMode>>('openMode', computed(() => 'full' as const))
const scroller = inject<Ref<HTMLElement | null>>('scroller', ref(null))
const editor = shallowRef<Editor>(), bubble = ref<InstanceType<typeof BubbleBar> | null>(null), emojiAt = ref<Anchor | null>(null), pasted = ref<{ url: string; from: number; to: number } | null>(null)
const root = ref<HTMLElement | null>(null)
const live = !p.state
let handle: DocHandle | null = null
const doc = live ? (handle = openDoc(p.id, pid)).doc : new Y.Doc()
if (p.state?.length) Y.applyUpdate(doc, p.state)
const ready = live ? handle!.ready : ref(true)
const editable = computed(() => p.editable && live && handle!.access.value !== 'read' && handle!.access.value !== 'none')
const canComment = computed(() => live && !!session.user && can(pid, 'comment'))
provide(CTX, { pageId: pid, docId: p.id, nested: !!p.nested, openMode, editor: () => editor.value, publicMode: !!publicView.value })

// ── 评论锚点 ─────────────────────────────────────────────
const commentKey = new PluginKey<DecorationSet>('comments')
const threads = live && !p.nested && session.user ? useDiscussions(pid) : computed(() => discussionsOf(pid))
const binding = () => ySyncPluginKey.getState(editor.value!.state)?.binding
function absolute(a: any): number | null { const b = binding(); return b ? relativePositionToAbsolutePosition(doc, b.type, Y.createRelativePositionFromJSON(a), b.mapping) : null }
function anchored(): { id: string; from: number; to: number }[] {
  const out: { id: string; from: number; to: number }[] = []
  const add = (id: string, a: any) => { if (!a?.from || (a.doc ?? pid) !== p.id) return; const from = absolute(a.from), to = absolute(a.to); if (from !== null && to !== null && to > from) out.push({ id, from, to }) }
  for (const d of threads.value) if (!d.resolved_at) add(d.id, d.anchor)
  if (draft.value?.pageId === pid) add('draft', draft.value.anchor)
  return out
}
const refreshComments = () => { const e = editor.value; if (e && !e.isDestroyed) e.view.dispatch(e.state.tr.setMeta(commentKey, true).setMeta('addToHistory', false)) }
watch([threads, draft, activeThread], refreshComments, { flush: 'post' })
const CommentMarks = Extension.create({
  name: 'commentMarks',
  addProseMirrorPlugins: () => [new Plugin<DecorationSet>({
    key: commentKey,
    state: {
      init: () => DecorationSet.empty,
      apply: (tr, old, _o, st) => {
        if (tr.getMeta(commentKey)) return DecorationSet.create(st.doc, anchored().map((x) => Decoration.inline(x.from, x.to, { class: `cmt${x.id === activeThread.value || x.id === 'draft' ? ' on' : ''}`, 'data-thread': x.id })))
        return tr.docChanged ? old.map(tr.mapping, tr.doc) : old
      },
    },
    props: { decorations(s) { return commentKey.getState(s) }, handleClick: (_v, _pos, ev) => { const id = (ev.target as HTMLElement).closest?.('[data-thread]')?.getAttribute('data-thread'); if (id && id !== 'draft') { activeThread.value = id; emit('thread', id) } return false } },
  })],
})
// ── 与更早的版本对比 ─────────────────────────────────────
// 内容由协作插件分几步放进来，每次文档变了就重新比一次
const DiffMarks = Extension.create({
  name: 'diffMarks',
  addProseMirrorPlugins() {
    const old = new Y.Doc()
    if (p.base!.length) Y.applyUpdate(old, p.base!)
    const before = yXmlFragmentToProseMirrorRootNode(old.getXmlFragment('default'), this.editor.schema)
    const compare = (after: PMNode) => { const d = diffDocs(before, after); emit('diff', { added: d.added, removed: d.removed }); return DecorationSet.create(after, d.decorations) }
    return [new Plugin<DecorationSet>({ state: { init: (_, st) => compare(st.doc), apply: (tr, old_) => (tr.docChanged ? compare(tr.doc) : old_) }, props: { decorations(s) { return this.getState(s) } } })]
  },
})
function comment() {
  const e = editor.value!, b = binding()
  if (!b || !canComment.value) return
  let { from, to } = e.state.selection
  if (from === to || e.state.selection instanceof BlockSelection) { const r = currentRange(e.state); if (!r) return; from = r.from + 1; to = r.to - 1 }
  const rel = (n: number) => Y.relativePositionToJSON(absolutePositionToRelativePosition(n, b.type, b.mapping))
  const quote = e.state.doc.textBetween(from, to, ' ').slice(0, 300)
  // 评论框出现前就接着打的字先收起来，否则会盖掉正文里选中的文字
  if (draft.value?.quote === quote) e.commands.blur()
  else holdKeys()
  draft.value = { pageId: pid, anchor: { from: rel(from), to: rel(to), ...(p.nested ? { doc: p.id } : {}) }, quote }
  emit('compose')
}

// ── 占位提示 ─────────────────────────────────────────────
const HINT = (type: string, a: any): string => {
  if (type === 'heading') return t('标题 {n}', { n: a.level })
  if (type === 'toggleSummary') return t('折叠列表')
  return ''
}

// ── 粘贴与拖入 ───────────────────────────────────────────
function onPaste(ev: ClipboardEvent): boolean {
  const e = editor.value!, cd = ev.clipboardData
  if (!cd || !e.isEditable) return false
  const files = [...cd.files], html = cd.getData('text/html'), text = cd.getData('text/plain')
  if (files.length && (!html || !text.trim())) { ev.preventDefault(); void insertFiles(e, files, pid); return true }
  if (html.includes('data-pm-slice') || e.isActive('codeBlock')) return false
  const url = text.trim()
  if (isUrl(url) && (!html || html.length < 4000)) {
    ev.preventDefault()
    const s = e.state.selection, id = pageIdOf(url)
    if (!s.empty && s instanceof TextSelection) { e.chain().setLink({ href: url }).run(); return true }  // 选中文字时粘贴网址 = 加链接
    if (id) { e.commands.insertContent([{ type: 'mention', attrs: { kind: 'page', id } }, { type: 'text', text: ' ' }]); return true }
    const from = s.from
    e.commands.insertContent({ type: 'text', text: url, marks: [{ type: 'link', attrs: { href: url } }] })
    pasted.value = { url, from, to: from + url.length }
    return true
  }
  if (text.includes('[[') && !html) {  // 从别处粘来的 [[标题]]：对得上唯一的页面就变成链接
    const linked = text.split(/(```[\s\S]*?```|`[^`\n]*`)/).map((x, i) => (i % 2 ? x : x.replace(/(?<!!)\[\[([^[\]|\n#]+)(?:#[^[\]|\n]*)?(?:\|[^[\]\n]*)?\]\]/g, (all, s: string) => { const to = byTitle(s.trim()); return to ? `[${pageTitle(rec.get(to)).replace(/[[\]\\]/g, '\\$&')}](/p/${to})` : all }))).join('')
    if (linked !== text) { ev.preventDefault(); e.commands.insertContent(mdToPaste(linked)); return true }
  }
  if (text && (!html || /vscode|<pre|<meta charset=.utf-8.>\s*<span/.test(html.slice(0, 600))) && looksMarkdown(text)) { ev.preventDefault(); e.commands.insertContent(mdToPaste(text)); return true }
  return false
}

const cursorEl = (u: any) => {
  const s = document.createElement('span'), l = document.createElement('span')
  s.className = 'rc'
  s.style.setProperty('--u', u.color ?? '#888')
  l.textContent = u.name ?? ''
  s.append(l)
  return s
}
function create() {
  const other = (tr: any) => isChangeOrigin(tr)
  editor.value = new Editor({
    editable: editable.value,
    extensions: [
      ...schemaExtensions({ views: nodeViews, editable: live, isRemote: other }),
      Collaboration.configure({ document: doc, field: 'default', provider: { on() {}, off() {} } }),
      Placeholder.configure({
        includeChildren: true, showOnlyCurrent: false,
        placeholder: ({ node, editor: e, hasAnchor, pos }) => {
          const fixed = HINT(node.type.name, node.attrs)
          if (fixed) return fixed
          if (node.type.name !== 'paragraph' || !e.isEditable) return ''
          const first = e.state.doc.childCount === 1 && pos === 0
          return hasAnchor || first ? (p.placeholder ?? (isMobile.value ? t('写点什么…') : t('写点什么，输入 / 查看命令'))) : ''
        },
      }),
      CommentMarks,
      ...(p.base ? [DiffMarks] : []),
      ...(live ? [
        Suggest, UndoSteps, Suggesting.configure({ on: () => suggesting.has(pid) && editable.value }),
        Keys.configure({ onTitle: () => emit('title'), onLink: () => bubble.value?.openLink(), onComment: comment, onMenu: () => showBlockMenu(), onAi: openAi, lastColor: () => bubble.value?.last ?? null }),
        Extension.create({ name: 'cursors', addProseMirrorPlugins: () => [yCursorPlugin(handle!.awareness, { cursorBuilder: cursorEl, selectionBuilder: (u: any) => ({ style: `background-color:color-mix(in srgb, ${u.color} 22%, transparent)` }) })] }),
        SafariCaret,  // 要排在 cursors 后面：等别人的光标画完再摆正自己的
      ] : []),
    ],
    editorProps: {
      attributes: { class: 'doc', spellcheck: String(!!p.spellcheck), 'aria-label': t('正文') },
      handlePaste: (_v, ev) => onPaste(ev),
      transformPastedHTML: (h) => h.replace(/<img[^>]+src="(?:file:|data:|blob:)[^"]*"[^>]*>/g, ''),
      clipboardTextSerializer: (s) => {
        const c = s.content, one = c.childCount === 1 ? c.firstChild! : null
        if (one?.isText || (one?.isTextblock && s.openStart > 0)) return s.content.textBetween(0, s.content.size, '\n', (n) => (n.type.name === 'hardBreak' ? '\n' : toMarkdown({ content: [{ type: 'paragraph', content: [n.toJSON()] }] })))
        return toMarkdown({ content: (c.toJSON() ?? []) as any })
      },
      handleDOMEvents: {
        click: (_v, ev) => {
          const a = (ev.target as HTMLElement).closest?.('a[href]') as HTMLAnchorElement | null
          if (!a || !root.value?.contains(a) || a.closest('[data-own-link]')) return false
          ev.preventDefault()
          const id = pageIdOf(a.getAttribute('href')!)
          if (id) openPage(id, clickMode(ev, openMode.value), a.hash.slice(1))
          else window.open(a.href, '_blank', 'noopener')
          return true
        },
      },
    },
    onUpdate: () => { analyse(); if (pasted.value) pasted.value = null },
  })
  analyse()
  analyse.flush()
  if (threads.value.length) refreshComments()
  // 编辑区要再过一两拍才挂进页面，之前聚焦是无效的
  void (async () => { for (let i = 0; i < 5 && !editor.value?.view.dom.isConnected; i++) await nextTick(); created?.() })()
}
let created: (() => void) | null = null
const whenReady = new Promise<void>((r) => { created = r })
watch(editable, (v) => { editor.value?.setEditable(v) })
// 内容首次从服务端到达时，相对位置才解析得出来
if (handle) watch(handle.synced, (v) => { if (v) setTimeout(refreshComments, 50) })

// ── 派生信息：目录、字数、引用到的页面 ───────────────────
const analyse = debounce(() => {
  const e = editor.value
  if (!e || e.isDestroyed) return
  const refs = new Set<string>(), heads: Heading[] = []
  e.state.doc.descendants((n) => {
    const a = n.attrs
    if (n.type.name === 'pageLink' && a.pageId) refs.add(a.pageId)
    else if (n.type.name === 'database' && a.databaseId) refs.add(a.databaseId)
    else if (n.type.name === 'mention' && a.kind === 'page') refs.add(a.id)
    else if (n.type.name === 'heading' && n.textContent.trim()) heads.push({ id: a.id, level: a.level, text: n.textContent })
    else if (n.type.name === 'toggle' && a.level && n.firstChild?.textContent.trim()) heads.push({ id: a.id, level: a.level, text: n.firstChild.textContent })
    return !n.isTextblock || n.type.name === 'paragraph'
  })
  emit('refs', refs)
  const d = e.state.doc
  emit('empty', d.childCount <= 1 && d.firstChild?.type.name === 'paragraph' && !d.firstChild.content.size)
  if (p.nested) return
  const txt = d.textBetween(0, d.content.size, '\n', ' ')
  words.set(pid, (txt.match(/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/g)?.length ?? 0) + (txt.match(/[A-Za-z0-9À-ɏ'’-]+/g)?.length ?? 0))
  const old = outlines.get(pid)
  if (JSON.stringify(old) !== JSON.stringify(heads)) outlines.set(pid, heads)
}, 260)

// ── 在场成员 ─────────────────────────────────────────────
function present() {
  const seen = new Map<string, any>()
  for (const [k, s] of handle!.awareness.getStates()) if (k !== doc.clientID && s.user && s.user.id !== session.user?.id) seen.set(s.user.id, s.user)
  viewers.set(pid, [...seen.values()])
}
if (handle && session.user) {
  if (p.editable || !p.nested) announce(handle)
  if (!p.nested) handle.awareness.on('change', present)
}

// ready 可能一开始就是 true（历史版本、公开页、刚建的空白页），所以要等上面都定义好再创建
let gone = false
watch(ready, async (v) => {
  if (!v || editor.value) return
  if (doc.getXmlFragment('default').querySelector('codeBlock')) await loadGrammars()
  else setTimeout(() => void loadGrammars(), 3000)
  if (!gone && !editor.value) create()
}, { immediate: true })

// ── 对外方法 ─────────────────────────────────────────────
/** 立即聚焦。Tiptap 的 focus 命令会等一帧，标题里回车后马上打的字会落在标题里 */
function caret(where: 'start' | 'end') {
  const v = editor.value!.view, d = v.state.doc
  v.dispatch(v.state.tr.setSelection(where === 'start' ? Selection.atStart(d) : Selection.atEnd(d)).scrollIntoView())
  v.focus()
}
async function focus(where: 'start' | 'end' = 'end') { await whenReady; caret(where) }
async function focusEnd() {
  await whenReady
  const e = editor.value!, last = e.state.doc.lastChild
  if (last?.type.name !== 'paragraph' || last.content.size) e.commands.insertContentAt(e.state.doc.content.size, { type: 'paragraph', attrs: { id: shortId() } })
  caret('end')
}
async function prepend(text = '') {
  await whenReady
  const e = editor.value!, first = e.state.doc.firstChild
  if (text || first?.type.name !== 'paragraph' || first.content.size) e.chain().insertContentAt(0, { type: 'paragraph', content: text ? [{ type: 'text', text }] : [] }).run()
  const typed = releaseKeys()
  caret('start')
  typeInto(e.view, typed)
}
async function prependMarkdown(s: string) { await whenReady; editor.value!.chain().insertContentAt(0, mdToHtml(s)).run(); editor.value!.view.focus() }
function posOf(id: string): number { let at = -1; editor.value?.state.doc.descendants((n, pos) => { if (at < 0 && n.attrs.id === id && n.type.name !== 'mention') at = pos; return at < 0 }); return at }
function reveal(pos: number) { const $p = editor.value!.state.doc.resolve(pos); for (let d = $p.depth; d > 0; d--) { const n = $p.node(d); if (n.type.name === 'toggle' && !isOpen(n.attrs.id, n.attrs.open === true)) setOpen(n.attrs.id, true) } }
function flash(el: Element | null | undefined) { if (!el) return; el.scrollIntoView({ block: 'center', behavior: 'smooth' }); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1600) }
async function scrollToBlock(id: string) { await whenReady; const pos = posOf(id); if (pos < 0) return; reveal(pos); requestAnimationFrame(() => flash(editor.value!.view.nodeDOM(pos) as Element)) }
function locate(d: { id: string }) { activeThread.value = d.id; const x = anchored().find((a) => a.id === d.id); if (!x) return; reveal(x.from); requestAnimationFrame(() => flash(root.value?.querySelector(`[data-thread="${d.id}"]`))) }
const markdown = () => toMarkdown(editor.value!.getJSON() as any)
defineExpose({ focus, focusEnd, prepend, prependMarkdown, scrollToBlock, locate, markdown, editor })

function showBlockMenu(anchor?: Element) {
  const e = editor.value!, r = currentRange(e.state)
  if (!r) return
  if (!(e.state.selection instanceof BlockSelection)) e.view.dispatch(selectRange(e.state.tr, r))
  const el = anchor ?? (e.view.nodeDOM(r.from) as Element | null)
  if (el instanceof Element) openMenu(el, () => blockMenu(e, { pageId: pid, docId: p.id, nested: !!p.nested, openMode, editor: () => e, publicMode: false }, comment), { placement: anchor ? 'left-start' : 'bottom-start', search: t('搜索操作…'), width: 250, onClose: () => e.view.focus() })
}
const onEmoji = (ev: Event) => { if ((ev as CustomEvent).detail === editor.value) { const c = editor.value!.view.coordsAtPos(editor.value!.state.selection.from); emojiAt.value = { x: c.left, y: c.bottom } } }

// ── 从空白处拖出选框，选中多个块 ─────────────────────────
const lasso = ref<{ x: number; y: number; w: number; h: number } | null>(null)
function startLasso(ev: PointerEvent) {
  const e = editor.value, el = ev.target as HTMLElement
  if (!e || ev.button || ev.pointerType === 'touch' || p.nested || el.closest('.doc, button, a, input, [contenteditable=true], [contenteditable=plaintext-only], .rowprops, .cover, .no-lasso')) return
  const box = scroller.value!, y0 = ev.clientY + box.scrollTop, x0 = ev.clientX
  let on = false
  const move = (m: PointerEvent) => {
    const y1 = m.clientY + box.scrollTop
    if (!on && Math.abs(m.clientX - x0) + Math.abs(y1 - y0) < 6) return
    if (!on) { on = true; getSelection()?.removeAllRanges(); document.body.style.userSelect = 'none' }
    const top = Math.min(y0, y1) - box.scrollTop, h = Math.abs(y1 - y0), x = Math.min(x0, m.clientX), w = Math.abs(m.clientX - x0)
    lasso.value = { x, y: top, w, h }
    let from = -1, to = -1, pos = 0
    e.state.doc.forEach((n) => { const r = (e.view.nodeDOM(pos) as HTMLElement | null)?.getBoundingClientRect?.(); if (r && r.bottom > top && r.top < top + h && r.right > x && r.left < x + w) { if (from < 0) from = pos; to = pos + n.nodeSize } pos += n.nodeSize })
    if (from >= 0) e.view.dispatch(selectRange(e.state.tr, { from, to }))
    else if (e.state.selection instanceof BlockSelection) e.view.dispatch(e.state.tr.setSelection(Selection.near(e.state.selection.$from)))
    const b = box.getBoundingClientRect()
    if (m.clientY > b.bottom - 40) box.scrollTop += 12
    else if (m.clientY < b.top + 40) box.scrollTop -= 12
  }
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up)
    document.body.style.userSelect = ''
    lasso.value = null
    if (on) { addEventListener('click', (c) => c.stopPropagation(), { capture: true, once: true }); e.view.focus() }
  }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
const ai = ref(false), aiTitle = computed(() => rec.get(pid)?.title ?? '')
function openAi() { if (session.ai && editable.value) ai.value = true }
const onAi = (ev: Event) => { if ((ev as CustomEvent).detail === editor.value) openAi() }
onMounted(() => { addEventListener('gotion:emoji', onEmoji); addEventListener('gotion:ai', onAi); if (live && !p.nested) scroller.value?.addEventListener('pointerdown', startLasso) })
onBeforeUnmount(() => {
  gone = true
  removeEventListener('gotion:emoji', onEmoji)
  removeEventListener('gotion:ai', onAi)
  scroller.value?.removeEventListener('pointerdown', startLasso)
  analyse.cancel()
  if (handle) { handle.awareness.off('change', present); if (!p.nested) viewers.delete(pid) }
  editor.value?.destroy()
  handle?.release()
})
</script>

<template>
  <div ref="root" class="editor" :class="{ nested }">
    <template v-if="editor">
      <EditorContent :editor="editor" />
      <template v-if="live">
        <BlockHandle v-if="editable && !isMobile" :editor="editor" @menu="showBlockMenu" />
        <Suggestions v-if="live" :editor="editor" :page-id="pid" :root="root" :bar="!nested" />
        <BubbleBar v-if="editable || canComment" ref="bubble" :editor="editor" :can-comment="canComment" @ai="openAi" @comment="comment" @menu="showBlockMenu" />
        <template v-if="editable">
          <AiPanel v-if="ai" :editor="editor" :title="aiTitle" @close="ai = false" />
          <SuggestMenu :editor="editor" />
          <TableTools :editor="editor" />
          <PasteMenu v-if="pasted" :editor="editor" v-bind="pasted" @close="pasted = null" />
          <MobileBar v-if="isMobile" :editor="editor" @menu="showBlockMenu()" />
          <IconPicker v-if="emojiAt" :anchor="emojiAt" emoji-only @close="emojiAt = null" @pick="editor.chain().focus().insertContent(emojiContent($event ?? '')).run()" />
        </template>
      </template>
    </template>
    <p v-else-if="handle?.access.value === 'none'" class="dimmer">{{ t('没有权限查看这里的内容') }}</p>
    <p v-else-if="offline" class="dimmer">{{ t('当前离线，这一页还没有在本机打开过') }}</p>
    <div v-else class="load"><div v-for="w in [88, 95, 70]" :key="w" class="skeleton" :style="{ width: w + '%' }" /></div>
    <Teleport v-if="lasso" to="body"><div class="lasso" :style="{ left: lasso.x + 'px', top: lasso.y + 'px', width: lasso.w + 'px', height: lasso.h + 'px' }" /></Teleport>
  </div>
</template>

<style scoped>
.editor { position: relative; }
.load { display: grid; gap: 14px; padding-top: 8px; }
.load .skeleton { height: 15px; }
.lasso { position: fixed; z-index: 30; background: var(--accent-soft); border: 1px solid var(--accent); border-radius: 2px; pointer-events: none; }
</style>
