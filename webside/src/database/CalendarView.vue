<script setup lang="ts">
/** 日历：跨天条、拖动改期、拖边改时长、划选新建、待安排列表。 */
import { CalendarX2, ChevronDown, ChevronLeft, ChevronRight, Plus } from '@lucide/vue'
import { computed, ref } from 'vue'
import { itemTimes, midnight, shows, timesValue, weekBars, type Bar as WeekBar, type CalItem } from '@/lib/calendar'
import { addDays, addMonths, diffDays, fmt, startOfWeek, today, ymd, type DateValue } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { dragPages, draggedPages, endDrag } from '@/layout/drag'
import { rec } from '@/store/records'
import { asRow } from '@/store/sources'
import { commit } from '@/store/tx'
import { isMobile, openMenu, prefs } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'
import TimeGrid from '@/ui/TimeGrid.vue'
import Cell from './Cell.vue'
import { useDb } from './ctx'
import { isDone, safeValue } from './engine'
import { isEmpty } from './formula/run'
import { isEditable, rawOf } from './values'
import { rowMenu } from './rowMenu'
import { spanOf, writeSpan, type Span } from './span'

defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config
const prop = computed(() => (c.value.date ? db.d.props.get(c.value.date) : db.props.value.find((p) => p.type === 'date')))
const movable = computed(() => db.writable.value && prop.value?.type === 'date' && isEditable(prop.value))
const mode = computed<'month' | 'week' | 'time'>(() => c.value.cal_mode ?? 'month'), cursor = ref(new Date())
const status = computed(() => db.props.value.find((p) => p.type === 'status'))
const weeks = computed(() => {
  const first = mode.value !== 'month' ? startOfWeek(cursor.value, prefs.weekStart) : startOfWeek(new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1), prefs.weekStart)
  const last = mode.value !== 'month' ? first : new Date(cursor.value.getFullYear(), cursor.value.getMonth() + 1, 0)
  const out: Date[][] = []
  for (let d = first; d <= last || !out.length; d = addDays(d, 7)) out.push(Array.from({ length: 7 }, (_, i) => addDays(d, i)).filter((x) => !c.value.hide_weekends || x.getDay() % 6))
  // 只看工作日时，月初或月末可能剩下一整行都是别的月份
  return mode.value !== 'month' ? out : out.filter((w) => w.some((d) => d.getMonth() === cursor.value.getMonth()))
})
const cols = computed(() => weeks.value[0]!.length), pct = (n: number) => (n / cols.value) * 100
const names = computed(() => weeks.value[0]!.map((d) => fmt(d, { weekday: 'short' })))
const spans = computed(() => db.rows.value.map((r) => spanOf(r, prop.value)).filter((s): s is Span => !!s)), unscheduled = computed(() => db.rows.value.filter((r) => !spanOf(r, prop.value)))
const MAX = computed(() => (mode.value === 'week' ? 99 : isMobile.value ? 3 : 4))
type Bar = WeekBar<Span>
const layout = computed(() => weeks.value.map((w) => weekBars(w, spans.value, MAX.value)))
const lost = computed(() => (c.value.hide_weekends ? spans.value.filter((s) => { const a = weeks.value[0]![0]!, b = weeks.value.at(-1)!.at(-1)!; return s.end >= a && s.start <= addDays(b, 2) && !weeks.value.some((w) => shows(w, s)) }).length : 0))
const LH = computed(() => (mode.value === 'week' ? 24 + db.shown.value.length * 0 : isMobile.value ? 20 : 25))
const extra = computed(() => db.shown.value.filter((p) => p.type !== 'title').slice(0, 2))
const go = (n: number) => { cursor.value = mode.value !== 'month' ? addDays(cursor.value, n * 7) : addMonths(new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1), n) }

