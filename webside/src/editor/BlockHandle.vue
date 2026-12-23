<script setup lang="ts">
/** 块左侧的「＋」与拖拽手柄，以及拖放（上下移动、右侧成栏、放进折叠列表、跨编辑器、侧边栏页面、文件）。 */
import type { Editor } from '@tiptap/core'
import { Fragment, Node as PMNode, Slice } from '@tiptap/pm/model'
import { GripVertical, Plus } from '@lucide/vue'
import { inject, onBeforeUnmount, onMounted, ref, type Ref } from 'vue'
import { t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { keyLabel } from '@/lib/util'
import { draggedPages, endDrag } from '@/layout/drag'
import { menu } from '@/store/ui'
import { blockAt, BlockSelection, dropBlocks, nodesIn, removeRange, selectRange, type BlockRef, type Drop, type Range } from './blocks'
import { useCtx } from './context'
import { dragging } from './dragstate'
import { insertFiles } from './uploads'

const p = defineProps<{ editor: Editor }>()
const emit = defineEmits<{ menu: [el: Element] }>()
const ctx = useCtx(), scroller = inject<Ref<HTMLElement | null>>('scroller', ref(null))
const at = ref<{ x: number; y: number; pos: number; tight: boolean } | null>(null), line = ref<{ x: number; y: number; w: number; h: number } | null>(null), root = ref<HTMLElement | null>(null)
let drop: Drop | null = null

const domOf = (pos: number) => { const d = p.editor.view.nodeDOM(pos); return d instanceof HTMLElement ? d : null }
/** 指针附近的块：把横坐标收进正文范围内再查询，页边空白也能命中 */
function hit(x: number, y: number): BlockRef | null {
  const v = p.editor.view, b = v.dom.getBoundingClientRect()
  if (y < b.top - 6 || y > b.bottom + 6) return null
  const r = v.posAtCoords({ left: Math.min(Math.max(x, b.left + 2), b.right - 2), top: Math.min(Math.max(y, b.top + 1), b.bottom - 1) })
  if (!r) return null
  if (r.inside >= 0) { const $i = v.state.doc.resolve(r.inside), n = $i.nodeAfter; if (n?.isAtom && !n.isInline) return { pos: r.inside, node: n, end: r.inside + n.nodeSize } }
  return blockAt(v.state.doc.resolve(r.pos))
}
let raf = 0
function onMove(e: PointerEvent) {
  if (e.pointerType === 'touch' || dragging.value || menu.value || e.buttons) return
  cancelAnimationFrame(raf)
  raf = requestAnimationFrame(() => {
    if (root.value?.contains(e.target as Node)) return
    // 指针在内嵌的编辑器（同步块）里时，由里面那个手柄负责
    const inner = (e.target as HTMLElement).closest?.('.editor.nested')
    if (inner && !ctx.nested) { at.value = null; return }
    const h = hit(e.clientX, e.clientY), el = h && domOf(h.pos)
    if (!h || !el || p.editor.isDestroyed) { at.value = null; return }
    const r = el.getBoundingClientRect(), host = root.value!.parentElement!.getBoundingClientRect()
    let y = r.top
    const text = h.node.isTextblock ? el : el.querySelector('p,h1,h2,h3,h4,summary')
    if (text) { const s = getComputedStyle(text), lh = parseFloat(s.lineHeight) || 24; y = text.getBoundingClientRect().top + parseFloat(s.paddingTop) + (lh - 26) / 2 } else y += 4
    const item = /Item$/.test(h.node.type.name)
    // 第二栏起左边只有栏间空隙：只放手柄，留出一半给调宽
    const col = el.parentElement?.closest('.column'), tight = !!col?.previousElementSibling
    at.value = { x: r.left - host.left - (item && h.node.type.name === 'listItem' ? 24 : 0) - (tight ? 24 : 50), y: y - host.top, pos: h.pos, tight }
  })
}
const leave = (e: PointerEvent) => { if (!(e.relatedTarget as HTMLElement | null)?.closest?.('.scroll-root')) at.value = null }
const onScroll = () => { at.value = null }

function pickBlock(): Range | null {
  if (!at.value) return null
  const s = p.editor.state.selection
  if (s instanceof BlockSelection && at.value.pos >= s.from && at.value.pos < s.to) return { from: s.from, to: s.to }
  const n = p.editor.state.doc.nodeAt(at.value.pos)
  return n ? { from: at.value.pos, to: at.value.pos + n.nodeSize } : null
}
function click(e: MouseEvent) {
  const r = pickBlock()
  if (!r) return
  if (e.shiftKey && p.editor.state.selection instanceof BlockSelection) { const s = BlockSelection.between(p.editor.state.doc, p.editor.state.selection.from + 1, r.from + 1); if (s) p.editor.view.dispatch(p.editor.state.tr.setSelection(s)); return }
  p.editor.view.dispatch(selectRange(p.editor.state.tr, r))
  p.editor.view.focus()
  emit('menu', e.currentTarget as Element)
}
function add(e: MouseEvent) {
  if (!at.value) return
  const ed = p.editor, n = ed.state.doc.nodeAt(at.value.pos)!, $p = ed.state.doc.resolve(at.value.pos)
  // 已是空行：直接在这一行唤起菜单
  if (n.type.name === 'paragraph' && !n.content.size) { ed.chain().setTextSelection(at.value.pos + 1).focus().insertContent('/').run(); return }
  const pos = e.altKey ? at.value.pos : at.value.pos + n.nodeSize, inList = /List$/.test($p.parent.type.name)
  const node = inList ? { type: n.type.name, content: [{ type: 'paragraph' }] } : { type: 'paragraph', attrs: { id: shortId() } }
  ed.chain().insertContentAt(pos, node).setTextSelection(pos + (inList ? 2 : 1)).focus().insertContent('/').run()
}

// ── 拖动 ─────────────────────────────────────────────────
function start(e: DragEvent) {
  const r = pickBlock()
  if (!r) { e.preventDefault(); return }
  const v = p.editor.view, nodes = nodesIn(p.editor.state.doc, r)
  v.dispatch(selectRange(p.editor.state.tr, r))
  dragging.value = { editor: p.editor, range: r, json: nodes.map((n) => n.toJSON()) }
  const s = v.serializeForClipboard(new Slice(Fragment.from(nodes), 0, 0))
  e.dataTransfer!.effectAllowed = 'copyMove'
  e.dataTransfer!.setData('text/html', s.dom.innerHTML)
  e.dataTransfer!.setData('text/plain', s.text)
  const ghost = document.createElement('div')
  ghost.className = 'doc drag-ghost'
  let pos = r.from
  for (const n of nodes.slice(0, 6)) { const d = domOf(pos); if (d) ghost.append(d.cloneNode(true)); pos += n.nodeSize }
  ghost.style.width = `${Math.min(520, v.dom.clientWidth)}px`
  document.body.append(ghost)
  e.dataTransfer!.setDragImage(ghost, 0, 0)
  setTimeout(() => ghost.remove())
  document.documentElement.classList.add('block-dragging')
}
function end() { dragging.value = null; drop = null; line.value = null; document.documentElement.classList.remove('block-dragging') }

const COL_ZONE = 44
/** 被拖的块里就包着这个编辑器（把同步块拖进它自己里面）：放下去会连同内容一起消失 */
function inSelf(d: NonNullable<typeof dragging.value>): boolean {
  if (d.editor === p.editor || d.editor.isDestroyed) return false
  let hit = false
  d.editor.state.doc.nodesBetween(d.range.from, d.range.to, (_, pos) => { if (pos >= d.range.from && d.editor.view.nodeDOM(pos)?.contains(p.editor.view.dom)) hit = true; return !hit })
  return hit
}
function over(e: DragEvent) {
  const d = dragging.value, files = !!e.dataTransfer?.types.includes('Files'), pages = draggedPages.value.length > 0
  if (!d && !files && !pages) return
  if (d && inSelf(d)) { line.value = null; drop = null; return }
  if ((e.target as HTMLElement).closest?.('.db-inline, .editor.nested') && !ctx.nested) { line.value = null; drop = null; return }
  e.preventDefault()
  e.stopPropagation()
  e.dataTransfer!.dropEffect = d ? (e.altKey ? 'copy' : 'move') : 'copy'
  const v = p.editor.view, b = v.dom.getBoundingClientRect(), host = root.value!.parentElement!.getBoundingClientRect()
  let h = hit(e.clientX, e.clientY)
  if (!h && e.clientY > b.bottom) { const last = v.state.doc.lastChild!; h = { pos: v.state.doc.content.size - last.nodeSize, node: last, end: v.state.doc.content.size } }
  const el = h && domOf(h.pos)
  if (!h || !el) { drop = null; line.value = null; return }
  const r = el.getBoundingClientRect(), $p = v.state.doc.resolve(h.pos), parent = $p.parent.type.name
  const colable = (parent === 'doc' || parent === 'column' || parent === 'toggleContent') && h.node.type.name !== 'columns' && (parent !== 'column' || ($p.node(-1)?.childCount ?? 9) < 6)
  const X = (x: number) => x - host.left, Y = (y: number) => y - host.top
  if (colable && e.clientX > r.right - COL_ZONE && b.width > 480) {
    const box = parent === 'column' ? (domOf($p.before()) ?? el).getBoundingClientRect() : r
    drop = { pos: h.pos, side: 'right' }
    line.value = { x: X(box.right) + (parent === 'column' ? 12 : 4), y: Y(box.top), w: 3, h: box.height }
  } else if (h.node.type.name === 'toggle' && e.clientY > r.top + r.height * .3 && e.clientY < r.bottom - 8 && e.clientX > r.left + 30) {
    drop = { pos: h.pos, side: 'in' }
    line.value = { x: X(r.left) + 24, y: Y(r.bottom) - 2, w: r.width - 24, h: 3 }
  } else {
    const before = e.clientY < r.top + r.height / 2
    drop = { pos: h.pos, side: before ? 'before' : 'after' }
    const nudge = h.node.type.name === 'listItem' ? 22 : 0
    line.value = { x: X(r.left) - nudge, y: Y(before ? r.top : r.bottom) - 1.5, w: r.width + nudge, h: 3 }
  }
}
function onDrop(e: DragEvent) {
  const d = dragging.value, target = drop, files = [...(e.dataTransfer?.files ?? [])], pages = [...draggedPages.value]
  if ((!d && !files.length && !pages.length) || !target) { line.value = null; return }
  if ((e.target as HTMLElement).closest?.('.db-inline, .editor.nested') && !ctx.nested) return
  e.preventDefault()
  e.stopPropagation()
  end()
  const ed = p.editor, n = ed.state.doc.nodeAt(target.pos)
  if (!n) return
  if (files.length && !d) { void insertFiles(ed, files, ctx.pageId, target.side === 'before' ? target.pos : target.pos + n.nodeSize); return }
  if (pages.length) {
    endDrag()
    const nodes = pages.map((id) => ed.schema.nodes.pageLink!.create({ pageId: id, id: shortId() })), tr = dropBlocks(ed.state, null, nodes, target)
    if (tr) ed.view.dispatch(tr)
    return
  }
  const same = d!.editor === ed, nodes = d!.json.map((j) => PMNode.fromJSON(ed.schema, j)), tr = dropBlocks(ed.state, same ? d!.range : null, nodes, target, e.altKey)
  if (!tr) return
  ed.view.dispatch(tr)
  if (!same && !e.altKey && !d!.editor.isDestroyed) { const s = d!.editor.state.tr; removeRange(s, d!.range.from, d!.range.to); d!.editor.view.dispatch(s) }
  ed.view.focus()
}
let host: HTMLElement | null = null
const clear = (e: DragEvent) => { if (!host?.contains(e.relatedTarget as Node)) { line.value = null; drop = null } }
onMounted(() => {
  host = ctx.nested ? root.value!.parentElement : (scroller.value ?? root.value!.parentElement)
  host!.addEventListener('pointermove', onMove)
  host!.addEventListener('pointerleave', leave)
  host!.addEventListener('scroll', onScroll, { passive: true })
  // 捕获阶段先处理：否则 ProseMirror 自带的 drop 会先插入一份副本
  host!.addEventListener('dragover', over, true)
  host!.addEventListener('dragleave', clear)
  host!.addEventListener('drop', onDrop, true)
  p.editor.on('update', onScroll)
})
onBeforeUnmount(() => {
  host?.removeEventListener('pointermove', onMove)
  host?.removeEventListener('pointerleave', leave)
  host?.removeEventListener('scroll', onScroll)
  host?.removeEventListener('dragover', over, true)
  host?.removeEventListener('dragleave', clear)
  host?.removeEventListener('drop', onDrop, true)
  p.editor.off('update', onScroll)
  cancelAnimationFrame(raf)
})
</script>

<template>
  <div ref="root" class="handle-root no-print" contenteditable="false">
    <div v-show="at" class="handle" :style="{ transform: `translate(${at?.x ?? 0}px,${at?.y ?? 0}px)` }">
      <button v-if="!at?.tight" v-tip="t('在下方插入') + '|' + t('按住 {k} 在上方', { k: keyLabel('alt') })" tabindex="-1" @mousedown.prevent @click="add"><Plus :size="17" /></button>
      <button v-tip="t('拖动可移动，点击打开菜单')" class="grip" tabindex="-1" draggable="true" @click="click" @dragstart="start" @dragend="end"><GripVertical :size="17" /></button>
    </div>
    <div v-if="line" class="line" :style="{ left: line.x + 'px', top: line.y + 'px', width: line.w + 'px', height: line.h + 'px' }" />
  </div>
</template>

<style scoped>
.handle-root { position: absolute; top: 0; left: 0; width: 0; height: 0; z-index: 6; }
.handle { position: absolute; display: flex; }
button { width: 22px; height: 26px; display: grid; place-items: center; border-radius: var(--r-1); color: var(--fg-3); }
button:hover { background: var(--bg-hover); color: var(--fg); }
.grip { cursor: grab; }
.line { position: absolute; border-radius: 2px; background: var(--accent); pointer-events: none; opacity: .75; }
</style>
