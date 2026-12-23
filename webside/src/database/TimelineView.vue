<script setup lang="ts">
/** 时间线（甘特图）：拖动平移、拉伸两端、依赖箭头、多级缩放。 */
import { ChevronDown, ChevronLeft, ChevronRight, PanelLeftClose, PanelLeftOpen, Plus, Unlink } from '@lucide/vue'
import { computed, inject, nextTick, onMounted, ref, shallowRef, watch, type Ref } from 'vue'
import { addDays, addMonths, diffDays, fmt, startOfWeek, ymd } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { holdToDrag } from '@/lib/touch'
import { isMobile, openMenu, prefs, toast } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import Cell from './Cell.vue'
import { useDb } from './ctx'
import { isDone, safeValue, viewRows, type Group } from './engine'
import { isEmpty } from './formula/run'
import { follow, type Bar } from './shift'
import { isEditable, rawOf, setMany } from './values'
import GroupLabel from './GroupLabel.vue'
import { rowMenu } from './rowMenu'
import { midnight, spanEdits, spanOf, writeSpan, type Span } from './span'
import { useTree } from './tree'
import { useVirtual } from './virtual'

defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config, scroller = inject<Ref<HTMLElement | null>>('scroller', ref(null))
const p1 = computed(() => (c.value.date ? db.d.props.get(c.value.date) : db.props.value.find((p) => p.type === 'date'))), p2 = computed(() => (c.value.date_end ? db.d.props.get(c.value.date_end) : undefined))
const movable = computed(() => db.writable.value && p1.value?.type === 'date' && isEditable(p1.value) && (!p2.value || (p2.value.type === 'date' && isEditable(p2.value))))
const ZOOM = { day: 76, week: 38, month: 15, quarter: 5.2, year: 1.9 } as const
const zoom = computed(() => c.value.zoom ?? 'month'), px = computed(() => ZOOM[zoom.value])
const status = computed(() => db.props.value.find((p) => p.type === 'status'))
const spans = computed(() => { const m = new Map<string, Span>(); for (const r of db.rows.value) { const s = spanOf(r, p1.value, p2.value); if (s) m.set(r.id, s) } return m })
const pad = computed(() => Math.round(1400 / px.value))
const now = midnight(new Date()), more = ref([0, 0])
const from = computed(() => { let a = now; for (const s of spans.value.values()) if (s.start < a) a = s.start; return addDays(a, -pad.value - more.value[0]!) }), to = computed(() => { let b = now; for (const s of spans.value.values()) if (s.end > b) b = s.end; return addDays(b, pad.value + more.value[1]!) })
const total = computed(() => diffDays(from.value, to.value) + 1), width = computed(() => total.value * px.value)
const xOf = (d: Date) => diffDays(from.value, d) * px.value

// ── 行 ───────────────────────────────────────────────────
const { sub, expand, reveal, walk } = useTree(db)
interface Item { k: 'row' | 'group' | 'new'; key: string; row?: Page; g?: Group; depth?: number; kids?: number; open?: boolean }
const LW = computed(() => (isMobile.value ? 0 : c.value.hide_list ? 0 : 230))
const shut = computed(() => new Set((c.value.collapsed ?? []) as string[]))
const items = computed<Item[]>(() => {
  const o: Item[] = [], w = db.writable.value
  // 收起左侧列表（或在手机上）时没有展开按钮，直接全部列出
  const push = (rows: Page[], pre = '', g?: Group) => { if (LW.value) walk(rows, (x) => o.push({ k: 'row', key: pre + x.row.id, g, ...x })); else for (const row of rows) o.push({ k: 'row', key: pre + row.id, row, g }) }
  if (db.groups.value) for (const g of db.groups.value) { o.push({ k: 'group', key: 'g' + g.key, g }); if (!shut.value.has(g.key)) { push(g.rows, g.key, g); if (w) o.push({ k: 'new', key: 'n' + g.key, g }) } } else { push(db.rows.value); if (w) o.push({ k: 'new', key: 'new' }) }
  return o
})
const RH = 38, body = ref<HTMLElement | null>(null), rows = ref<HTMLElement | null>(null), head = ref<HTMLElement | null>(null), left = ref(0), view = ref(1000)
const v = useVirtual({ count: () => items.value.length, key: (i) => items.value[i]!.key, size: () => RH, el: rows, scroller: () => scroller.value })
const toggle = (g: Group) => db.set({ collapsed: shut.value.has(g.key) ? [...shut.value].filter((x) => x !== g.key) : [...shut.value, g.key] }, t('折叠分组'))
function sync() { const b = body.value!; left.value = b.scrollLeft; view.value = b.clientWidth; if (head.value) head.value.scrollLeft = b.scrollLeft; if (b.scrollLeft < 200) { more.value = [more.value[0]! + pad.value, more.value[1]!]; void nextTick(() => { b.scrollLeft += pad.value * px.value }) } else if (b.scrollLeft + b.clientWidth > width.value - 200) more.value = [more.value[0]!, more.value[1]! + pad.value] }
const center = (d: Date, smooth = false) => body.value?.scrollTo({ left: xOf(d) - (view.value - LW.value) * 0.3, behavior: smooth ? 'smooth' : 'auto' })
onMounted(() => { view.value = body.value?.clientWidth ?? 1000; void nextTick(() => center(now)) })
/** 切换缩放时保持画面中央的日期不动 */
watch(px, (_, old) => { const mid = addDays(from.value, 0), day = (left.value + (view.value - LW.value) / 2) / old; void mid; const d = addDays(prevFrom, Math.round(day)); void nextTick(() => { if (body.value) body.value.scrollLeft = xOf(d) - (view.value - LW.value) / 2 }) })
let prevFrom = from.value
watch(from, (n) => { void nextTick(() => { prevFrom = n }) })
const step = (n: number) => body.value?.scrollBy({ left: n * (view.value - LW.value) * 0.7, behavior: 'smooth' })