// ── 拖动与新建 ───────────────────────────────────────────
const grab = ref(0), overDay = ref(''), sel = ref<[string, string] | null>(null), stretch = ref<{ id: string; end: Date } | null>(null)
function start(e: DragEvent, b: Bar) { const r = (e.currentTarget as Element).getBoundingClientRect(); grab.value = diffDays(b.s.start, dayOfBar(b, Math.min(b.len - 1, Math.floor(((e.clientX - r.left) / r.width) * b.len)))); dragPages([b.s.row.id], e) }
const weekOf = (b: Bar) => weeks.value[layout.value.findIndex((l) => l.bars.includes(b))]!, dayOfBar = (b: Bar, n = 0) => weekOf(b)[b.col + n]!
/** 拖右边时的临时长度（格数） */
const lenOf = (b: Bar) => (stretch.value?.id === b.s.row.id ? Math.max(1, weekOf(b).findLastIndex((d) => diffDays(d, stretch.value!.end) >= 0) - b.col + 1) : b.len)
function drop(d: Date) {
  const ids = [...draggedPages.value]
  overDay.value = ''
  endDrag()
  for (const id of ids) {
    const raw = rec.get(id), r = raw && asRow(raw, db.id)
    if (r?.db_id !== db.id) { if (id !== db.id) void commit([{ op: 'page.move', id, db_id: db.id }, { op: 'page.props', id, via: db.id, set: { [prop.value!.id]: { start: ymd(d) } } }], { label: t('移入日历') }); continue }
    const s = spanOf(r, prop.value), from = s ? addDays(d, -grab.value) : d
    writeSpan(db, s, r, prop.value!, undefined, from, s ? addDays(from, diffDays(s.start, s.end)) : from)
  }
  grab.value = 0
}
const dayAt = (e: PointerEvent) => (document.elementsFromPoint(e.clientX, e.clientY).find((x) => x instanceof HTMLElement && x.dataset.day) as HTMLElement | undefined)?.dataset.day
const toDate = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(y!, m! - 1, d) }
function resize(e: PointerEvent, s: Span) {
  e.preventDefault(); e.stopPropagation()
  const move = (m: PointerEvent) => { const d = dayAt(m); if (d) stretch.value = { id: s.row.id, end: toDate(d) < s.start ? s.start : toDate(d) } }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); const x = stretch.value; stretch.value = null; if (x) writeSpan(db, s, s.row, prop.value!, undefined, s.start, x.end) }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
let mouse = false  // 以按下时为准，见 TableView 的同名变量
/** 触屏没有悬停和双击：点一天就列出当天的条目，可以接着新建 */
function tap(e: MouseEvent, d: Date) { if (!mouse && !(e.target as Element).closest('button')) listAt.value = { el: e.currentTarget as Element, day: d } }
function down(e: PointerEvent, d: Date) {
  mouse = e.pointerType === 'mouse'
  if (e.button || e.pointerType !== 'mouse' || !movable.value || (e.target as Element).closest('button')) return
  const a = ymd(d)
  let b = a
  const move = (m: PointerEvent) => { const x = dayAt(m); if (x) { b = x; sel.value = a === b ? null : a < b ? [a, b] : [b, a] } }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); const s = sel.value; sel.value = null; if (s) create(toDate(s[0]), toDate(s[1])) }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
