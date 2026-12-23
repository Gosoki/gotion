<script setup lang="ts">
/** 表格布局：虚拟滚动、冻结列、类电子表格的选区 / 复制粘贴 / 填充 / 键盘导航、分组、子项、列统计。 */
import { Check, ChevronDown, ChevronRight, EyeOff, Lock, MoreHorizontal, Plus } from '@lucide/vue'
import { computed, defineAsyncComponent, inject, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch, type Ref } from 'vue'
import { t } from '@/lib/i18n'
import { releaseKeys } from '@/lib/typeahead'
import { clamp, mod } from '@/lib/util'
import { dragPages, draggedPages, endDrag } from '@/layout/drag'
import { uploadFile } from '@/store/files'
import { isLocked, rec } from '@/store/records'
import { arrange, asRow, lacks, spots } from '@/store/sources'
import { commit, together } from '@/store/tx'
import { isMobile, openMenu, toast, toastError, type MenuItem } from '@/store/ui'
import { can } from '@/store/workspace'
import type { Op, Page, Prop, PropType } from '@/types'
import Popover from '@/ui/Popover.vue'
import BatchBar from './BatchBar.vue'
import { ADDABLE, propLabel, useDb } from './ctx'
import { calcMenu, columnMenu } from './colMenu'
import { calc, calcLabel, display, showCalc, type Group } from './engine'
import FormulaEditor from './FormulaEditor.vue'
import GroupLabel from './GroupLabel.vue'
import { PROP_ICONS } from './icons'
import LinkMenu from './LinkMenu.vue'
import { Draft } from './links'
import PropPanel from './PropPanel.vue'
import { askColumn, canShape, colOps } from './addCols'
import { rowMenu } from './rowMenu'
import TableRow, { type Col } from './TableRow.vue'
import ValueEditor from './ValueEditor.vue'
import { regroup } from './place'
import { fromClip, fromText, guess, isEditable, limitText, Pool, rawOf, series, setMany, setValue, toText, type Clip } from './values'
import { useTree } from './tree'
import { useVirtual } from './virtual'

const props = defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config
const emit = defineEmits<{ filter: [p: Prop] }>()
const outer = inject<Ref<HTMLElement | null>>('scroller', ref(null))
const root = ref<HTMLElement | null>(null), body = ref<HTMLElement | null>(null), head = ref<HTMLElement | null>(null), rowsEl = ref<HTMLElement | null>(null)
const inline = !db.full
const gutter = computed(() => (isMobile.value ? (inline ? 28 : 34) : inline ? 44 : 56))

// ── 列 ───────────────────────────────────────────────────
const DEF: Partial<Record<PropType, number>> = { title: 280, checkbox: 90, number: 130, text: 220, url: 200, unique_id: 100, multi_select: 200, relation: 200, page_ref: 200, backlinks: 200, date: 170 }
const live = ref<Record<string, number>>({})
/** 手机上标题列收窄，让后面的列露出来 */
const widthOf = (p: Prop) => live.value[p.id] ?? Math.min(c.value.widths?.[p.id] ?? DEF[p.type] ?? 160, isMobile.value && p.type === 'title' ? 190 : Infinity)
/** 最右边永远空着一列：直接往里写，就多出一列，类型按内容猜 */
const GHOST = '+', ADDW = 168
const cols = computed<Col[]>(() => {
  const n = isMobile.value ? 0 : (c.value.freeze ?? 1)
  let left = gutter.value
  const out = db.shown.value.map((p, i) => { const w = widthOf(p), x: Col = { p, w, left: i < n ? left : null, last: i === n - 1, wrap: c.value.wraps?.[p.id] ?? c.value.wrap }; left += w; return x })
  if (db.structural.value && db.writable.value) out.push({ p: { id: GHOST, database_id: db.id, name: '', type: 'text', config: {}, position: '' }, w: ADDW, left: null, last: false })
  return out
})
const real = computed(() => cols.value.filter((x) => x.p.id !== GHOST))
/** 有任何一列换行，行高就要按内容量 */
const wrapping = computed(() => real.value.some((x) => x.wrap))
const width = computed(() => gutter.value + real.value.reduce((s, x) => s + x.w, 0))
const saveWidth = (id: string, w: number) => { db.set({ widths: { ...c.value.widths, [id]: Math.round(w) } }, t('调整列宽')); const { [id]: _, ...r } = live.value; live.value = r }
function resize(e: PointerEvent, p: Prop) {
  e.preventDefault(); e.stopPropagation()
  const x0 = e.clientX, w0 = widthOf(p)
  const move = (m: PointerEvent) => { live.value = { ...live.value, [p.id]: clamp(w0 + m.clientX - x0, 50, 900) } }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); if (live.value[p.id]) saveWidth(p.id, live.value[p.id]!) }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
/** 双击分隔线：按内容自适应 */
function fit(p: Prop) {
  const g = document.createElement('canvas').getContext('2d')!
  g.font = `14px ${getComputedStyle(document.body).fontFamily}`
  const pad = ['select', 'status', 'multi_select', 'person', 'relation'].includes(p.type) ? 44 : p.type === 'title' ? 58 : 26
  saveWidth(p.id, clamp(db.rows.value.slice(0, 500).reduce((m, r) => Math.max(m, g.measureText(display(r, p)).width + pad), g.measureText(p.name).width + 52), 70, 520))
}
const colDrag = ref<{ id: string; to: number; x: number } | null>(null)
function headDown(e: PointerEvent, p: Prop, i: number) {
  if (e.button) return
  const el = e.currentTarget as HTMLElement, x0 = e.clientX
  let moved = false
  const move = (m: PointerEvent) => {
    if (!moved && Math.abs(m.clientX - x0) < 5) return
    moved = true
    const hs = [...root.value!.querySelectorAll<HTMLElement>('.th[data-h]')], at = hs.findIndex((h) => { const r = h.getBoundingClientRect(); return m.clientX < r.left + r.width / 2 })
    const to = at < 0 ? hs.length : at, ref_ = hs[Math.min(to, hs.length - 1)]!.getBoundingClientRect()
    colDrag.value = { id: p.id, to, x: (to >= hs.length ? ref_.right : ref_.left) - root.value!.getBoundingClientRect().left }
  }
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up)
    if (!moved) { colMenu(el, p, i); return }
    const d = colDrag.value
    colDrag.value = null
    if (!d) return
    const l = db.shown.value.map((x) => x.id), from = l.indexOf(p.id)
    l.splice(from, 1)
    l.splice(d.to > from ? d.to - 1 : d.to, 0, p.id)
    db.set({ order: [...l, ...db.props.value.map((x) => x.id).filter((x) => !l.includes(x))] }, t('调整列顺序'))
  }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
