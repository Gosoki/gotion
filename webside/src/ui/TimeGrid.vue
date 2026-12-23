<script setup lang="ts">
/** 按小时排的日历：周、三天、一天都用它。拖动改时间，拖下边改时长，空白处拖出一段就新建。 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { daySlots, onTop, timeText, weekBars, type CalItem } from '@/lib/calendar'
import { addDays, diffDays, fmt, hm, today, ymd } from '@/lib/dates'
import { t } from '@/lib/i18n'
import PageIcon from './PageIcon.vue'

const p = withDefaults(defineProps<{ days: Date[]; items: CalItem[]; writable?: boolean; fill?: boolean }>(), { writable: false, fill: false })
const emit = defineEmits<{ open: [x: CalItem, e: MouseEvent | KeyboardEvent]; menu: [x: CalItem, e: MouseEvent]; change: [x: CalItem, start: Date, end: Date | null, allDay: boolean]; create: [start: Date, end: Date | null, allDay: boolean, at: DOMRect]; day: [d: Date] }>()
type Slot = ReturnType<typeof daySlots>[number]
const H = 46, STEP = 15
const root = ref<HTMLElement | null>(null), body = ref<HTMLElement | null>(null), head = ref<HTMLElement | null>(null)
/** 拖动中的样子：先只改显示，松手才写 */
const ghost = ref<{ key: string; start: Date; end: Date; allDay: boolean } | null>(null), fresh = ref<{ day: string; from: number; to: number } | null>(null)
const shown = computed(() => (ghost.value ? p.items.map((x) => (x.key === ghost.value!.key ? { ...x, ...ghost.value! } : x)) : p.items))
const top = computed(() => weekBars(p.days, shown.value.filter(onTop), 99)), cols = computed(() => p.days.map((d) => daySlots(d, shown.value)))
const pct = (n: number) => (n / p.days.length) * 100, px = (min: number) => (min / 60) * H
const clock = ref(new Date()), tick = setInterval(() => { clock.value = new Date() }, 30_000)
onBeforeUnmount(() => clearInterval(tick))
onMounted(() => {
  // 打开时停在早上，或者当天第一件事、现在的前一点
  const first = Math.min(8 * 60, ...cols.value.flat().filter((s) => s.head).map((s) => s.from)), now = p.days.some((d) => ymd(d) === today()) ? clock.value.getHours() * 60 : first
  root.value!.scrollTop = px(Math.max(0, Math.min(first, Math.max(now - 120, 0)) - 20))
})