// ── 刻度 ─────────────────────────────────────────────────
const vis = computed(() => { const a = addDays(from.value, Math.max(0, Math.floor(left.value / px.value) - 40)), b = addDays(from.value, Math.min(total.value, Math.ceil((left.value + view.value) / px.value) + 40)); return [a, b] as const })
const major = computed(() => { const o: { x: number; w: number; label: string; key: string }[] = [], y = zoom.value === 'quarter' || zoom.value === 'year'; for (let d = y ? new Date(vis.value[0].getFullYear(), 0, 1) : new Date(vis.value[0].getFullYear(), vis.value[0].getMonth(), 1); d <= vis.value[1]; d = addMonths(d, y ? 12 : 1)) { const e = addMonths(d, y ? 12 : 1); o.push({ x: xOf(d), w: diffDays(d, e) * px.value, label: y ? String(d.getFullYear()) : fmt(d, { year: 'numeric', month: 'long' }), key: ymd(d) }) } return o })
const minor = computed(() => {
  const o: { x: number; w: number; label: string; key: string; we?: boolean; now?: boolean }[] = [], z = zoom.value
  if (z === 'day' || z === 'week') for (let d = vis.value[0]; d <= vis.value[1]; d = addDays(d, 1)) o.push({ x: xOf(d), w: px.value, label: z === 'day' ? fmt(d, { day: 'numeric', weekday: 'short' }) : String(d.getDate()), key: ymd(d), we: d.getDay() % 6 === 0, now: +d === +now })
  else if (z === 'month') for (let d = startOfWeek(vis.value[0], prefs.weekStart); d <= vis.value[1]; d = addDays(d, 7)) o.push({ x: xOf(d), w: px.value * 7, label: String(d.getDate()), key: ymd(d) })
  else for (let d = new Date(vis.value[0].getFullYear(), vis.value[0].getMonth(), 1); d <= vis.value[1]; d = addMonths(d, 1)) o.push({ x: xOf(d), w: diffDays(d, addMonths(d, 1)) * px.value, label: z === 'year' ? String(d.getMonth() + 1) : fmt(d, { month: 'short' }), key: ymd(d) })
  return o
})