const AiFill = defineAsyncComponent(() => import('@/ai/AiFill.vue')), filling = ref<Prop | null>(null)
const editProp = ref<{ p: Prop; el: Element; fresh?: boolean } | null>(null)
const colMenu = (el: Element, p: Prop, i: number) => openMenu(el, () => columnMenu(db, db.d.props.get(p.id) ?? p, i, { edit: () => { editProp.value = { p, el } }, filter: () => emit('filter', p), fill: () => { filling.value = p } }), { width: 220 })
const addCol = (e: MouseEvent) => openMenu(e, ADDABLE.map((x): MenuItem => ({ icon: PROP_ICONS[x], label: propLabel(x), run: () => { const id = db.addProp(x); void nextTick(() => { if (body.value && inline) body.value.scrollLeft = 1e6; else if (outer.value) outer.value.scrollLeft = 1e6; void nextTick(() => { const el = root.value?.querySelector(`[data-h="${id}"]`); if (el) editProp.value = { p: db.d.props.get(id)!, el, fresh: true } }) }) } })), { search: t('选择属性类型'), width: 230 })

// ── 行：分组与子项拍平成一维 ─────────────────────────────
interface Item { k: 'group' | 'row' | 'new' | 'calc'; key: string; g?: Group; row?: Page; n: number; depth: number; kids: number; open: boolean; parent?: string }
const { sub, expand, reveal, walk } = useTree(db)
const collapsed = computed(() => new Set(c.value.collapsed as string[] | undefined))
const hasCalc = computed(() => Object.keys(c.value.calc ?? {}).some((k) => db.isShown(k)))
const items = computed<Item[]>(() => {
  const out: Item[] = []
  let n = 0
  const push = (rows: Page[], g?: Group) => {
    const pre = g ? g.key + ':' : ''
    walk(rows, (x) => out.push({ k: 'row', key: pre + x.row.id, g, n: n++, ...x }), (up, depth) => { if (db.writable.value) out.push({ k: 'new', key: `${pre}${up.id}:new`, g, n: -1, depth, kids: 0, open: false, parent: up.id }) })
  }
  const base = { n: -1, depth: 0, kids: 0, open: false }
  if (db.groups.value) for (const g of db.groups.value) {
    const shut = collapsed.value.has(g.key)
    out.push({ k: 'group', key: 'g:' + g.key, g, ...base, open: !shut })
    if (shut) continue
    push(g.rows, g)
    if (db.writable.value) out.push({ k: 'new', key: 'n:' + g.key, g, ...base })
    if (hasCalc.value) out.push({ k: 'calc', key: 'c:' + g.key, g, ...base })
  } else {
    push(db.rows.value)
    if (db.writable.value) out.push({ k: 'new', key: 'new', ...base })
    out.push({ k: 'calc', key: 'calc', ...base })
  }
  return out
})
const nav = computed(() => items.value.filter((x) => x.k === 'row')), index = computed(() => new Map(nav.value.map((x, i) => [x.key, i])))
const rowH = computed(() => ({ short: isMobile.value ? 40 : 34, medium: 56, tall: 88 })[c.value.row_height ?? 'short'])
const v = useVirtual({ count: () => items.value.length, key: (i) => items.value[i]!.key, size: (i) => { const x = items.value[i]!; return x.k === 'row' ? rowH.value : x.k === 'group' ? 46 : 34 }, el: rowsEl, scroller: () => outer.value ?? document.scrollingElement as HTMLElement })
watch(() => [c.value.wrap, c.value.wraps, rowH.value], v.forget)
const calcs = computed(() => { const m = new Map<string, string>(); for (const x of items.value) if (x.k === 'calc') for (const [id, fn] of Object.entries(c.value.calc ?? {})) { const p = db.d.props.get(id); if (p) m.set(x.key + id, showCalc(fn, calc(fn, x.g?.rows ?? db.rows.value, p), p)) } return m })
const toggleGroup = (g: Group) => db.set({ collapsed: collapsed.value.has(g.key) ? c.value.collapsed!.filter((x: string) => x !== g.key) : [...(c.value.collapsed ?? []), g.key] }, t('折叠分组'))
const groupMenu = (e: MouseEvent, g: Group) => openMenu(e, [{ icon: EyeOff, label: t('隐藏此组'), run: () => db.set({ group: { ...c.value.group!, hidden: [...(c.value.group!.hidden ?? []), g.key] } }) }, { label: t('全部折叠'), run: () => db.set({ collapsed: db.groups.value!.map((x) => x.key) }) }, { label: t('全部展开'), run: () => db.set({ collapsed: undefined }) }])

// ── 选区 ─────────────────────────────────────────────────
interface Pt { key: string; col: string }
const cur = shallowRef<Pt | null>(null), anc = shallowRef<Pt | null>(null), editing = ref(false), pop = ref<{ el: Element; item: Item; p: Prop; initial?: string } | null>(null), fillTo = ref<number | null>(null), catcher = ref<HTMLTextAreaElement | null>(null)
const colIx = (id: string) => cols.value.findIndex((x) => x.p.id === id)
const range = computed(() => {
  if (!cur.value || !anc.value) return null
  const r = [index.value.get(cur.value.key), index.value.get(anc.value.key)], k = [colIx(cur.value.col), colIx(anc.value.col)]
  if (r[0] === undefined || r[1] === undefined || k[0]! < 0 || k[1]! < 0) return null
  return { r0: Math.min(r[0], r[1]), r1: Math.max(r[0], r[1]), c0: Math.min(k[0]!, k[1]!), c1: Math.max(k[0]!, k[1]!), r: r[0], c: k[0]! }
})
const many = computed(() => !!range.value && (range.value.r0 !== range.value.r1 || range.value.c0 !== range.value.c1))
const selOf = (n: number): [number, number] | null => { const r = range.value; if (!r) return null; const end = fillTo.value === null ? r.r1 : Math.max(r.r1, fillTo.value), start = fillTo.value === null ? r.r0 : Math.min(r.r0, fillTo.value); return n >= start && n <= end && (many.value || fillTo.value !== null) ? [r.c0, r.c1] : null }
const actOf = (n: number) => (range.value?.r === n ? range.value.c : -1)
const cellEl = (n: number, i: number) => { const x = nav.value[n]; return x ? (rowsEl.value?.querySelector(`[data-k="${CSS.escape(x.key)}"] [data-i="${i}"]`) ?? null) : null }
const active = computed(() => { const r = range.value; return r ? { item: nav.value[r.r]!, col: cols.value[r.c]! } : null })
const box = ref({ x: 0, y: 0, w: 0, h: 0 })
function locate() {
  const r = range.value, el = r && cellEl(r.r, r.c)
  if (!el || !root.value) return
  const a = el.getBoundingClientRect(), b = root.value.getBoundingClientRect()
  box.value = { x: a.left - b.left, y: a.top - b.top, w: a.width, h: a.height }
}
function select(n: number, i: number, o: { extend?: boolean; reveal?: boolean } = {}) {
  const x = nav.value[clamp(n, 0, nav.value.length - 1)], k = cols.value[clamp(i, 0, cols.value.length - 1)]
  if (!x || !k) return
  cur.value = { key: x.key, col: k.p.id }
  if (!o.extend) anc.value = cur.value
  if (picked.value.size) picked.value = new Set()
  if (o.reveal !== false) { v.reveal(items.value.indexOf(x), inline ? 44 : 44); revealCol(clamp(i, 0, cols.value.length - 1)) }
  void nextTick(() => { locate(); if (!editing.value) catcher.value?.focus({ preventScroll: true }) })
}
function revealCol(i: number) {
  const s = inline ? body.value : outer.value, k = cols.value[i]!
  if (!s || k.left !== null) return
  const x = gutter.value + cols.value.slice(0, i).reduce((a, b) => a + b.w, 0), fz = gutter.value + cols.value.filter((b) => b.left !== null).reduce((a, b) => a + b.w, 0)
  if (x - fz < s.scrollLeft) s.scrollLeft = x - fz
  else if (x + k.w > s.scrollLeft + s.clientWidth) s.scrollLeft = x + k.w - s.clientWidth + 8
}
function clear() { stop(true); cur.value = anc.value = null }
/** 正在编辑的文本格：[[ 可以插入链接 */
const draft = new Draft(), linkable = ref(false)
let before = ''  // 打开时的原文。没改过就不写回，免得盖掉别人在这期间的修改
const TEXTY = new Set<PropType>(['title', 'text', 'number', 'url', 'email', 'phone'])