const isShort = (s: Slot) => s.to - s.from < 52
/** 位置不够时只写开始时间，再不够就不写（靠左边的刻度看） */
const label = (s: Slot) => { const tight = p.days.length > 1 ? Number(isShort(s)) + Number(s.width < 1) : 0; return tight > 1 ? '' : tight ? hm(s.item.start) : timeText(s.item) }
const at = (d: Date, min: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate(), 0, min)
/** 指针落在哪一天、第几分钟；在上面的全天区域时 min 是 null */
function under(e: PointerEvent): { day: Date; min: number | null } {
  const r = body.value!.getBoundingClientRect(), n = Math.max(0, Math.min(p.days.length - 1, Math.floor(((e.clientX - r.left) / r.width) * p.days.length)))
  return { day: p.days[n]!, min: e.clientY < head.value!.getBoundingClientRect().bottom ? null : Math.max(0, Math.min(1440, ((e.clientY - r.top) / H) * 60)) }
}
const snap = (m: number, s = STEP) => Math.round(m / s) * s
/** 拖到上下边缘时自动滚动 */
function edge(e: PointerEvent) { const r = root.value!.getBoundingClientRect(), y = head.value!.getBoundingClientRect().bottom; if (e.clientY > r.bottom - 30) root.value!.scrollTop += 12; else if (e.clientY > y && e.clientY < y + 24) root.value!.scrollTop -= 12 }
function track(move: (e: PointerEvent) => void, done: (ok: boolean) => void) {
  const stop = (ok: boolean) => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', off); removeEventListener('keydown', esc, true); done(ok) }
  const up = () => stop(true), off = () => stop(false), esc = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); stop(false) } }
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', off); addEventListener('keydown', esc, true)
}
let dragged = false
function grab(e: PointerEvent, x: CalItem, resize = false) {
  dragged = false
  if (e.button || e.pointerType !== 'mouse' || !x.movable) return
  e.preventDefault(); e.stopPropagation()
  const from = under(e), hasEnd = x.end > x.start, len = x.end.getTime() - x.start.getTime(), X = e.clientX, Y = e.clientY
  const off = from.min === null || x.allDay ? 0 : from.min - (x.start.getHours() * 60 + x.start.getMinutes()) - diffDays(from.day, x.start) * 1440
  track((m) => {
    if (!dragged && Math.hypot(m.clientX - X, m.clientY - Y) < 4) return
    dragged = true
    edge(m)
    const to = under(m)
    if (resize) { const end = at(to.day, snap(to.min ?? 0)); ghost.value = { key: x.key, start: x.start, end: end.getTime() - x.start.getTime() >= STEP * 60_000 ? end : new Date(x.start.getTime() + STEP * 60_000), allDay: false }; return }
    if (to.min === null && from.min === null && !x.allDay) { const n = diffDays(from.day, to.day); ghost.value = { key: x.key, start: addDays(x.start, n), end: addDays(x.end, n), allDay: false }; return }  // 跨好几天的定时日程：只挪日期，时刻不变
    if (to.min === null) { const s = addDays(x.allDay ? x.start : at(x.start, 0), diffDays(from.day, to.day)); ghost.value = { key: x.key, start: s, end: x.allDay ? addDays(s, diffDays(x.start, x.end)) : s, allDay: true }; return }
    const s = x.allDay ? at(to.day, snap(to.min, 30)) : at(to.day, snap(to.min - off))
    ghost.value = { key: x.key, start: s, end: new Date(s.getTime() + (x.allDay ? 3600_000 : len)), allDay: false }
  }, (ok) => {
    const g = ghost.value
    ghost.value = null
    if (ok && g && dragged && (g.start.getTime() !== x.start.getTime() || g.end.getTime() !== x.end.getTime() || g.allDay !== x.allDay)) emit('change', x, g.start, resize || hasEnd || g.allDay !== x.allDay ? g.end : null, g.allDay)
  })
}
const click = (x: CalItem, e: MouseEvent) => { if (dragged) { dragged = false; return } emit('open', x, e) }
const rectOf = (day: string) => root.value!.querySelector(`[data-col="${day}"] .new`)?.getBoundingClientRect() ?? root.value!.getBoundingClientRect()
let mouse = false
function draw(e: PointerEvent, d: Date) {
  mouse = e.pointerType === 'mouse'
  if (e.button || !mouse || !p.writable || (e.target as Element).closest('.sl')) return
  e.preventDefault()
  const day = ymd(d), a = under(e).min ?? 0, base = Math.floor(a / 30) * 30
  fresh.value = { day, from: base, to: Math.min(1440, base + 60) }
  let moved = false
  track((m) => { edge(m); const b = under(m).min ?? 0; if (Math.abs(b - a) < 8 && !moved) return; moved = true; fresh.value = { day, from: Math.min(base, snap(b)), to: Math.max(base + STEP, snap(b)) } }, (ok) => finish(d, ok))
}
/** 触屏上点一下空白处就新建，免得和滚动打架 */
function tap(e: MouseEvent, d: Date) {
  if (mouse || !p.writable || (e.target as Element).closest('.sl')) return
  const m = Math.floor((under(e as PointerEvent).min ?? 0) / 30) * 30
  fresh.value = { day: ymd(d), from: m, to: Math.min(1440, m + 60) }
  finish(d, true)
}
function finish(d: Date, ok: boolean) {
  const f = fresh.value
  if (ok && f) requestAnimationFrame(() => { const r = rectOf(f.day); fresh.value = null; emit('create', at(d, f.from), at(d, f.to), false, r) }); else fresh.value = null
}
const wholeDay = (e: MouseEvent, d: Date) => { if (p.writable && !(e.target as Element).closest('.br')) emit('create', d, null, true, (e.currentTarget as Element).getBoundingClientRect()) }
</script>