const create = (d: Date, end?: Date) => db.create({ values: prop.value?.type === 'date' ? { [prop.value.id]: { start: ymd(d), ...(end && end > d ? { end: ymd(end) } : {}) } } : {}, open: true })
const listAt = ref<{ el: Element; day: Date } | null>(null), poolAt = ref<Element | null>(null)
const onDay = (d: Date) => spans.value.filter((s) => s.start <= d && s.end >= midnight(d)).map((s) => s.row)
const has = (r: Page) => extra.value.filter((p) => !isEmpty(safeValue(r, p)))
// ── 按小时看 ─────────────────────────────────────────────
const timed = computed<CalItem[]>(() => (mode.value !== 'time' ? [] : spans.value.map((s) => {
  const x = safeValue(s.row, prop.value!) as { start: Date; end?: Date; time: boolean }, tint = db.tint(s.row)?.row
  return { key: s.row.id, title: pageTitle(s.row), icon: s.row.icon, color: tint ?? 'blue', ...(s.raw ? itemTimes(s.raw) : { start: x.time ? x.start : s.start, end: x.time ? x.end ?? x.start : s.end, allDay: !x.time }), movable: movable.value, done: isDone(s.row, status.value) }
})))
function retime(x: CalItem, start: Date, end: Date | null, allDay: boolean) { const r = rec.get(x.key), old = r && (rawOf(r, prop.value!) as DateValue | undefined); void commit({ op: 'page.props', id: x.key, via: db.id, set: { [prop.value!.id]: timesValue(old, start, end, allDay) } }, { label: t('调整日期') }) }
const createAt = (start: Date, end: Date | null, allDay: boolean) => db.create({ values: { [prop.value!.id]: timesValue(undefined, start, end, allDay) }, open: true })
const MODES = () => [['month', t('月')], ['week', t('周')], ['time', t('周（按小时）')]] as const
const pickMode = (e: MouseEvent) => openMenu(e, () => MODES().map(([m, label]) => ({ label, checked: mode.value === m, run: () => db.set({ cal_mode: m === 'month' ? undefined : m }) })))
defineExpose({ insertRow: () => create(new Date()) })
</script>