// ── 编辑 ─────────────────────────────────────────────────
function start(initial?: string) {
  const a = active.value
  if (!a || !db.writable.value) return
  const p = a.col.p, r = range.value!
  if (p.type === 'checkbox' && !lacks(a.item.row!, p)) { setValue(a.item.row!.id, p, !rawOf(a.item.row!, p)); return }
  if (p.type === 'formula' && db.structural.value && initial === undefined) { const el = cellEl(r.r, r.c); if (el) pop.value = { el, item: a.item, p }; return }
  if (isLocked(p)) { toast(t('「{name}」只有能改结构的人能改', { name: p.name })); return }
  if (!isEditable(p)) return
  if (lacks(a.item.row!, p)) {
    const typed = catcher.value!.value, id = a.item.row!.id
    catcher.value!.value = ''
    // 点提示上的按钮会让格子失去选中，先选回来再接着写
    askColumn(a.item.row!, p, () => {
      const n = nav.value.findIndex((x) => x.row!.id === id), i = cols.value.findIndex((x) => x.p.id === p.id)
      if (n < 0 || i < 0) return
      select(n, i)
      void nextTick(() => nextTick(() => { catcher.value!.value = typed; start(initial) }))
    })
    return
  }
  anc.value = cur.value
  if (TEXTY.has(p.type)) {
    high.value = 0
    editing.value = true
    linkable.value = p.type === 'text'
    const el = catcher.value!, old = String(rawOf(a.item.row!, p) ?? '')
    draft.open(old)
    before = initial === undefined ? old : '\0'
    if (initial === undefined) { el.value = linkable.value ? draft.open(old) : old; el.setSelectionRange(el.value.length, el.value.length) }
    void nextTick(() => { locate(); grow(); el.focus({ preventScroll: true }) })
  } else { const el = cellEl(r.r, r.c); if (el) pop.value = { el, item: a.item, p, initial } }
}
const high = ref(0)  // 编辑框撑开的高度。要写进模板，否则滚动引起重绘时会缩回一行
const grow = () => { const el = catcher.value; if (el && editing.value) { el.style.height = '0'; high.value = Math.max(box.value.h, Math.min(320, el.scrollHeight)); el.style.height = high.value + 'px' } }
/** 在最右边新增列并写入：grid 是「行 × 新列」的文字。 */
function newColumns(cells: string[][], rows: string[], names: string[] = []) {
  together(t('新增一列'), () => {
    const grid = cells.map((l) => l.map((x) => new Draft().close(x)))  // 写着 [[标题]] 的先换成链接，整列都是链接就成为链接列
    for (let j = 0; j < grid[0]!.length; j++) {
      const g = guess(grid.map((l) => l[j] ?? '')), id = db.addProp(g.type, { config: g.config, after: real.value.at(-1)!.p.id, name: names[j] }), p = db.d.props.get(id)!, pool = new Pool()
      const at = rows.filter((_, i) => (grid[i]?.[j] ?? '').trim()).map((id) => rec.get(id)?.db_id).filter((x): x is string => !!x && x !== db.id)
      if (at.length) void commit([...new Set(at)].filter(canShape).flatMap((x) => colOps(x, [p])), { label: t('新建属性') })  // 合并进来的条目，它自己的表里也要有这一列
      setMany(grid.map((l, i) => ({ id: rows[i]!, p, v: fromText(p, l[j] ?? '', pool) })).filter((x) => x.v !== undefined && x.v !== null && x.v !== ''))
    }
  })
}
/** 结束编辑。save=false 时放弃 */
function stop(save = true) {
  if (!editing.value) return
  editing.value = false
  const a = active.value, el = catcher.value!, s = linkable.value ? draft.close(el.value) : el.value
  el.value = ''
  el.style.height = ''
  if (!save || !a) return
  const p = a.col.p, id = a.item.row!.id
  if (p.id === GHOST) { if (s.trim()) newColumns([[s]], [id]); return }
  if (s === before || s === String(rawOf(rec.get(id) ?? a.item.row!, p) ?? '')) return
  const val = fromText(p, s, new Pool())
  if (val !== undefined) { setValue(id, p, val); return }
  // 不丢掉写下的内容：类型是猜的就整列退回文本，是人定的就问一句
  const asText = () => commit([{ op: 'prop.convert', database_id: db.id, id: p.id, type: 'text', config: {} }, { op: 'page.props', id, set: { [p.id]: s } }], { label: t('改成文本列') })
  if (a.item.row!.from) toast(t('「{s}」不是有效的数字', { s: s.slice(0, 20) }), { kind: 'error' })
  else if (p.config.auto && db.structural.value) void asText()
  else toast(t('「{s}」不是有效的数字', { s: s.slice(0, 20) }), { kind: 'error', ...(db.structural.value ? { ms: 8000, action: { label: t('改成文本列并记下'), run: () => void asText() } } : {}) })
}
function closePop(focus = true) { pop.value = null; if (focus) void nextTick(() => catcher.value?.focus({ preventScroll: true })) }
const setPop = (val: any) => { const x = pop.value; if (x) setValue(x.item.row!.id, x.p, val) }

function insertRow(o: Parameters<typeof db.create>[0], edit = true) {
  stop()
  const id = db.create(o)
  if (!edit) return
  void nextTick(() => { const n = nav.value.findIndex((x) => x.row!.id === id && (!o?.group || x.g?.key === o.group.key)); if (n >= 0) { select(n, cols.value.findIndex((x) => x.p.type === 'title')); void nextTick(() => nextTick(() => start())) } })
}
/** 空表里写第一条；格子就位前敲的字先由 holdKeys 收着，这里按原样补进去 */
function write() {
  insertRow({ group: undefined })
  const settled = async () => { for (let i = 0; i < 5; i++) await nextTick() }
  void settled().then(async () => {
    for (const [i, line] of releaseKeys().split('\n').entries()) {
      if (i) { key(new KeyboardEvent('keydown', { key: 'Enter' })); await settled() }
      if (line && catcher.value) { catcher.value.value += line; typed() }
    }
    catcher.value?.focus({ preventScroll: true })
  })
  return true
}

function typed() {
  const el = catcher.value!
  if (editing.value) { grow(); return }
  const a = active.value
  if (!a || !db.writable.value || composing) return
  const s = el.value
  if (TEXTY.has(a.col.p.type)) start(s)
  else { el.value = ''; if (isEditable(a.col.p) && s.trim()) start(s.trim()) }
}
let composing = false
function compStart() { composing = true; if (!editing.value && active.value && TEXTY.has(active.value.col.p.type) && db.writable.value) start('') }
function compEnd() { composing = false; typed() }