<template>
  <div ref="root" class="tg scroll" :class="{ fill }" :style="{ '--n': days.length, '--h': H + 'px' }">
    <div ref="head" class="hd">
      <div class="gut"><span>{{ t('全天') }}</span></div>
      <div class="hs">
        <button v-for="d in days" :key="ymd(d)" class="dn" :class="{ today: ymd(d) === today() }" @click="emit('day', d)">{{ fmt(d, { weekday: 'short' }) }}<b class="num">{{ d.getDate() }}</b></button>
        <div class="tops" :style="{ height: Math.max(1, top.rows) * 25 + 5 + 'px' }">
          <div v-for="d in days" :key="ymd(d)" class="tc" :data-day="ymd(d)" @click="wholeDay($event, d)" />
          <div v-for="b in top.bars" :key="b.s.key" class="br" :class="{ done: b.s.done, head: b.head, tail: b.tail, mv: b.s.movable, drag: ghost?.key === b.s.key }" :style="{ '--c': `var(--c-${b.s.color})`, '--k': `var(--t-${b.s.color})`, left: `calc(${pct(b.col)}% + 2px)`, width: `calc(${pct(b.len)}% - 5px)`, top: b.lane * 25 + 'px' }" role="button" tabindex="0" @pointerdown="grab($event, b.s)" @click="click(b.s, $event)" @keydown.enter="emit('open', b.s, $event)" @contextmenu.prevent="emit('menu', b.s, $event)"><PageIcon v-if="b.s.icon" :icon="b.s.icon" :size="14" /><small v-if="!b.s.allDay" class="num">{{ hm(b.s.start) }}</small><span class="ellipsis">{{ b.s.title }}</span></div>
        </div>
      </div>
    </div>
    <div class="bd">
      <div class="gut"><span v-for="h in 23" :key="h" class="num" :style="{ top: h * H + 'px' }">{{ h }}:00</span></div>
      <div ref="body" class="cs">
        <div v-for="(d, i) in days" :key="ymd(d)" class="cl" :class="{ we: d.getDay() % 6 === 0 }" :data-col="ymd(d)" @pointerdown="draw($event, d)" @click="tap($event, d)">
          <div v-for="s in cols[i]" :key="s.item.key" class="sl" :class="{ done: s.item.done, short: isShort(s), mv: s.item.movable, drag: ghost?.key === s.item.key }" :style="{ '--c': `var(--c-${s.item.color})`, '--k': `var(--t-${s.item.color})`, top: px(s.from) + 'px', height: px(s.to - s.from) - 2 + 'px', left: `calc(${s.left * 100}% + 2px)`, width: `calc(${s.width * 100}% - 5px)` }" role="button" tabindex="0" :aria-label="`${s.item.title} ${timeText(s.item)}`" @pointerdown="grab($event, s.item)" @click="click(s.item, $event)" @keydown.enter="emit('open', s.item, $event)" @contextmenu.prevent="emit('menu', s.item, $event)">
            <b class="tt"><PageIcon v-if="s.item.icon" :icon="s.item.icon" :size="13" /><span>{{ s.item.title }}</span></b><small v-if="label(s)" class="num">{{ label(s) }}</small><small v-if="s.item.note" class="ellipsis">{{ s.item.note }}</small>
            <i v-if="s.item.movable && s.tail" class="rz" @pointerdown="grab($event, s.item, true)" />
          </div>
          <div v-if="fresh?.day === ymd(d)" class="new num" :style="{ top: px(fresh.from) + 'px', height: px(fresh.to - fresh.from) - 2 + 'px' }">{{ hm(at(d, fresh.from)) }} – {{ hm(at(d, fresh.to)) }}</div>
          <div v-if="ymd(d) === ymd(clock)" class="now" :style="{ top: px(clock.getHours() * 60 + clock.getMinutes()) + 'px' }" />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tg { position: relative; height: min(72vh, 760px); border: 1px solid var(--line); border-radius: var(--r-2); font: 14px/1.4 var(--font); background: var(--bg); } .tg.fill { height: 100%; border: 0; border-radius: 0; }