// ── 拖动 ─────────────────────────────────────────────────
const live = ref<{ id: string; a: number; b: number } | null>(null)
const dep = computed(() => { const p = db.d.props.get(c.value.depends_on ?? ''); return p?.type === 'relation' && !p.deleted_at ? p : undefined })
const linkable = computed(() => db.writable.value && !!dep.value && isEditable(dep.value))
/** 前面的条目 → 依赖它的条目。被筛选藏起来的也算，不然排期会断在看不见的地方 */
function chain() {
  const all = new Map<string, Span>(), next = new Map<string, string[]>()
  for (const r of viewRows(db.d, {})) {
    const s = spanOf(r, p1.value, p2.value)
    if (s) all.set(r.id, s)
    for (const a of (rawOf(r, dep.value!) ?? []) as string[]) { const l = next.get(a); if (l) l.push(r.id); else next.set(a, [r.id]) }
  }
  return { all, next }
}
/** 拖动开始时算一次依赖；拖动中据此预览哪些条目会跟着挪 */
const links = shallowRef<ReturnType<typeof chain> | null>(null)
const moved = computed<Map<string, Bar>>(() => {
  const l = live.value, s = l && (links.value?.all.get(l.id) ?? spans.value.get(l.id))
  if (!l || !s) return new Map()
  const to = { start: addDays(s.start, l.a), end: addDays(s.end, l.b) }
  return links.value ? follow(l.id, to, links.value.all, links.value.next, c.value.dep_shift ?? 'overlap', !!c.value.dep_workdays) : new Map([[l.id, to]])
})
function drop(s: Span) {
  const all = links.value?.all, edits = [...moved.value].flatMap(([id, b]) => { const x = id === s.row.id ? s : all!.get(id)!; return x === s || can(id, 'content') ? spanEdits(x, x.row, p1.value!, p2.value, b.start, b.end) : [] })
  const n = new Set(edits.map((x) => x.id)).size - 1
  setMany(edits, [], t('调整日期'))
  if (n > 0) toast(t('依赖它的 {n} 条也跟着调整了日期', { n }))
}
let suppress = false
function down(e: PointerEvent, s: Span, side: 'move' | 'a' | 'b') {
  if (e.button || !movable.value) return
  e.stopPropagation()
  const part = e.pointerType === 'touch' && geo(s).w < 48 ? 'move' : side  // 条太短时手指分不清两端和中间
  holdToDrag(e, () => drag(e, s, part))
}
/** 拖到边上时画面跟着滚 */
function nudge(m: PointerEvent) { const b = body.value!, r = b.getBoundingClientRect(); if (m.clientX > r.right - 30) b.scrollLeft += 12; else if (m.clientX < r.left + LW.value + 30) b.scrollLeft -= 12 }
function drag(e: PointerEvent, s: Span, side: 'move' | 'a' | 'b') {
  const x0 = e.clientX + body.value!.scrollLeft, len = diffDays(s.start, s.end)
  links.value = dep.value && c.value.dep_shift !== 'off' ? chain() : null
  const move = (m: PointerEvent) => { const n = Math.round((m.clientX + body.value!.scrollLeft - x0) / px.value); if (!live.value && Math.abs(m.clientX + body.value!.scrollLeft - x0) < 4) return; live.value = { id: s.row.id, a: side === 'b' ? 0 : side === 'a' ? Math.min(n, len) : n, b: side === 'a' ? 0 : side === 'b' ? Math.max(n, -len) : n }; nudge(m) }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); const l = live.value; if (l) { suppress = true; setTimeout(() => { suppress = false }, 50); if (l.a || l.b) drop(s) } live.value = null; links.value = null }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
  addEventListener('pointercancel', up)
}
const geo = (s: Span) => { const b = moved.value.get(s.row.id) ?? s; return { x: xOf(b.start), w: Math.max(6, (diffDays(b.start, b.end) + 1) * px.value) } }
// ── 拉线建依赖 ───────────────────────────────────────────
const wire = ref<{ id: string; x: number; y: number; over: string } | null>(null)
function pull(e: PointerEvent, id: string) {
  if (e.button) return
  e.stopPropagation(); e.preventDefault()
  const hit = (m: PointerEvent) => { const el = document.elementFromPoint(m.clientX, m.clientY)?.closest<HTMLElement>('.ev[data-id]'); return el && rows.value!.contains(el) && el.dataset.id !== id ? el.dataset.id! : '' }
  const move = (m: PointerEvent) => { nudge(m); const r = rows.value!.getBoundingClientRect(); wire.value = { id, x: m.clientX - r.left - LW.value, y: m.clientY - r.top, over: hit(m) } }
  const done = (m?: PointerEvent) => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', cancel); removeEventListener('keydown', esc)
    suppress = true; setTimeout(() => { suppress = false }, 50)
    const to = m && wire.value ? hit(m) : ''
    wire.value = null
    if (to) connect(id, to)
  }
  const up = (m: PointerEvent) => done(m), cancel = () => done(), esc = (k: KeyboardEvent) => { if (k.key === 'Escape') done() }
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', cancel); addEventListener('keydown', esc)
}
/** to 要等 from 完成 */
function connect(from: string, to: string) {
  const { next } = chain(), seen = new Set([to]), todo = [to], row = db.rows.value.find((r) => r.id === to)!, old = (rawOf(row, dep.value!) ?? []) as string[]
  if (old.includes(from)) return
  while (todo.length) for (const n of next.get(todo.pop()!) ?? []) if (!seen.has(n)) { seen.add(n); todo.push(n) }
  if (seen.has(from)) { toast(t('这样会绕成一圈：前面的条目反过来依赖后面的'), { kind: 'error' }); return }
  setMany([{ id: to, p: dep.value!, v: dep.value!.config.limit === 1 ? [from] : [...old, from] }], [], t('添加依赖'))
}
const unlink = (from: string, to: string) => { const row = db.rows.value.find((r) => r.id === to)!; setMany([{ id: to, p: dep.value!, v: ((rawOf(row, dep.value!) ?? []) as string[]).filter((x) => x !== from) }], [], t('移除依赖')) }
const wirePath = computed(() => { const w = wire.value, i = w ? items.value.findIndex((x) => x.row?.id === w.id) : -1; if (!w || i < 0) return ''; const g = geo(spans.value.get(w.id)!); return `M${g.x + g.w},${i * RH + RH / 2}L${w.x},${w.y}` })
const dayAt = (e: MouseEvent) => addDays(from.value, Math.floor((e.clientX - rows.value!.getBoundingClientRect().left - LW.value) / px.value))
const span0 = computed(() => ({ day: 0, week: 2, month: 6, quarter: 20, year: 45 })[zoom.value]), ghost = ref<{ key: string; x: number } | null>(null)
function schedule(e: MouseEvent, x: Item) { if (!movable.value || (x.row && spans.value.has(x.row.id))) return; const d = dayAt(e), end = addDays(d, span0.value); ghost.value = null; if (x.row) writeSpan(db, null, x.row, p1.value!, p2.value, d, end); else db.create({ group: x.g, values: { [p1.value!.id]: { start: ymd(d), ...(!p2.value && end > d ? { end: ymd(end) } : {}) }, ...(p2.value ? { [p2.value.id]: { start: ymd(end) } } : {}) }, open: true }) }
const extra = computed(() => db.shown.value.filter((p) => p.type !== 'title')), has = (r: Page) => extra.value.filter((p) => p.type === 'checkbox' || !isEmpty(safeValue(r, p)))
const arrows = computed(() => {
  if (!dep.value) return []
  const at = new Map<string, number>()
  items.value.forEach((x, i) => { if (x.row && !at.has(x.row.id)) at.set(x.row.id, i) })
  const [lo, hi] = v.range.value, out: { d: string; bad: boolean; key: string; from: string; to: string }[] = []
  for (const [id, i] of at) for (const pre of (rawOf(items.value[i]!.row!, dep.value) ?? []) as string[]) {
    const j = at.get(pre), a = spans.value.get(pre), b = spans.value.get(id)
    if (j === undefined || !a || !b || (Math.max(i, j) < lo || Math.min(i, j) > hi)) continue
    const g = geo(a), h = geo(b), x1 = g.x + g.w, y1 = j * RH + RH / 2, x2 = h.x, y2 = i * RH + RH / 2, dir = y2 > y1 ? 1 : -1
    out.push({ key: pre + id, from: pre, to: id, bad: (moved.value.get(id) ?? b).start <= (moved.value.get(pre) ?? a).end, d: x2 > x1 + 16 ? `M${x1},${y1}H${x1 + 6}q4,0 4,${4 * dir}V${y2 - 4 * dir}q0,${4 * dir} 4,${4 * dir}H${x2 - 1}` : `M${x1},${y1}H${x1 + 6}q4,0 4,${4 * dir}V${(y1 + y2) / 2 - 4 * dir}q0,${4 * dir} -4,${4 * dir}H${x2 - 10}q-4,0 -4,${4 * dir}V${y2 - 4 * dir}q0,${4 * dir} 4,${4 * dir}H${x2 - 1}` })
  }
  return out
})
const jump = (s: Span) => center(s.start, true)
defineExpose({ insertRow: () => db.create({ values: p1.value?.type === 'date' ? { [p1.value.id]: { start: ymd(now), ...(!p2.value ? { end: ymd(addDays(now, span0.value)) } : {}) } } : {}, open: true }) })
</script>