function key(e: KeyboardEvent) {
  if (e.isComposing || composing) return
  const r = range.value
  if (!r) return
  const go = (n: number, i: number, extend = false) => { e.preventDefault(); select(n, i, { extend }) }
  if (editing.value) {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); stop(); catcher.value?.focus({ preventScroll: true }) }
    else if (e.key === 'Enter' && !e.shiftKey && !e.altKey) {
      e.preventDefault()
      const it = active.value!.item, title = active.value!.col.p.type === 'title', lastOne = !nav.value[r.r + 1] || nav.value[r.r + 1]!.g?.key !== it.g?.key, filled = !!catcher.value!.value.trim()
      stop()
      // 连续录入：在最后一行写完标题回车，就接着新建下一行；空着回车则结束
      if (title && lastOne && filled && !db.config.value.sorts?.length) insertRow({ group: it.g })
      else select(lastOne && !filled ? r.r : r.r + 1, r.c)
    } else if (e.key === 'Tab') { stop(); go(r.r, r.c + (e.shiftKey ? -1 : 1)) }
    e.stopPropagation()
    return
  }
  const m = mod(e), last = nav.value.length - 1, lc = real.value.length - 1
  const vert = (d: number) => (m ? (d > 0 ? last : 0) : r.r + d), hor = (d: number) => (m ? (d > 0 ? lc : 0) : r.c + d)
  switch (e.key) {
    case 'ArrowDown': go(vert(1), r.c, e.shiftKey); break
    case 'ArrowUp': go(vert(-1), r.c, e.shiftKey); break
    case 'ArrowLeft': go(r.r, hor(-1), e.shiftKey); break
    case 'ArrowRight': go(r.r, hor(1), e.shiftKey); break
    case 'PageDown': go(r.r + 15, r.c, e.shiftKey); break
    case 'PageUp': go(r.r - 15, r.c, e.shiftKey); break
    case 'Home': go(m ? 0 : r.r, 0, e.shiftKey); break
    case 'End': go(m ? last : r.r, lc, e.shiftKey); break
    case 'Tab': if (e.shiftKey ? r.c > 0 || r.r > 0 : r.c < lc || r.r < last) go(r.r + (e.shiftKey ? (r.c ? 0 : -1) : r.c >= lc ? 1 : 0), e.shiftKey ? (r.c ? r.c - 1 : lc) : r.c >= lc ? 0 : r.c + 1); break
    case 'Enter': e.preventDefault(); if (m) db.open(active.value!.item.row!.id); else if (e.shiftKey) insertRow({ after: active.value!.item.row, group: active.value!.item.g }); else start(); break
    case 'F2': e.preventDefault(); start(); break
    case ' ': e.preventDefault(); if (active.value!.col.p.type === 'checkbox') toggleRange(); else db.open(active.value!.item.row!.id, undefined, 'side'); break
    case 'Escape': e.preventDefault(); e.stopPropagation(); clear(); catcher.value?.blur(); break
    case 'Delete': case 'Backspace': e.preventDefault(); if (m) { pickRange() } else wipe(); break
    default:
      if (m && e.key.toLowerCase() === 'a') { e.preventDefault(); anc.value = { key: nav.value[0]!.key, col: cols.value[0]!.p.id }; cur.value = { key: nav.value[last]!.key, col: cols.value[lc]!.p.id } } else if (m && e.key.toLowerCase() === 'd') { e.preventDefault(); fillDown() } else if (m && !e.shiftKey && e.key.toLowerCase() === 'r' && r.c0 !== r.c1) { e.preventDefault(); fillRight() }
      return
  }
  e.stopPropagation()
}
const cells = () => { const r = range.value!; return { rows: nav.value.slice(r.r0, r.r1 + 1).map((x) => x.row!), ps: cols.value.slice(r.c0, r.c1 + 1).map((x) => x.p).filter((p) => p.id !== GHOST) } }
function wipe() { if (!db.writable.value) return; const { rows, ps } = cells(); setMany(rows.flatMap((r) => ps.filter(isEditable).filter((p) => rawOf(r, p) !== undefined && rawOf(r, p) !== '').map((p) => ({ id: r.id, p, v: p.type === 'title' ? '' : null }))), [], t('清空单元格')) }
function toggleRange() { const { rows, ps } = cells(), p = ps.filter((x) => x.type === 'checkbox'); const on = !rows.every((r) => p.every((x) => rawOf(r, x))); setMany(rows.flatMap((r) => p.map((x) => ({ id: r.id, p: x, v: on })))) }
function pickRange() { const r = range.value!; picked.value = new Set(nav.value.slice(r.r0, r.r1 + 1).map((x) => x.row!.id)); cur.value = anc.value = null }