.hd { position: sticky; top: 0; z-index: 5; display: flex; background: var(--bg); border-bottom: 1px solid var(--line-2); }
.gut { position: relative; flex: none; width: 52px; color: var(--fg-3); font-size: 12px; text-align: right; } .hd .gut span { position: absolute; right: 8px; bottom: 9px; } .bd .gut span { position: absolute; right: 8px; translate: 0 -50%; }
.hs { flex: 1; min-width: 0; display: grid; grid-template-columns: repeat(var(--n), 1fr); }
.dn { display: flex; align-items: center; justify-content: center; gap: 5px; height: 38px; color: var(--fg-2); font-size: 13px; border-left: 1px solid var(--line); } .dn b { min-width: 25px; height: 25px; line-height: 25px; padding: 0 4px; border-radius: 13px; font-size: 14.5px; font-weight: 600; color: var(--fg); } .dn:hover b { background: var(--bg-hover); } .dn.today b { background: var(--danger); color: #fff; }
.tops { position: relative; grid-column: 1 / -1; display: grid; grid-template-columns: repeat(var(--n), 1fr); } .tc { border-left: 1px solid var(--line); }
.br { position: absolute; display: flex; align-items: center; gap: 5px; height: 22px; padding: 0 7px; background: var(--k); color: var(--fg); font-size: 13px; font-weight: 500; overflow: hidden; user-select: none; cursor: pointer; } .br.head { border-radius: 5px 0 0 5px; box-shadow: inset 3px 0 var(--c); padding-left: 9px; } .br.tail { border-top-right-radius: 5px; border-bottom-right-radius: 5px; } .br small { color: color-mix(in srgb, var(--fg) 76%, var(--k)); font-weight: 400; font-size: 12px; }
.bd { display: flex; height: calc(var(--h) * 24); } .cs { flex: 1; min-width: 0; display: grid; grid-template-columns: repeat(var(--n), 1fr); }
.cl { position: relative; min-width: 0; border-left: 1px solid var(--line); background: repeating-linear-gradient(to bottom, transparent 0 calc(var(--h) - 1px), var(--line) calc(var(--h) - 1px) var(--h)); } .cl.we { background-color: color-mix(in srgb, var(--bg-soft) 45%, transparent); }
.sl { position: absolute; z-index: 1; display: flex; flex-direction: column; padding: 3px 6px 0 9px; border-radius: 5px; background: var(--k); box-shadow: inset 3px 0 var(--c), 0 0 0 1px var(--bg); color: var(--fg); font-size: 13px; overflow: hidden; user-select: none; cursor: pointer; }
.sl:hover, .br:hover { filter: brightness(.97); } .sl:focus-visible, .br:focus-visible { outline: 2px solid var(--accent); outline-offset: 0; z-index: 3; }
.tt { display: flex; gap: 4px; font-weight: 550; line-height: 1.3; } .tt span { overflow: hidden; overflow-wrap: anywhere; } .sl small { font-size: 12px; color: color-mix(in srgb, var(--fg) 76%, var(--k)); white-space: nowrap; flex: none; } .sl.short { flex-direction: row; align-items: center; gap: 6px; padding-top: 0; } .short .tt span { white-space: nowrap; }
.done .tt, .br.done > span { text-decoration: line-through; text-decoration-color: var(--fg-3); color: var(--fg-3); }
.drag { z-index: 4; box-shadow: inset 3px 0 var(--c), var(--shadow-2); opacity: .92; } .rz { position: absolute; left: 0; right: 0; bottom: 0; height: 7px; cursor: ns-resize; }
.new { position: absolute; left: 2px; right: 3px; z-index: 2; padding: 3px 8px; border-radius: 5px; background: var(--accent-soft); box-shadow: inset 0 0 0 1.5px var(--accent); color: var(--accent-text); font-size: 12.5px; pointer-events: none; }
.now { position: absolute; left: 0; right: 0; z-index: 3; height: 2px; margin-top: -1px; background: var(--danger); pointer-events: none; } .now::before { content: ""; position: absolute; left: -4px; top: -4px; width: 10px; height: 10px; border-radius: 50%; background: var(--danger); }
@media (max-width: 760px) { .gut { width: 40px; font-size: 11.5px; } .bd .gut span, .hd .gut span { right: 5px; } .dn { flex-direction: column; gap: 0; height: 50px; } .sl { padding-left: 7px; } }
@media (hover: none) { .rz { display: none; } }
</style>