<template>
  <div class="tl" :class="{ inline: !db.full }">
    <div v-if="!p1" class="empty"><span>{{ t('在视图设置里选择日期属性，即可显示时间线。') }}</span></div>
    <template v-else>
      <div class="bar"><button v-if="!isMobile" v-tip="LW ? t('收起列表') : t('展开列表')" class="icon-btn" @click="db.set({ hide_list: LW ? true : undefined })"><component :is="LW ? PanelLeftClose : PanelLeftOpen" :size="16" /></button><b>{{ fmt(addDays(from, Math.round((left + (view - LW) / 3) / px)), { year: 'numeric', month: 'long' }) }}</b><span class="grow" /><select class="input sm z" :aria-label="t('缩放')" :value="zoom" @change="db.set({ zoom: ($event.target as HTMLSelectElement).value as any })"><option value="day">{{ t('天') }}</option><option value="week">{{ t('周') }}</option><option value="month">{{ t('月') }}</option><option value="quarter">{{ t('季度') }}</option><option value="year">{{ t('年') }}</option></select><button class="icon-btn" :aria-label="t('往前')" @click="step(-1)"><ChevronLeft :size="17" /></button><button class="btn sm ghost" @click="center(now, true)">{{ t('今天') }}</button><button class="icon-btn" :aria-label="t('往后')" @click="step(1)"><ChevronRight :size="17" /></button></div>
      <div ref="head" class="head"><div :style="{ width: width + LW + 'px', paddingLeft: LW + 'px' }"><div class="mj"><span v-for="m in major" :key="m.key" :style="{ left: m.x + 'px', width: m.w + 'px' }"><em :style="{ left: LW + 8 + 'px' }">{{ m.label }}</em></span></div><div class="mn"><span v-for="m in minor" :key="m.key" :class="{ now: m.now, we: m.we }" :style="{ left: m.x + 'px', width: m.w + 'px' }"><b v-if="m.now">{{ m.label }}</b><template v-else>{{ m.label }}</template></span></div><div v-if="LW" class="corner" :style="{ width: LW + 'px', marginLeft: -LW + 'px' }">{{ db.title.value?.name }}</div></div></div>
      <div ref="body" class="body" @scroll.passive="sync">
        <div ref="rows" class="rows" :style="{ width: width + LW + 'px', height: v.total.value + 'px' }">
          <div class="cols"><i v-for="m in minor" :key="m.key" :class="{ we: m.we }" :style="{ left: m.x + LW + 'px', width: m.w + 'px' }" /></div>
          <i class="nowline" :style="{ left: xOf(now) + LW + px / 2 + 'px' }" />
          <svg v-if="arrows.length || wire" class="deps" :width="width" :height="v.total.value" :style="{ left: LW + 'px' }"><defs><marker id="tl-ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0L8,4L0,8z" fill="var(--fg-3)" /></marker></defs><g v-for="a in arrows" :key="a.key" class="dp"><path v-if="linkable" class="hit" :d="a.d" @click="openMenu($event, [{ icon: Unlink, label: t('移除这条依赖'), danger: true, run: () => unlink(a.from, a.to) }])" /><path :d="a.d" :class="{ bad: a.bad }" marker-end="url(#tl-ar)" /></g><path v-if="wire" class="wire" :d="wirePath" marker-end="url(#tl-ar)" /></svg>
          <div v-for="(x, i) in items.slice(v.range.value[0], v.range.value[1])" :key="x.key" class="r" :class="x.k" :style="{ top: (v.range.value[0] + i) * RH + 'px' }" @pointermove="movable && x.k !== 'group' && !(x.row && spans.has(x.row.id)) ? (ghost = { key: x.key, x: Math.floor(($event.clientX - rows!.getBoundingClientRect().left - LW) / px) * px }) : (ghost = null)" @pointerleave="ghost = null" @click.self="schedule($event, x)">
            <template v-if="x.k === 'group'"><div class="gl"><button class="icon-btn sm" :aria-label="t('折叠')" @click="toggle(x.g!)"><component :is="shut.has(x.g!.key) ? ChevronRight : ChevronDown" :size="16" /></button><GroupLabel :group="x.g!" /><span class="dimmer num">{{ x.g!.rows.length }}</span></div></template>
            <template v-else>
              <div v-if="LW" class="nm" :style="{ width: LW + 'px' }"><button v-if="x.row && sub" class="tw" :class="{ open: x.open, off: !x.kids }" :style="{ marginLeft: 4 + Math.min(x.depth!, 6) * 14 + 'px' }" :aria-label="t('展开子项')" :aria-expanded="x.kids ? x.open : undefined" @click="expand(x.row.id)"><ChevronRight :size="14" /></button><button v-if="x.row" class="ti" @click="db.open(x.row.id, $event)"><PageIcon :icon="x.row.icon" :size="16" /><span class="ellipsis">{{ pageTitle(x.row) }}</span></button><button v-else class="ti dimmer" @click="db.create({ group: x.g, open: true })"><Plus :size="15" />{{ t('新建') }}</button><button v-if="x.row && spans.has(x.row.id)" class="icon-btn sm go" :aria-label="t('跳到时间条')" @click="jump(spans.get(x.row.id)!)"><ChevronRight :size="14" /></button></div>
              <button v-if="!LW && x.row && !spans.has(x.row.id)" class="un" @click="db.open(x.row.id, $event)"><span class="ellipsis">{{ pageTitle(x.row) }}</span><small>{{ t('没有日期') }}</small></button>
              <button v-if="!LW && x.k === 'new'" class="un" @click="db.create({ group: x.g, open: true })"><Plus :size="15" />{{ t('新建') }}</button>
              <div v-if="x.row && spans.has(x.row.id)" class="ev" :data-id="x.row.id" :class="{ done: isDone(x.row, status), live: live?.id === x.row.id, over: wire?.over === x.row.id }" :style="{ '--bg-raise': db.tint(x.row)?.row ? `var(--b-${db.tint(x.row)!.row})` : undefined, left: geo(spans.get(x.row.id)!).x + LW + 'px', width: geo(spans.get(x.row.id)!).w - 2 + 'px' }" tabindex="0" @pointerdown="down($event, spans.get(x.row.id)!, 'move')" @click="!suppress && db.open(x.row.id, $event)" @keydown.enter="db.open(x.row.id)" @contextmenu="openMenu($event, () => rowMenu(db, x.row!, { reveal }), { width: 236 })"><i v-if="movable" class="ha" @pointerdown="down($event, spans.get(x.row.id)!, 'a')" /><span class="tx"><PageIcon v-if="x.row.icon && LW === 0" :icon="x.row.icon" :size="15" /><b>{{ pageTitle(x.row) }}</b><Cell v-for="q in has(x.row)" :key="q.id" :row="x.row" :prop="q" /></span><i v-if="movable" class="hb" @pointerdown="down($event, spans.get(x.row.id)!, 'b')" /><i v-if="linkable" v-tip="t('拖到另一条上：它要等这一条完成')" class="hl" @pointerdown="pull($event, x.row.id)" @click.stop /></div>
              <div v-else-if="ghost?.key === x.key" class="slot" :style="{ left: ghost.x + LW + 'px', width: (span0 + 1) * px + 'px' }"><Plus :size="14" /></div>
            </template>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.tl { font: 14px/1.5 var(--font); padding: 4px 0 40px 56px; position: sticky; left: 0; width: 100cqi; }