// ── 剪贴板 ───────────────────────────────────────────────
const MIME = 'application/x-gotion-cells'
function copy(e: ClipboardEvent, cut = false) {
  if (editing.value || !range.value || !e.clipboardData) return
  e.preventDefault()
  const { rows, ps } = cells(), q = (s: string) => (/[\t\n"]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s)
  const grid = rows.map((r) => ps.map((p) => ({ t: toText(r, p), type: p.type, prop: p.id, db: p.database_id, v: rawOf(r, p) ?? null })))
  e.clipboardData.setData('text/plain', grid.map((l) => l.map((x) => q(x.t)).join('\t')).join('\n'))
  e.clipboardData.setData(MIME, JSON.stringify({ rows: grid } satisfies Clip))
  if (cut) wipe()
}
function parseTsv(s: string): string[][] {
  const out: string[][] = [[]]
  let i = 0, cell = '', quoted = false
  const x = s.replace(/\r\n?/g, '\n').replace(/\n$/, '')
  for (; i < x.length; i++) {
    const ch = x[i]!
    if (quoted) { if (ch === '"') { if (x[i + 1] === '"') { cell += '"'; i++ } else quoted = false } else cell += ch; continue }
    if (ch === '"' && !cell) quoted = true
    else if (ch === '\t') { out.at(-1)!.push(cell); cell = '' } else if (ch === '\n') { out.at(-1)!.push(cell); cell = ''; out.push([]) } else cell += ch
  }
  out.at(-1)!.push(cell)
  return out
}
/** 一次粘贴最多新建这么多行；更多的走导入 */
const PASTE_ROWS = 10_000
async function paste(e: ClipboardEvent) {
  // 点一下空格子就在输入状态；还没写字、粘的又是一片表格，那就按表格铺开，不挤进这一格
  if (editing.value && !catcher.value!.value && e.clipboardData && (e.clipboardData.types.includes(MIME) || /[^\n]\t|\t[^\n]/.test(e.clipboardData.getData('text/plain')))) stop(false)
  if (editing.value || !range.value || !e.clipboardData || !db.writable.value) return
  e.preventDefault()
  const r = range.value, a = active.value!, files = [...e.clipboardData.files]
  if (files.length && a.col.p.type === 'files') {
    try { const up = await Promise.all(files.map((f) => uploadFile(f, a.item.row!.id))); setValue(a.item.row!.id, a.col.p, [...(rawOf(rec.get(a.item.row!.id)!, a.col.p) ?? []), ...up.map((f) => ({ name: f.name, url: f.url, mime: f.mime, size: f.size }))]) } catch (x) { toastError(x) }
    return
  }
  const raw = e.clipboardData.getData(MIME), plain = e.clipboardData.getData('text/plain')
  const grid = raw ? (JSON.parse(raw) as Clip).rows : plain ? parseTsv(plain).map((l) => l.map((x) => ({ t: x, type: '', prop: '', db: '', v: null }))) : null
  if (!grid) return
  const one = grid.length === 1 && grid[0]!.length === 1, H = one ? r.r1 - r.r0 + 1 : Math.max(grid.length, many.value ? Math.floor((r.r1 - r.r0 + 1) / grid.length) * grid.length : 0), W = one ? r.c1 - r.c0 + 1 : grid[0]!.length
  // 粘进空表、第一行又明显是表头（和现有列名对得上，或者下面有数字、日期之类而它全是文字）：直接当列名
  const texts = grid.map((l) => l.map((x) => x.t)), blankTable = r.r0 === 0 && r.c0 === 0 && !one && db.rows.value.every((x) => !x.title && !Object.keys(x.props ?? {}).length)
  const first = texts[0]!, titled = blankTable && texts.length > 1 && first.every((x) => x.trim() && guess([x]).type === 'text') && new Set(first).size === first.length
  const head_ = titled && db.structural.value && first.some((x, k) => x.trim() === cols.value[k]?.p.name.trim() || guess(texts.slice(1).map((l) => l[k] ?? '')).type !== 'text')
  if (head_) { grid.shift(); texts.shift() }
  const names = head_ ? first : [], rowsN = head_ ? H - 1 : H, room = cols.value.length - r.c0 - (cols.value.length > real.value.length ? 1 : 0), more = db.structural.value ? Math.max(0, W - Math.max(0, room)) : 0
  let skipped = 0
  const rowsAt: string[] = nav.value.slice(r.r0, r.r0 + rowsN).map((x) => x.row!.id)
  together(t('粘贴'), () => {
    const pool = new Pool(), list: { id: string; p: Prop; v: any }[] = []
    let ps = cols.value.slice(r.c0, r.c0 + Math.min(W, room)).map((x) => x.p)
    // 粘贴内容比现有的行、列多：自动补上
    for (let n = Math.min(PASTE_ROWS, r.r0 + rowsN - nav.value.length); n > 0; n--) rowsAt.push(db.create({ group: a.item.g, template: null }))
    // 列名对得上的保留原来的类型；对不上的是还没用过的默认列，改名并按内容换类型
    if (names.length) ps = ps.map((p, k) => {
      if (p.name.trim() === names[k]!.trim()) return p
      const ops: Op[] = [{ op: 'prop.update', database_id: db.id, id: p.id, set: { name: names[k] } }], g = guess(texts.map((l) => l[k] ?? ''))
      if (p.type !== 'title' && p.type !== g.type) ops.push({ op: 'prop.convert', database_id: db.id, id: p.id, type: g.type, config: g.config, values: {} })
      void commit(ops)
      return db.d.props.get(p.id)!
    })
    // 先写标题：同一批里的格子写着 [[标题]] 时，不分先后都找得到对方
    const at = ps.findIndex((p) => p.type === 'title')
    if (at >= 0) setMany(rowsAt.map((id, i) => ({ id, p: ps[at]!, v: fromClip(grid[i % grid.length]![at % grid[0]!.length] ?? { t: '', type: '', prop: '', db: '', v: null }, ps[at]!, pool) ?? '' })))
    rowsAt.forEach((id, i) => ps.forEach((p, k) => {
      if (!isEditable(p) || k === at) return
      const val = fromClip(grid[i % grid.length]![k % grid[0]!.length] ?? { t: '', type: '', prop: '', db: '', v: null }, p, pool)
      if (val === undefined) skipped++; else list.push({ id, p, v: val })
    }))
    setMany(list, pool.ops())
    if (more) newColumns(rowsAt.map((_, i) => texts[i % texts.length]!.slice(W - more)), rowsAt, names.slice(W - more))
  })
  const cut = rowsN - rowsAt.length
  if (cut > 0) toast(t('内容太多，最后 {n} 行没有粘贴进来。这么多行可以存成 CSV 再导入', { n: cut }), { kind: 'error', ms: 12_000 })
  else if (skipped) toast(t('有 {n} 个单元格的内容与属性类型不符，已跳过', { n: skipped }))
  else if (titled && !head_) toast(t('已粘贴 {n} 行', { n: rowsAt.length }), { ms: 8000, action: { label: t('第一行是列名'), run: () => together(t('第一行作为列名'), () => { real.value.slice(r.c0, r.c0 + W).forEach((x, k) => void commit({ op: 'prop.update', database_id: db.id, id: x.p.id, set: { name: first[k] } })); void commit({ op: 'page.trash', id: rowsAt[0]! }) }) } })
  void nextTick(() => { const x = nav.value[Math.min(r.r0 + H - 1, nav.value.length - 1)], k = real.value[Math.min(r.c0 + W - 1, real.value.length - 1)]; if (x && k) { anc.value = { key: nav.value[r.r0]!.key, col: cols.value[r.c0]!.p.id }; cur.value = { key: x.key, col: k.p.id } } })
}
function fillDown() { const r = range.value!; if (!db.writable.value || r.r0 === r.r1) return; const src = nav.value[r.r0]!.row!, ps = cells().ps.filter(isEditable); setMany(nav.value.slice(r.r0 + 1, r.r1 + 1).flatMap((x) => ps.map((p) => ({ id: x.row!.id, p, v: rawOf(src, p) ?? null }))), [], t('向下填充')) }
/** 向右填充：每行最左一格的内容写到右边，等同于复制后粘贴 */
function fillRight() {
  if (!db.writable.value) return
  const { rows, ps } = cells(), [src, ...to] = ps, pool = new Pool()
  if (!src) return
  let skipped = 0
  const list = rows.flatMap((r) => to.filter(isEditable).flatMap((p) => { const v = fromClip({ t: toText(r, src), type: src.type, prop: src.id, db: db.id, v: rawOf(r, src) ?? null }, p, pool); if (v === undefined) { skipped++; return [] } return [{ id: r.id, p, v }] }))
  setMany(list, pool.ops(), t('向右填充'))
  if (skipped) toast(t('有 {n} 个单元格的内容与属性类型不符，已跳过', { n: skipped }))
}

// ── 鼠标 ─────────────────────────────────────────────────
const hitCell = (x: number, y: number) => { const el = document.elementFromPoint(x, y), td = el?.closest<HTMLElement>('.td'), tr = el?.closest<HTMLElement>('.tr'); return td && tr && rowsEl.value?.contains(tr) ? { n: Number(tr.dataset.n), i: Number(td.dataset.i) } : null }
let mouse = false  // 以按下时为准：Safari 内核在触屏点按后补发的 click 也自称是鼠标
function down(e: PointerEvent) {
  mouse = e.pointerType === 'mouse'
  const el = e.target as HTMLElement
  if (e.button === 2) { const h = hitCell(e.clientX, e.clientY); if (h && range.value && (h.n < range.value.r0 || h.n > range.value.r1)) select(h.n, h.i, { reveal: false }); return }
  if (e.button || el === catcher.value) return
  if (el.closest('[data-fill]')) { startFill(e); return }
  if (el.closest('.gut')) { stop(); return }
  const td = el.closest<HTMLElement>('.td'), tr = el.closest<HTMLElement>('.tr')
  if (!td || !tr) { if (!el.closest('.th')) clear(); return }
  if (el.closest('a,button')) { stop(); return }
  const n = Number(tr.dataset.n), i = Number(td.dataset.i)
  stop()
  if (e.pointerType !== 'mouse') return  // 触屏：滑动是滚动，点按在 tap 里处理
  e.preventDefault()
  select(n, i, { extend: e.shiftKey, reveal: false })
  if (e.shiftKey) return
  let moved = false
  const move = (m: PointerEvent) => {
    const h = hitCell(m.clientX, m.clientY)
    autoscroll(m)
    if (h && (h.n !== n || h.i !== i || moved)) { moved = true; const x = nav.value[h.n], k = cols.value[h.i]; if (x && k) cur.value = { key: x.key, col: k.p.id } }
  }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); stopScroll(); if (!moved) start(); else void nextTick(() => { locate(); catcher.value?.focus({ preventScroll: true }) }) }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
function tap(e: MouseEvent) {
  if (mouse || (e.target as Element).closest('a,button,.gut')) return
  const h = hitCell(e.clientX, e.clientY)
  if (h) { select(h.n, h.i); void nextTick(() => start()) }
}
let scroller: ReturnType<typeof setInterval> | undefined
function autoscroll(m: PointerEvent) {
  stopScroll()
  const s = outer.value, h = inline ? body.value : outer.value
  if (!s || !h) return
  const a = s.getBoundingClientRect(), b = h.getBoundingClientRect(), dy = m.clientY > a.bottom - 40 ? 14 : m.clientY < a.top + 60 ? -14 : 0, dx = m.clientX > b.right - 40 ? 14 : m.clientX < b.left + 30 ? -14 : 0
  if (dx || dy) scroller = setInterval(() => { s.scrollTop += dy; h.scrollLeft += dx }, 16)
}
const stopScroll = () => clearInterval(scroller)
function startFill(e: PointerEvent) {
  e.preventDefault()
  const r = range.value!
  const move = (m: PointerEvent) => { autoscroll(m); const h = hitCell(m.clientX, m.clientY); if (h) fillTo.value = h.n }
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up); stopScroll()
    const to = fillTo.value
    fillTo.value = null
    if (to === null || (to >= r.r0 && to <= r.r1)) return
    const fwd = to > r.r1, n = fwd ? to - r.r1 : r.r0 - to, list: { id: string; p: Prop; v: any }[] = []
    for (let j = r.c0; j <= r.c1; j++) { const p = cols.value[j]!.p; if (!isEditable(p) || p.id === GHOST) continue; const vals = nav.value.slice(r.r0, r.r1 + 1).map((x) => rawOf(x.row!, p) ?? null), out = series(fwd ? vals : [...vals].reverse(), n); out.forEach((val, i) => list.push({ id: nav.value[fwd ? r.r1 + 1 + i : r.r0 - 1 - i]!.row!.id, p, v: val })) }
    setMany(list, [], t('填充'))
    anc.value = { key: nav.value[Math.min(r.r0, to)]!.key, col: cols.value[r.c0]!.p.id }
    cur.value = { key: nav.value[Math.max(r.r1, to)]!.key, col: cols.value[r.c1]!.p.id }
  }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