<template>
  <div class="cal" :class="{ inline: !db.full }" :style="{ '--n': cols }">
    <div v-if="!prop" class="empty"><span>{{ t('在视图设置里选择日期属性，即可显示日历。') }}</span></div>
    <template v-else>
      <div class="bar"><b>{{ fmt(cursor, { year: 'numeric', month: 'long' }) }}</b><span class="grow" /><button v-if="lost" v-tip="t('点击显示周末')" class="btn sm ghost" @click="db.set({ hide_weekends: undefined })">{{ t('周末还有 {n} 项', { n: lost }) }}</button><button v-if="unscheduled.length" class="btn sm ghost" @click="poolAt = $event.currentTarget as Element"><CalendarX2 :size="14" />{{ t('待安排 {n}', { n: unscheduled.length }) }}</button><button class="btn sm ghost" aria-haspopup="menu" @click="pickMode">{{ MODES().find((m) => m[0] === mode)![1] }}<ChevronDown :size="13" /></button><button class="icon-btn" :aria-label="t('上一页')" @click="go(-1)"><ChevronLeft :size="17" /></button><button class="btn sm ghost" @click="cursor = new Date()">{{ t('今天') }}</button><button class="icon-btn" :aria-label="t('下一页')" @click="go(1)"><ChevronRight :size="17" /></button></div>
      <TimeGrid v-if="mode === 'time'" :key="ymd(weeks[0]![0]!)" :days="weeks[0]!" :items="timed" :writable="movable" @open="(x, e) => db.open(x.key, 'button' in e ? e : undefined)" @menu="(x, e) => openMenu(e, () => rowMenu(db, asRow(rec.get(x.key)!, db.id)), { width: 236 })" @change="retime" @create="createAt" />
      <template v-else><div class="names"><span v-for="(n, i) in names" :key="i">{{ n }}</span></div>
      <div class="grid" :class="mode">
        <div v-for="(w, wi) in weeks" :key="ymd(w[0]!)" class="week" :style="{ minHeight: Math.max(mode === 'week' ? 420 : isMobile ? 78 : 112, 32 + layout[wi]!.rows * LH + (layout[wi]!.more.some(Boolean) ? 22 : 8)) + 'px' }">
          <div v-for="d in w" :key="ymd(d)" class="day" :data-day="ymd(d)" :class="{ out: mode === 'month' && d.getMonth() !== cursor.getMonth(), over: overDay === ymd(d), sel: sel && ymd(d) >= sel[0] && ymd(d) <= sel[1], we: d.getDay() % 6 === 0 }" @pointerdown="down($event, d)" @click="tap($event, d)" @dblclick.self="movable && mouse && create(d)" @dragover="movable && draggedPages.length && ($event.preventDefault(), overDay = ymd(d))" @dragleave="overDay = ''" @drop.prevent="drop(d)">
            <button v-if="movable" class="plus" :aria-label="t('新建')" @click="create(d)"><Plus :size="14" /></button><span class="n num" :class="{ today: ymd(d) === today() }">{{ d.getDate() === 1 && !isMobile ? fmt(d, { month: 'short', day: 'numeric' }) : d.getDate() }}</span>
          </div>
          <div v-for="b in layout[wi]!.bars" :key="b.s.row.id" class="ev" :class="{ head: b.head, tail: b.tail, done: isDone(b.s.row, status), drag: draggedPages.includes(b.s.row.id) }" :style="{ '--bg-raise': db.tint(b.s.row)?.row ? `var(--b-${db.tint(b.s.row)!.row})` : undefined, left: `calc(${pct(b.col)}% + ${b.head ? 4 : 0}px)`, width: `calc(${pct(lenOf(b))}% - ${(b.head ? 4 : 0) + (b.tail ? 4 : 0)}px)`, top: 30 + b.lane * LH + 'px', height: LH - 3 + 'px' }" tabindex="0" :draggable="movable" @click="db.open(b.s.row.id, $event)" @keydown.enter="db.open(b.s.row.id)" @contextmenu="openMenu($event, () => rowMenu(db, b.s.row), { width: 236 })" @dragstart="start($event, b)">
            <PageIcon v-if="b.s.row.icon && !isMobile" :icon="b.s.row.icon" :size="14" /><small v-if="b.s.time && b.head" class="num">{{ b.s.time }}</small><span class="ellipsis">{{ pageTitle(b.s.row) }}</span><span v-if="b.len > 1 || mode === 'week'" class="xp"><Cell v-for="p in has(b.s.row)" :key="p.id" :row="b.s.row" :prop="p" /></span><i v-if="movable && b.tail" class="rz" @pointerdown="resize($event, b.s)" @click.stop @dragstart.prevent.stop draggable="true" />
          </div>
          <template v-for="(n, i) in layout[wi]!.more" :key="'m' + i"><button v-if="n" class="mo" :style="{ left: `calc(${pct(i)}% + 6px)`, top: 30 + layout[wi]!.rows * LH + 'px' }" @click="listAt = { el: $event.currentTarget as Element, day: w[i]! }">{{ t('还有 {n} 项', { n }) }}</button></template>
        </div>
      </div></template>
    </template>
    <Popover v-if="listAt" :anchor="listAt.el" :width="260" @close="listAt = null"><div class="lh">{{ fmt(listAt.day, { month: 'long', day: 'numeric', weekday: 'long' }) }}</div><div class="ll scroll"><button v-for="r in onDay(listAt.day)" :key="r.id" @click="db.open(r.id, $event)"><PageIcon :icon="r.icon" :size="16" /><span class="ellipsis">{{ pageTitle(r) }}</span></button><button v-if="movable" class="nw" @click="create(listAt.day); listAt = null"><Plus :size="16" />{{ t('新建') }}</button></div></Popover>
    <Popover v-if="poolAt" :anchor="poolAt" :width="280" placement="bottom-end" @close="poolAt = null"><div class="lh">{{ t('没有日期的条目，拖到日历上即可安排') }}</div><div class="ll scroll"><button v-for="r in unscheduled.slice(0, 200)" :key="r.id" :draggable="movable" @dragstart="grab = 0; dragPages([r.id], $event)" @click="db.open(r.id, $event)"><PageIcon :icon="r.icon" :size="16" /><span class="ellipsis">{{ pageTitle(r) }}</span></button></div></Popover>
  </div>
