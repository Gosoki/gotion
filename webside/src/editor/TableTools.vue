<script setup lang="ts">
/** 简单表格的行列控制：悬停时出现行 / 列把手和右、下方的「＋」。 */
import type { Editor } from '@tiptap/core'
import { CellSelection, TableMap } from '@tiptap/pm/tables'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Database, GripHorizontal, GripVertical, Heading, Merge, Palette, Plus, Split, Trash2 } from '@lucide/vue'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { menu, openMenu, type MenuItem } from '@/store/ui'
import { can } from '@/store/workspace'
import { useCtx } from './context'
import { COLORS } from './schema'
import { colorName } from './slash'
import { toDatabase } from './toDatabase'

const p = defineProps<{ editor: Editor }>()
const root = ref<HTMLElement | null>(null)
const g = ref<{ table: { x: number; y: number; w: number; h: number }; cell: { x: number; y: number; w: number; h: number }; row: number; col: number; pos: number } | null>(null)
let cellEl: HTMLElement | null = null
function measure() {
  const tbl = cellEl?.closest('table')
  if (!cellEl?.isConnected || !tbl) { g.value = null; return }
  const host = root.value!.parentElement!.getBoundingClientRect(), c = cellEl.getBoundingClientRect(), b = tbl.getBoundingClientRect(), wrap = tbl.parentElement!.getBoundingClientRect()
  const pos = p.editor.view.posAtDOM(cellEl, 0), $p = p.editor.state.doc.resolve(pos)
  let d = $p.depth
  while (d && $p.node(d).type.name !== 'table') d--
  if (!d) return
  const map = TableMap.get($p.node(d)), start = $p.start(d), r = map.findCell($p.before(d + 2) - start)
  g.value = { table: { x: b.left - host.left, y: b.top - host.top, w: Math.min(b.width, wrap.right - b.left), h: b.height }, cell: { x: c.left - host.left, y: c.top - host.top, w: c.width, h: c.height }, row: r.top, col: r.left, pos: $p.before(d) }
}
function move(e: PointerEvent) {
  if (menu.value || e.buttons) return
  if (root.value?.contains(e.target as Node)) return
  const c = (e.target as HTMLElement).closest?.('td,th') as HTMLElement | null
  if (c && p.editor.view.dom.contains(c)) { if (c !== cellEl) { cellEl = c; measure() } } else if (g.value) {
    const h = root.value!.parentElement!.getBoundingClientRect(), x = e.clientX - h.left, y = e.clientY - h.top, b = g.value.table
    if (x < b.x - 26 || x > b.x + b.w + 30 || y < b.y - 26 || y > b.y + b.h + 30) { g.value = null; cellEl = null }
  }
}
function select(kind: 'row' | 'col') {
  const { pos, row, col } = g.value!, node = p.editor.state.doc.nodeAt(pos)!, map = TableMap.get(node), start = pos + 1
  const a = start + map.map[kind === 'row' ? row * map.width : col]!, b = start + map.map[kind === 'row' ? row * map.width + map.width - 1 : (map.height - 1) * map.width + col]!
  p.editor.view.dispatch(p.editor.state.tr.setSelection(CellSelection.create(p.editor.state.doc, a, b) as any))
}
const c = () => p.editor.chain().focus(), ctx = useCtx()
const convert = () => { const pos = g.value!.pos, node = p.editor.state.doc.nodeAt(pos); if (node) toDatabase(p.editor, ctx, { pos, node }) }
const colors = (): MenuItem[] => [null, ...COLORS].map((x) => ({ label: x ? colorName(x) : t('默认背景'), color: x ? `var(--b-${x})` : 'var(--bg)', run: () => c().setCellAttribute('bg', x).run() }))
function open(kind: 'row' | 'col', e: MouseEvent) {
  select(kind)
  const row = kind === 'row'
  openMenu(e, [
    { icon: row ? ArrowUp : ArrowLeft, label: row ? t('在上方插入行') : t('在左侧插入列'), run: () => (row ? c().addRowBefore() : c().addColumnBefore()).run() },
    { icon: row ? ArrowDown : ArrowRight, label: row ? t('在下方插入行') : t('在右侧插入列'), run: () => (row ? c().addRowAfter() : c().addColumnAfter()).run() },
    { icon: Heading, label: row ? t('标题行') : t('标题列'), run: () => (row ? c().toggleHeaderRow() : c().toggleHeaderColumn()).run() },
    { icon: Palette, label: t('背景颜色'), children: colors() },
    { icon: Merge, label: t('合并单元格'), run: () => c().mergeCells().run() }, { icon: Split, label: t('拆分单元格'), run: () => c().splitCell().run() },
    { divider: true },
    ...(can(ctx.pageId, 'edit') ? [{ icon: Database, label: t('转成数据库'), run: convert }] : []),
    { icon: Trash2, label: row ? t('删除行') : t('删除列'), danger: true, run: () => (row ? c().deleteRow() : c().deleteColumn()).run() },
    { icon: Trash2, label: t('删除表格'), danger: true, run: () => c().deleteTable().run() },
  ])
}
function add(kind: 'row' | 'col') {
  const { pos } = g.value!, node = p.editor.state.doc.nodeAt(pos)!, map = TableMap.get(node), last = pos + 1 + map.map.at(-1)! + 2
  const s = p.editor.chain().setTextSelection(last)
  ;(kind === 'row' ? s.addRowAfter() : s.addColumnAfter()).focus().run()
}
const cell = (e: MouseEvent) => { if (p.editor.state.selection instanceof CellSelection && (e.target as HTMLElement).closest?.('td,th')) openMenu(e, [{ icon: Merge, label: t('合并单元格'), run: () => c().mergeCells().run() }, { icon: Split, label: t('拆分单元格'), run: () => c().splitCell().run() }, { icon: Palette, label: t('背景颜色'), children: colors() }]) }
const up = () => requestAnimationFrame(measure)
onMounted(() => { const h = root.value!.parentElement!; h.addEventListener('pointermove', move); h.addEventListener('contextmenu', cell); p.editor.on('update', up) })
onBeforeUnmount(() => { const h = root.value?.parentElement; h?.removeEventListener('pointermove', move); h?.removeEventListener('contextmenu', cell); p.editor.off('update', up) })
watch(menu, (m) => { if (!m) up() })
</script>