const outside = (e: PointerEvent) => { const el = e.target as Element; if (!cur.value || root.value?.contains(el) || el.closest('.pop,.dialog,.bb,.scrim')) return; clear() }
onMounted(() => addEventListener('pointerdown', outside, true))
onBeforeUnmount(() => { stop(); removeEventListener('pointerdown', outside, true); stopScroll() })
function context(e: MouseEvent) {
  const tr = (e.target as Element).closest<HTMLElement>('.tr'), x = tr && nav.value[Number(tr.dataset.n)]
  if (!x || (e.target as Element).closest('a')) return
  openMenu(e, () => rowMenu(db, x.row!, { group: x.g, reveal }), { width: 236 })
}
function gripClick(e: MouseEvent) { const g = (e.target as Element).closest('[data-grip]'); if (g) { const x = nav.value[Number(g.closest<HTMLElement>('.tr')!.dataset.n)]!; openMenu(g, () => rowMenu(db, x.row!, { group: x.g, reveal }), { width: 236 }) } else tap(e) }

// ── 行选择 ───────────────────────────────────────────────
const picked = ref(new Set<string>())
let pivot = -1
function pick(x: Item, e: MouseEvent) {
  const s = new Set(picked.value)
  cur.value = anc.value = null
  if (e.shiftKey && pivot >= 0) for (const y of nav.value.slice(Math.min(pivot, x.n), Math.max(pivot, x.n) + 1)) s.add(y.row!.id)
  else if (s.has(x.row!.id)) s.delete(x.row!.id); else s.add(x.row!.id)
  pivot = x.n
  picked.value = s
}
const allPicked = computed(() => picked.value.size > 0 && picked.value.size >= db.rows.value.length)
const pickAll = () => { picked.value = allPicked.value ? new Set() : new Set(db.rows.value.map((r) => r.id)) }
function globalKey(e: KeyboardEvent) { if (e.key === 'Escape' && picked.value.size && !document.querySelector('.pop,.scrim')) { e.stopPropagation(); picked.value = new Set() } }
onMounted(() => addEventListener('keydown', globalKey, true))
onBeforeUnmount(() => removeEventListener('keydown', globalKey, true))
watch(() => db.view.value?.id, () => { picked.value = new Set(); clear() })

