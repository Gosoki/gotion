<script setup lang="ts">
/** 按月排的日历：跨天的画成横条，放不下的收进「还有几项」。拖动改日期，点空白处新建。 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { addDays, diffDays, fmt, hm, startOfWeek, today, ymd } from '@/lib/dates'
import { midnight, weekBars, type Bar, type CalItem } from '@/lib/calendar'
import { t } from '@/lib/i18n'
import { isMobile, prefs } from '@/store/ui'
import PageIcon from './PageIcon.vue'

const p = defineProps<{ month: Date; items: CalItem[]; writable?: boolean }>()
const emit = defineEmits<{ open: [x: CalItem, e: MouseEvent | KeyboardEvent]; menu: [x: CalItem, e: MouseEvent]; change: [x: CalItem, start: Date, end: Date | null, allDay: boolean]; create: [start: Date, end: Date | null, allDay: boolean, at: DOMRect]; day: [d: Date] }>()
const root = ref<HTMLElement | null>(null), tall = ref(110), LH = computed(() => (isMobile.value ? 19 : 23)), TOP = computed(() => (isMobile.value ? 26 : 30))
const weeks = computed(() => {
  const first = startOfWeek(new Date(p.month.getFullYear(), p.month.getMonth(), 1), prefs.weekStart), last = new Date(p.month.getFullYear(), p.month.getMonth() + 1, 0), out: Date[][] = []
  for (let d = first; d <= last; d = addDays(d, 7)) out.push(Array.from({ length: 7 }, (_, i) => addDays(d, i)))
  return out
})
const ghost = ref<{ key: string; start: Date; end: Date } | null>(null), sel = ref<[string, string] | null>(null)
const spans = computed(() => p.items.map((x) => (ghost.value?.key === x.key ? { ...x, ...ghost.value } : x)).map((x) => ({ x, start: x.start, end: x.end, time: x.allDay ? '' : hm(x.start) })))
/** 一格放得下几条：按实际高度算，屏幕大就多显示几条 */
const max = computed(() => Math.max(1, Math.floor((tall.value - TOP.value - LH.value) / LH.value)))
const layout = computed(() => weeks.value.map((w) => weekBars(w, spans.value, max.value)))
let ro: ResizeObserver | undefined
onMounted(() => { ro = new ResizeObserver(() => { tall.value = root.value!.querySelector('.wk')!.clientHeight }); ro.observe(root.value!) })
onBeforeUnmount(() => ro?.disconnect())
const pct = (n: number) => (n / 7) * 100
const dayAt = (e: PointerEvent) => { const s = (document.elementsFromPoint(e.clientX, e.clientY).find((x) => x instanceof HTMLElement && x.dataset.day && root.value!.contains(x)) as HTMLElement | undefined)?.dataset.day; if (!s) return null; const [y, m, d] = s.split('-').map(Number); return new Date(y!, m! - 1, d) }
function track(move: (e: PointerEvent) => void, done: (ok: boolean) => void) {
  const stop = (ok: boolean) => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', off); removeEventListener('keydown', esc, true); done(ok) }
  const up = () => stop(true), off = () => stop(false), esc = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); stop(false) } }
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', off); addEventListener('keydown', esc, true)
}
let dragged = false, mouse = false
function grab(e: PointerEvent, x: CalItem, resize = false) {
  dragged = false
  if (e.button || e.pointerType !== 'mouse' || !x.movable) return
  e.preventDefault(); e.stopPropagation()
  const from = dayAt(e), X = e.clientX, Y = e.clientY
  if (!from) return
  track((m) => {
    const d = dayAt(m)
    if (!d || (!dragged && Math.hypot(m.clientX - X, m.clientY - Y) < 4)) return
    dragged = true
    if (resize) { const n = Math.max(diffDays(x.start, d), 0); ghost.value = { key: x.key, start: x.start, end: addDays(x.start, n) }; return }
    const n = diffDays(from, d)
    ghost.value = { key: x.key, start: addDays(x.start, n), end: addDays(x.end, n) }
  }, (ok) => { const g = ghost.value; ghost.value = null; if (ok && g && (g.start.getTime() !== x.start.getTime() || g.end.getTime() !== x.end.getTime())) emit('change', x, g.start, g.end > g.start ? g.end : null, x.allDay) })
}
const click = (x: CalItem, e: MouseEvent) => { if (dragged) { dragged = false; return } emit('open', x, e) }
const rect = (d: string) => root.value!.querySelector(`[data-day="${d}"]`)!.getBoundingClientRect()
function draw(e: PointerEvent, d: Date) {
  mouse = e.pointerType === 'mouse'
  if (e.button || !mouse || !p.writable || (e.target as Element).closest('button')) return
  e.preventDefault()
  const a = ymd(d)
  sel.value = [a, a]
  track((m) => { const x = dayAt(m); if (x) { const b = ymd(x); sel.value = a < b ? [a, b] : [b, a] } }, (ok) => { const s = sel.value; sel.value = null; if (ok && s) { const [y, m, n] = s[0].split('-').map(Number), start = new Date(y!, m! - 1, n), [y2, m2, n2] = s[1].split('-').map(Number); emit('create', start, s[0] === s[1] ? null : new Date(y2!, m2! - 1, n2), true, rect(s[1])) } })
}
/** 触屏上格子小，点一天就进到那一天 */
const tap = (e: MouseEvent, d: Date) => { if (!mouse && !(e.target as Element).closest('button')) emit('day', d) }
const wkOf = (b: Bar<unknown>) => ({ left: `calc(${pct(b.col)}% + ${b.head ? 3 : 0}px)`, width: `calc(${pct(b.len)}% - ${(b.head ? 3 : 0) + (b.tail ? 4 : 0)}px)`, top: TOP.value + b.lane * LH.value + 'px', height: LH.value - 2 + 'px' })
</script>