</template>

<style scoped>
.cal { font: 14px/1.5 var(--font); padding: 4px 56px 60px; position: sticky; left: 0; width: 100cqi; }
.cal.inline { padding: 4px 0 12px; position: static; width: auto; }
.bar { display: flex; align-items: center; gap: 3px; height: 40px; } .bar b { font-size: 15px; font-weight: 600; }
.names { display: grid; grid-template-columns: repeat(var(--n), 1fr); color: var(--fg-3); font-size: 12px; } .names span { text-align: right; padding: 4px 9px; }
.grid { border: 1px solid var(--line); border-width: 1px 0 0 1px; border-radius: var(--r-2); overflow: hidden; }
.week { position: relative; display: grid; grid-template-columns: repeat(var(--n), 1fr); }
.day { border: 1px solid var(--line); border-width: 0 1px 1px 0; position: relative; min-width: 0; }
.we { background: color-mix(in srgb, var(--bg-soft) 55%, transparent); } .out .n { opacity: .4; }
.over, .sel { background: var(--accent-soft); }
.n { position: absolute; right: 5px; top: 4px; min-width: 23px; height: 23px; line-height: 23px; padding: 0 5px; text-align: center; font-size: 13px; color: var(--fg-2); border-radius: 12px; pointer-events: none; } .today { background: var(--danger); color: #fff; font-weight: 600; }
.plus { position: absolute; left: 5px; top: 4px; width: 22px; height: 22px; display: grid; place-items: center; border-radius: var(--r-1); color: var(--fg-3); opacity: 0; box-shadow: 0 0 0 1px var(--line-2); background: var(--bg-raise); } .day:hover .plus, .plus:focus-visible { opacity: 1; }
.ev { position: absolute; display: flex; align-items: center; gap: 5px; padding: 0 7px; background: var(--bg-raise); box-shadow: 0 0 0 1px var(--line-2), var(--shadow-1); font-size: 12.5px; font-weight: 500; cursor: pointer; overflow: hidden; user-select: none; z-index: 1; }
.ev::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--accent); opacity: 0; } .ev.head::before { opacity: 1; }
.ev.head { border-top-left-radius: 5px; border-bottom-left-radius: 5px; padding-left: 9px; } .ev.tail { border-top-right-radius: 5px; border-bottom-right-radius: 5px; }
.ev:hover { background: var(--bg-soft); z-index: 2; } .done { color: var(--fg-3); text-decoration: line-through; text-decoration-color: var(--fg-4); } .drag { opacity: .4; pointer-events: none; }
.ev small { color: var(--fg-3); font-weight: 400; } .xp { display: flex; gap: 6px; font-weight: 400; font-size: 12px; overflow: hidden; } .xp :deep(.tag) { height: 17px; line-height: 17px; font-size: 11.5px; }
.rz { position: absolute; right: 0; top: 0; bottom: 0; width: 7px; cursor: ew-resize; }
.mo { position: absolute; font-size: 12px; color: var(--fg-3); padding: 0 5px; border-radius: 4px; } .mo:hover { background: var(--bg-hover); color: var(--fg); }
.lh { padding: 10px 12px 6px; font-weight: 550; font-size: 13px; color: var(--fg-2); } .ll { padding: 0 5px 6px; max-height: 320px; } .ll button { display: flex; align-items: center; gap: 8px; width: 100%; height: 31px; padding: 0 8px; border-radius: var(--r-2); } .ll button:hover { background: var(--bg-hover); } .ll .nw { color: var(--fg-3); }
@media (max-width: 760px) { .cal { padding-inline: 6px; } .ev { font-size: 11px; padding: 0 3px !important; gap: 2px; } .plus { display: none; } .ll button { height: 40px; } }
@media (hover: none) { .rz { display: none; } .plus { display: none; } }
</style>