.tl.inline { padding: 4px 0 8px; position: static; width: auto; }
.bar { display: flex; align-items: center; gap: 3px; height: 40px; padding-right: 20px; } .bar b { font-weight: 600; font-size: 15px; padding-left: 4px; } .z { width: 76px; }
.head { position: sticky; top: 0; z-index: 6; overflow: hidden; background: var(--bg); border-block: 1px solid var(--line); } .head > div { position: relative; }
.mj, .mn { position: relative; height: 25px; } .mj span, .mn span { position: absolute; top: 0; height: 25px; line-height: 25px; white-space: nowrap; font-size: 12px; } .mj span { border-left: 1px solid var(--line); color: var(--fg-2); font-weight: 550; margin-left: -1px; } .mj em { position: sticky; font-style: normal; padding-left: 8px; } .mn span { text-align: center; color: var(--fg-3); } .mn b { background: var(--danger); color: #fff; padding: 2px 6px; border-radius: 9px; font-weight: 600; }
.corner { position: sticky; left: 0; margin-top: -50px; height: 50px; display: flex; align-items: flex-end; padding: 0 0 5px 8px; background: var(--bg); border-right: 1px solid var(--line-2); font-size: 13px; color: var(--fg-3); z-index: 2; }
.body { overflow-x: auto; overflow-y: hidden; border-bottom: 1px solid var(--line); }
.rows { position: relative; }
.cols i { position: absolute; top: 0; bottom: 0; border-left: 1px solid var(--line); opacity: .7; } .cols .we { background: var(--bg-soft); }
.nowline { position: absolute; top: 0; bottom: 0; width: 1.5px; background: var(--danger); z-index: 1; }
.deps { position: absolute; top: 0; z-index: 2; pointer-events: none; overflow: visible; } .deps path[d^=M] { fill: none; stroke: var(--fg-3); stroke-width: 1.4; } .deps .bad { stroke: var(--danger) !important; } .deps .hit { stroke: transparent; stroke-width: 12; pointer-events: stroke; cursor: pointer; } .dp:hover path:not(.hit) { stroke-width: 2.4; } .deps .wire { stroke: var(--accent); stroke-width: 1.8; stroke-dasharray: 4 3; } marker path { fill: var(--fg-3) !important; stroke: none !important; }
.r { position: absolute; left: 0; right: 0; height: 38px; } .r.row:hover, .r.new:hover { background: var(--bg-hover); }
.nm { position: sticky; left: 0; z-index: 4; height: 38px; display: inline-flex; align-items: center; background: var(--bg); border-right: 1px solid var(--line-2); border-bottom: 1px solid var(--line); } .ti { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; height: 100%; padding: 0 8px; } .ti:hover { background: var(--bg-hover); } .go { opacity: 0; } .nm:hover .go { opacity: 1; }
.tw { flex: none; width: 20px; height: 20px; display: grid; place-items: center; border-radius: 4px; color: var(--fg-3); } .tw:hover { background: var(--bg-hover); } .tw.off { visibility: hidden; } .tw svg { transition: rotate .12s; } .tw.open svg { rotate: 90deg; } .tw + .ti { padding-left: 4px; }
.gl { position: sticky; left: 0; display: inline-flex; align-items: center; gap: 7px; height: 38px; z-index: 4; padding-left: 2px; }
.ev { position: absolute; top: 5px; height: 28px; border-radius: 6px; background: var(--bg-raise); box-shadow: 0 0 0 1px var(--line-2), var(--shadow-1); cursor: grab; z-index: 3; user-select: none; -webkit-touch-callout: none; } .ev::before { content: ""; position: absolute; inset: 0 auto 0 0; width: 3px; background: var(--accent); border-radius: 6px 0 0 6px; } .ev:hover { box-shadow: 0 0 0 1.5px var(--accent); } .live { cursor: grabbing; box-shadow: 0 0 0 2px var(--accent), var(--shadow-2) !important; } .done b { color: var(--fg-3); text-decoration: line-through; text-decoration-color: var(--fg-4); }
.tx { position: absolute; left: 0; display: flex; align-items: center; gap: 8px; height: 28px; padding: 0 10px; white-space: nowrap; font-size: 13px; } .tx b { font-weight: 550; } .tx :deep(.c) { width: auto; max-width: 160px; color: var(--fg-2); }
.ha, .hb { position: absolute; top: 0; bottom: 0; width: 9px; cursor: ew-resize; z-index: 1; } .ha { left: -3px; } .hb { right: -3px; } .hl { position: absolute; top: 9px; right: -15px; width: 10px; height: 10px; border-radius: 50%; background: var(--bg); border: 2px solid var(--accent); opacity: 0; cursor: crosshair; } .hl::after { content: ""; position: absolute; inset: -9px -8px -9px -5px; } .ev:hover .hl { opacity: 1; } .over { box-shadow: 0 0 0 2px var(--accent) !important; }
.un { position: sticky; left: 0; z-index: 4; display: inline-flex; align-items: center; gap: 8px; max-width: 80%; height: 38px; padding: 0 8px; color: var(--fg-2); font-size: 14px; } .un small { flex: none; color: var(--fg-3); }
.slot { position: absolute; top: 5px; height: 28px; border-radius: 6px; border: 1.5px dashed var(--line-2); display: grid; place-items: center; color: var(--fg-3); pointer-events: none; }
@media (max-width: 760px) { .tl { padding-left: 8px; } }
@media (hover: none) { .hl { display: none; } .tw { position: relative; } .tw::after { content: ""; position: absolute; inset: -9px -7px; } }
</style>