<template>
  <div ref="root" class="mg">
    <div class="nm"><span v-for="d in weeks[0]" :key="d.getDay()">{{ fmt(d, { weekday: 'short' }) }}</span></div>
    <div v-for="(w, i) in weeks" :key="ymd(w[0]!)" class="wk">
      <div v-for="d in w" :key="ymd(d)" class="dy" :data-day="ymd(d)" :class="{ out: d.getMonth() !== month.getMonth(), we: d.getDay() % 6 === 0, sel: sel && ymd(d) >= sel[0] && ymd(d) <= sel[1] }" @pointerdown="draw($event, d)" @click="tap($event, d)"><button class="n num" :class="{ today: ymd(d) === today() }" :aria-label="fmt(d, { month: 'long', day: 'numeric', weekday: 'long' })" @click="emit('day', d)">{{ d.getDate() === 1 && !isMobile ? fmt(d, { month: 'short', day: 'numeric' }) : d.getDate() }}</button></div>
      <div v-for="b in layout[i]!.bars" :key="b.s.x.key" class="ev" :class="{ fill: b.s.x.allDay || diffDays(midnight(b.s.x.start), b.s.x.end) > 0, head: b.head, tail: b.tail, done: b.s.x.done, mv: b.s.x.movable, drag: ghost?.key === b.s.x.key }" :style="{ '--c': `var(--c-${b.s.x.color})`, '--k': `var(--t-${b.s.x.color})`, ...wkOf(b) }" role="button" tabindex="0" @pointerdown="grab($event, b.s.x)" @click="click(b.s.x, $event)" @keydown.enter="emit('open', b.s.x, $event)" @contextmenu.prevent="emit('menu', b.s.x, $event)">
        <i class="dot" /><PageIcon v-if="b.s.x.icon && !isMobile" :icon="b.s.x.icon" :size="13" /><small v-if="b.s.time && b.head && !isMobile" class="num">{{ b.s.time }}</small><span class="ellipsis">{{ b.s.x.title }}</span><i v-if="b.s.x.movable && b.s.x.allDay && b.tail" class="rz" @pointerdown="grab($event, b.s.x, true)" />
      </div>
      <template v-for="(n, j) in layout[i]!.more" :key="'m' + j"><button v-if="n" class="mo" :style="{ left: `calc(${pct(j)}% + 3px)`, width: `calc(${pct(1)}% - 6px)`, top: TOP + layout[i]!.rows * LH + 'px' }" @click="emit('day', w[j]!)">{{ isMobile ? `+${n}` : t('还有 {n} 项', { n }) }}</button></template>
    </div>
  </div>
</template>

<style scoped>
.mg { height: 100%; display: flex; flex-direction: column; font: 14px/1.4 var(--font); }
.nm { display: grid; grid-template-columns: repeat(7, 1fr); flex: none; color: var(--fg-3); font-size: 13px; } .nm span { text-align: right; padding: 5px 11px; }
.wk { position: relative; flex: 1; min-height: 84px; display: grid; grid-template-columns: repeat(7, 1fr); border-top: 1px solid var(--line); }
.dy { min-width: 0; border-left: 1px solid var(--line); } .dy:first-child { border-left: 0; } .we { background: color-mix(in srgb, var(--bg-soft) 50%, transparent); } .out .n:not(.today) { color: var(--fg-4); } .sel { background: var(--accent-soft); }
.n { display: block; margin: 3px 5px 0 auto; min-width: 24px; height: 24px; line-height: 24px; padding: 0 5px; text-align: center; color: var(--fg-2); border-radius: 12px; } .n:hover { background: var(--bg-hover); } .n.today { background: var(--danger); color: #fff; font-weight: 600; }
.ev { position: absolute; display: flex; align-items: center; gap: 5px; padding: 0 6px; border-radius: 4px; font-size: 13px; overflow: hidden; cursor: pointer; user-select: none; } .ev small { color: var(--fg-3); font-size: 12px; } .ev:hover { background: var(--bg-hover); z-index: 1; }
.ev .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--c); flex: none; }
.ev.fill { background: var(--k); border-radius: 0; font-weight: 500; } .ev.fill .dot { display: none; } .ev.fill.head { border-radius: 4px 0 0 4px; box-shadow: inset 3px 0 var(--c); padding-left: 9px; } .ev.fill.tail { border-top-right-radius: 4px; border-bottom-right-radius: 4px; } .ev.fill:hover { filter: brightness(.97); }
.ev:focus-visible { outline: 2px solid var(--accent); z-index: 2; } .done > span { text-decoration: line-through; text-decoration-color: var(--fg-3); color: var(--fg-3); } .drag { z-index: 3; box-shadow: var(--shadow-2) !important; background: var(--k); }
.rz { position: absolute; right: 0; top: 0; bottom: 0; width: 7px; cursor: ew-resize; }
.mo { position: absolute; height: 20px; padding: 0 6px; text-align: left; font-size: 12.5px; color: var(--fg-3); border-radius: 4px; } .mo:hover { background: var(--bg-hover); color: var(--fg); }
@media (max-width: 760px) { .nm span { padding: 4px 0; text-align: center; } .wk { min-height: 66px; } .n { margin: 1px auto 0; } .ev, .ev.fill, .ev.fill.head { font-size: 11.5px; padding: 0 3px; gap: 3px; } .ev .dot { width: 5px; height: 5px; } .mo { font-size: 11.5px; text-align: center; padding: 0; } }
@media (hover: none) { .rz { display: none; } }
</style>