<template>
  <div ref="root" class="tt no-print">
    <template v-if="g">
      <button class="h col" :style="{ left: g.cell.x + g.cell.w / 2 - 13 + 'px', top: g.table.y - 9 + 'px' }" :aria-label="t('列操作')" @click="open('col', $event)"><GripHorizontal :size="14" /></button>
      <button class="h rw" :style="{ left: g.table.x - 9 + 'px', top: g.cell.y + g.cell.h / 2 - 12 + 'px' }" :aria-label="t('行操作')" @click="open('row', $event)"><GripVertical :size="14" /></button>
      <button class="add" :style="{ left: g.table.x + g.table.w + 5 + 'px', top: g.table.y + 'px', width: '17px', height: g.table.h + 'px' }" :aria-label="t('添加列')" @click="add('col')"><Plus :size="13" /></button>
      <button class="add" :style="{ left: g.table.x + 'px', top: g.table.y + g.table.h + 5 + 'px', width: g.table.w + 'px', height: '17px' }" :aria-label="t('添加行')" @click="add('row')"><Plus :size="13" /></button>
    </template>
  </div>
</template>

<style scoped>
.tt { position: absolute; top: 0; left: 0; width: 0; height: 0; z-index: 7; }
button { position: absolute; display: grid; place-items: center; border-radius: var(--r-1); color: var(--fg-3); }
.h { background: var(--bg-raise); box-shadow: 0 0 0 1px var(--line-2), var(--shadow-1); }
.col { width: 26px; height: 17px; }
.rw { width: 17px; height: 24px; }
.h:hover { color: var(--fg); }
.add { background: var(--bg-soft); opacity: .55; }
.add:hover { opacity: 1; background: var(--bg-active); color: var(--fg); }
</style>