// ── 拖放行 ───────────────────────────────────────────────
const dropAt = ref<{ key: string; side: 'before' | 'after' | 'inside' } | null>(null)
let dragFrom: { id: string; key?: string } | undefined  // 从哪一组拖出来的
const dragRow = (x: Item, e: DragEvent) => { dragFrom = { id: x.row!.id, key: x.g?.key }; dragPages(picked.value.has(x.row!.id) ? nav.value.map((y) => y.row!.id).filter((i) => picked.value.has(i)) : [x.row!.id], e) }
function dragOver(e: DragEvent) {
  if (!draggedPages.value.length || !db.writable.value) return
  const el = (e.target as Element).closest<HTMLElement>('[data-k],[data-g]')
  if (!el) return
  e.preventDefault()
  e.dataTransfer!.dropEffect = 'move'
  if (el.dataset.g !== undefined) { dropAt.value = { key: el.dataset.g, side: 'inside' }; return }
  const r = el.getBoundingClientRect(), y = (e.clientY - r.top) / r.height
  dropAt.value = { key: el.dataset.k!, side: sub.value && y > 0.3 && y < 0.7 && !draggedPages.value.includes(nav.value[Number(el.dataset.n)]!.row!.id) ? 'inside' : y < 0.5 ? 'before' : 'after' }
}
function drop(e: DragEvent) {
  const at = dropAt.value, ids = [...draggedPages.value]
  dropAt.value = null
  if (!at || !ids.length) return
  e.preventDefault()
  e.stopPropagation()
  endDrag()
  const target = items.value.find((x) => x.key === at.key), g = target?.g, as = (i: string) => { const r = rec.get(i); return r && asRow(r, db.id) }, mine = ids.filter((i) => as(i)?.db_id === db.id), foreign = ids.filter((i) => as(i)?.db_id !== db.id && i !== db.id)
  if (!target) return
  const ops: Op[] = []
  if (at.side === 'inside' && target.k === 'row' && sub.value) { setMany(mine.map((id) => ({ id, p: db.d.props.get(sub.value!.parent)!, v: [target.row!.id] })), [], t('设为子项')); reveal(target.row!.id); return }
  let lo: string | null = null, hi: string | null = null
  if (target.k === 'row') {
    const l = nav.value.filter((x) => x.g?.key === g?.key && !ids.includes(x.row!.id)), i = l.findIndex((x) => x.key === target.key)
    const a = at.side === 'before' ? l[i - 1] : l[i], b = at.side === 'before' ? l[i] : l[i + 1]
    lo = a?.row!.position ?? null; hi = b?.row!.position ?? null
    if (lo && hi && lo >= hi) hi = null
  } else lo = g?.rows.at(-1)?.position ?? null
  const pos = spots(ids.length, lo, hi), place = (l: string[]) => arrange(db.id, l.map((id) => [id, pos[ids.indexOf(id)]!]), can(db.id, 'edit'))
  const val = g && g.value !== undefined ? { [g.prop.id]: g.value } : null, source = dragFrom && ids.includes(dragFrom.id) ? dragFrom.key : undefined
  ops.push(...place(mine))
  mine.forEach((id) => { const v = regroup(g, as(id)!, source); if (v !== undefined) ops.push({ op: 'page.props', id, via: db.id, set: { [g!.prop.id]: v } }) })
  ops.push(...place(foreign), ...(val ? foreign.map((id) => ({ op: 'page.props', id, via: db.id, set: val })) : []))
  if (!ops.length) { toast(t('能编辑这张合集的人才能调整合并进来的条目的顺序')); return }
  void commit(ops, { label: t('移动行') })
  if (c.value.sorts?.length && mine.length && target.k === 'row') toast(t('当前按属性排序，手动顺序不会显示'), { action: { label: t('清除排序'), run: () => db.set({ sorts: undefined }) } })
}
const dropOf = (k: string) => (dropAt.value?.key === k ? dropAt.value.side : '')

// ── 内嵌模式：表头与主体各自横向滚动，保持同步 ─────────────
const shadow = ref(false)
function sync() { if (head.value && body.value) head.value.scrollLeft = body.value.scrollLeft; shadow.value = (inline ? body.value?.scrollLeft ?? 0 : outer.value?.scrollLeft ?? 0) > 4; if (cur.value) locate() }
onMounted(() => { if (!inline) outer.value?.addEventListener('scroll', sync, { passive: true }) })
onBeforeUnmount(() => outer.value?.removeEventListener('scroll', sync))
watch(() => [v.range.value, cols.value], () => { if (cur.value) void nextTick(locate) })
const visible = computed(() => items.value.slice(v.range.value[0], v.range.value[1]))
defineExpose({ insertRow: () => insertRow({ top: !c.value.sorts?.length, group: undefined }), enter: () => select(0, 0), write })
</script>

<template>
  <div ref="root" class="tbl" :class="{ inline, shadow }" role="grid" :aria-rowcount="nav.length" @dragover="dragOver" @drop="drop" @dragleave.self="dropAt = null">
    <div ref="head" class="thead">
      <div class="hr" :style="{ width: width + ADDW + 'px' }">
        <div class="gut" :style="{ width: gutter + 'px' }"><button class="check" :class="{ on: allPicked, some: picked.size }" :aria-label="t('全选')" @click="pickAll"><Check v-if="allPicked" :size="11" :stroke-width="3.2" /></button></div>
        <div v-for="(k, i) in real" :key="k.p.id" class="th" :data-h="k.p.id" :class="{ fz: k.left !== null, last: k.last, dragging: colDrag?.id === k.p.id }" :style="{ width: k.w + 'px', left: k.left === null ? undefined : k.left + 'px' }" role="columnheader" @contextmenu.prevent="colMenu($event.currentTarget as Element, k.p, i)">
          <button class="hb" :title="[k.p.description, limitText(k.p)].filter(Boolean).join('\n')" @pointerdown="headDown($event, k.p, i)" @keydown.enter.prevent="colMenu(($event.currentTarget as Element), k.p, i)"><component :is="PROP_ICONS[k.p.type]" :size="15" class="hi" /><span class="ellipsis">{{ k.p.name }}</span><component :is="k.p.config.restrict === 'hidden' ? EyeOff : Lock" v-if="k.p.config.restrict" :size="12" class="lk" :aria-label="limitText(k.p)" /></button><i class="rz" @pointerdown="resize($event, k.p)" @dblclick="fit(k.p)" />
        </div>
        <button v-if="db.structural.value" v-tip="t('新建属性。也可以直接在下面的空格里写')" class="add" :aria-label="t('新建属性')" @click="addCol"><Plus :size="16" /></button>
      </div>
    </div>
    <div ref="body" class="tbody" @scroll.passive="sync" @pointerdown="down" @click="gripClick" @contextmenu="context">
      <div ref="rowsEl" class="rows" :style="{ height: v.total.value + 'px', minWidth: width + ADDW + 'px' }">
        <div :style="{ height: v.offsets.value[v.range.value[0]] + 'px' }" />
        <template v-for="x in visible" :key="x.key">
          <TableRow v-if="x.k === 'row'" :ref="(el: any) => wrapping && v.measure(el?.$el ?? null, x.key)" :row="x.row!" :k="x.key" :n="x.n" :cols="cols" :gutter="gutter" :depth="x.depth" :kids="x.kids" :open="x.open" :tree="!!sub" :sel="selOf(x.n)" :act="actOf(x.n)" :corner="range && !editing && fillTo === null && x.n === range.r1 && range.c1 < real.length ? range.c1 : -1" :picked="picked.has(x.row!.id)" :wrap="wrapping" :h="rowH" :writable="db.writable.value" :drop="dropOf(x.key)" :comments="props.comments[x.row!.id]" :tint="db.tint(x.row!)" @toggle="setValue(x.row!.id, $event, !rawOf(x.row!, $event))" @open="db.open(x.row!.id, $event)" @expand="expand(x.row!.id)" @pick="pick(x, $event)" @dragstart="dragRow(x, $event)" />
          <div v-else-if="x.k === 'group'" class="gr" :data-g="x.key" :class="{ over: dropOf(x.key) }"><div class="stick" :style="{ left: (inline ? 4 : gutter - 26) + 'px' }"><button class="icon-btn sm" :aria-label="t('折叠')" @click="toggleGroup(x.g!)"><component :is="x.open ? ChevronDown : ChevronRight" :size="16" /></button><GroupLabel :group="x.g!" /><span class="dimmer num">{{ x.g!.rows.length }}</span><span class="ga"><button v-if="db.writable.value" class="icon-btn sm" :aria-label="t('在此组新建')" @click="insertRow({ group: x.g })"><Plus :size="15" /></button><button class="icon-btn sm" :aria-label="t('更多')" @click="groupMenu($event, x.g!)"><MoreHorizontal :size="15" /></button></span></div></div>
          <div v-else-if="x.k === 'new'" class="nr" :data-g="x.key" :class="{ over: dropOf(x.key) }" :style="{ paddingLeft: gutter + 'px' }"><button :style="{ left: gutter + 'px', paddingLeft: 9 + x.depth * 20 + 'px' }" @click="insertRow({ group: x.g, parent: x.parent })"><Plus :size="15" />{{ x.parent ? t('新建子项') : t('新建') }}</button></div>
          <div v-else class="cr"><div class="gut" :style="{ width: gutter + 'px' }" /><button v-for="(k, i) in real" :key="k.p.id" class="cc" :class="{ fz: k.left !== null, set: c.calc?.[k.p.id] }" :style="{ width: k.w + 'px', left: k.left === null ? undefined : k.left + 'px' }" @click="openMenu($event, () => calcMenu(db, k.p), { placement: 'top-start' })"><template v-if="c.calc?.[k.p.id]"><small>{{ calcLabel(c.calc[k.p.id]!) }}</small><b class="num">{{ calcs.get(x.key + k.p.id) }}</b></template><small v-else-if="i === 0 && !x.g" class="num ct">{{ t('{n} 项', { n: db.total.value }) }}</small><small v-else class="ph">{{ t('统计') }}</small></button></div>
        </template>
      </div>
    </div>
    <textarea ref="catcher" class="catch" :class="{ on: editing }" tabindex="-1" rows="1" :aria-label="t('单元格编辑')" :placeholder="editing && linkable ? t('随便写，@ 可链接') : undefined" autocomplete="off" :style="{ transform: `translate(${box.x}px,${box.y}px)`, width: Math.max(box.w, editing ? 160 : 0) + 'px', height: (editing ? Math.max(high, box.h) : box.h) + 'px' }" @keydown="key" @input="typed" @compositionstart="compStart" @compositionend="compEnd" @blur="stop()" @copy="copy" @cut="copy($event, true)" @paste="paste" />
    <LinkMenu v-if="editing && linkable && catcher" :input="catcher" :draft="draft" :self="active?.item.row?.id" />
    <i v-if="colDrag" class="cl" :style="{ left: colDrag.x + 'px' }" />
    <Popover v-if="pop" :key="pop.item.key + pop.p.id" :anchor="pop.el" :width="pop.p.type === 'date' || pop.p.type === 'formula' ? 'auto' : 300" @close="closePop()"><FormulaEditor v-if="pop.p.type === 'formula'" :prop="pop.p" :row="pop.item.row" @close="closePop()" /><ValueEditor v-else :prop="db.d.props.get(pop.p.id) ?? pop.p" :value="rawOf(rec.get(pop.item.row!.id) ?? pop.item.row!, pop.p)" :row-id="pop.item.row!.id" :initial="pop.initial" @change="setPop" @done="closePop()" /></Popover>
    <AiFill v-if="filling" :prop="filling" @close="filling = null" />
    <Popover v-if="editProp" :anchor="editProp.el" :width="296" @close="editProp = null"><PropPanel :prop="editProp.p" :focus-name="editProp.fresh" @close="editProp = null" /></Popover>
    <BatchBar v-if="picked.size" :ids="[...picked]" @clear="picked = new Set()" />
  </div>
</template>

<style scoped>
.tbl { position: relative; font: 14px/1.5 var(--font); }
.thead { position: sticky; top: 0; z-index: 6; background: var(--bg); }
.inline .thead { overflow: hidden; }
.inline .tbody { overflow-x: auto; overflow-y: hidden; scrollbar-width: thin; }
.hr { display: flex; height: 34px; border-bottom: 1px solid var(--line-2); min-width: 100%; }
.gut { position: sticky; left: 0; z-index: 3; flex: none; display: flex; align-items: center; justify-content: flex-end; padding-right: 7px; background: var(--bg); }
.hr .check { width: 15px; height: 15px; border-color: var(--fg-4); opacity: 0; } .hr:hover .check, .hr .check.on, .hr .check.some { opacity: 1; }
.th { flex: none; position: relative; border-right: 1px solid var(--line); color: var(--fg-2); }
.th.fz, .cc.fz { position: sticky; z-index: 2; background: var(--bg); }
.shadow .th.last::after, .shadow :deep(.td.last)::after { content: ""; position: absolute; top: 0; bottom: -1px; right: -7px; width: 6px; background: linear-gradient(90deg, rgba(0, 0, 0, .07), transparent); pointer-events: none; }
.shadow :deep(.td.last) { overflow: visible; }
.hb { display: flex; align-items: center; gap: 7px; width: 100%; height: 100%; padding: 0 9px; touch-action: pan-x pan-y; }
.hb:hover { background: var(--bg-hover); }
.hi { color: var(--fg-3); }
.lk { color: var(--fg-3); flex: none; margin-left: auto; }
.dragging { opacity: .4; }
.rz { position: absolute; right: -4px; top: 0; bottom: 0; width: 7px; cursor: col-resize; z-index: 4; touch-action: none; }
.rz:hover, .rz:active { background: var(--accent); opacity: .55; }
.add { width: 34px; display: grid; place-items: center; color: var(--fg-3); } .add:hover { background: var(--bg-hover); color: var(--fg); }
.rows { position: relative; }
.gr { height: 46px; display: flex; align-items: flex-end; border-bottom: 1px solid var(--line); }
.stick { position: sticky; display: flex; align-items: center; gap: 7px; height: 36px; max-width: 90cqi; }
.ga { display: flex; opacity: 0; } .gr:hover .ga { opacity: 1; }
.nr { height: 34px; border-bottom: 1px solid var(--line); }
.nr button { position: sticky; display: flex; align-items: center; gap: 6px; height: 33px; padding-right: 14px; color: var(--fg-3); }
.nr:hover { background: var(--bg-hover); } .nr:hover button { color: var(--fg-2); }
.over { box-shadow: inset 0 0 0 2px var(--accent); }
.cr { display: flex; height: 34px; }
.cc { flex: none; display: flex; align-items: center; justify-content: flex-end; gap: 6px; padding: 0 9px; overflow: hidden; white-space: nowrap; }
.cc small { color: var(--fg-3); font-size: 12px; } .cc b { font-weight: 550; } .cc .ph { opacity: 0; } .cr:hover .ph { opacity: .8; } .cc:hover { background: var(--bg-hover); } .ct { margin-right: auto; }
.catch { position: absolute; top: 0; left: 0; z-index: 5; margin: 0; padding: 6px 9px; border: 0; resize: none; opacity: 0; pointer-events: none; font: 14px/1.5 var(--font); background: var(--bg-raise); outline: none; overflow: hidden; }
.catch.on { opacity: 1; pointer-events: auto; box-shadow: inset 0 0 0 2px var(--accent), var(--shadow-2); border-radius: 2px; overflow: auto; }
.cl { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--accent); z-index: 7; pointer-events: none; }
@media (max-width: 760px) { .catch { font-size: 16px; } }
@media (hover: none) { .ga { opacity: 1; } .cc .ph { opacity: .6; } .hr .check { opacity: .6; } }
</style>
