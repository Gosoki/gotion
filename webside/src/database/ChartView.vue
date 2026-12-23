<script setup lang="ts">
/** 图表：柱、条、折线、面积、环形、数字。悬停看数值，点击钻取到具体条目，可切换成数据表。 */
import { AreaChart, ChartBar, ChartColumn, ChartLine, ChartPie, Hash, Settings2, Table2 } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { addDays, addMonths, diffDays, fmt, formatDay, ymd } from '@/lib/dates'
import { t } from '@/lib/i18n'
import type { Page, Prop } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'
import { pageTitle } from '@/store/workspace'
import { useDb } from './ctx'
import { calc, calcLabel, calcOptions, formatNumber, GROUPABLE, groupRows, kindOf, type Group } from './engine'

defineProps<{ comments: Record<string, number> }>()
type Kind = 'bar' | 'hbar' | 'line' | 'area' | 'donut' | 'number'
const db = useDb(), KINDS: [Kind, any, () => string][] = [['bar', ChartColumn, () => t('柱状图')], ['hbar', ChartBar, () => t('条形图')], ['line', ChartLine, () => t('折线图')], ['area', AreaChart, () => t('面积图')], ['donut', ChartPie, () => t('环形图')], ['number', Hash, () => t('数字')]]
const cfg = computed(() => ({ type: 'bar' as Kind, ...(db.config.value.chart ?? {}) }) as { type: Kind; x?: string; by?: string; y?: string; fn?: string; series?: string; sort?: string; labels?: boolean; height?: string; cumulative?: boolean; hide_empty?: boolean })
const set = (x: Record<string, any>) => db.set({ chart: { ...cfg.value, ...x } }, t('调整图表'))
const xp = computed<Prop | undefined>(() => (cfg.value.x ? db.d.props.get(cfg.value.x) : undefined) ?? db.props.value.find((p) => p.type === 'status' || p.type === 'select') ?? db.title.value)
const sp = computed(() => (cfg.value.series && cfg.value.series !== xp.value?.id ? db.d.props.get(cfg.value.series) : undefined))
const yp = computed(() => (cfg.value.y && cfg.value.y !== 'count' ? db.d.props.get(cfg.value.y) : undefined)), fn = computed(() => (yp.value ? (cfg.value.fn ?? 'sum') : 'count_all'))
const isTime = computed(() => !!xp.value && kindOf(xp.value) === 'date')
const by = computed(() => cfg.value.by ?? (isTime.value ? 'month' : undefined))
const value = (rows: Page[]): number => (yp.value ? Number(calc(fn.value, rows, yp.value) ?? 0) || 0 : rows.length)
const show = (n: number) => (yp.value && !/^(count|checked|unchecked)/.test(fn.value) ? formatNumber(fn.value.startsWith('percent') ? n : Math.round(n * 100) / 100, fn.value.startsWith('percent') ? { format: 'percent' } : { format: 'comma', ...yp.value.config }) : formatNumber(n, { format: 'comma' }))

// ── 数据 ─────────────────────────────────────────────────
const NAMED: Record<string, string> = { blue: 's1', orange: 's2', yellow: 's4', pink: 's5', green: 's6', purple: 's7', red: 's8', gray: 's-gray', brown: 's-brown' }
const MOST = 1500  // 时间轴最多画多少格
interface Cat { key: string; label: string; rows: Page[]; color?: string; g?: Group }
const cats = computed<Cat[]>(() => {
  if (!xp.value) return []
  let l: Cat[] = groupRows(db.rows.value, xp.value, { prop: xp.value.id, by: by.value }).map((g) => ({ key: g.key, label: g.label, rows: g.rows, color: g.color, g }))
  if (isTime.value && ['day', 'week', 'month', 'year'].includes(by.value!)) {
    // 时间轴补齐没有数据的日期，折线不会「跳」过去
    const real = l.filter((c) => c.key !== '~none'), by_ = new Map(real.map((c) => [c.key, c]))
    if (real.length > 1) {
      const p = (k: string) => { const [y, m = 1, d = 1] = k.split('-').map(Number); return new Date(y!, m - 1, d) }, end = p(real.at(-1)!.key), first = p(real[0]!.key), out: Cat[] = []
      // 太长时从最近的往前留
      const days = { day: 1, week: 7, month: 31, year: 366 }[by.value as 'day'], from = diffDays(first, end) / days < MOST ? first : p(real.find((c) => diffDays(p(c.key), end) / days < MOST)!.key)
      for (let d = from; d <= end; d = by.value === 'day' ? addDays(d, 1) : by.value === 'week' ? addDays(d, 7) : addMonths(d, by.value === 'month' ? 1 : 12)) { const k = by.value === 'year' ? String(d.getFullYear()) : by.value === 'month' ? ymd(d).slice(0, 7) : ymd(d); out.push(by_.get(k) ?? { key: k, label: by.value === 'year' ? k : by.value === 'month' ? fmt(d, { year: 'numeric', month: 'long' }) : formatDay(d), rows: [] }) }
      l = out
    }
  } else if (cfg.value.hide_empty !== false) l = l.filter((c) => c.rows.length)
  if (!isTime.value && cfg.value.sort) l = [...l].sort((a, b) => (value(a.rows) - value(b.rows)) * (cfg.value.sort === 'asc' ? 1 : -1))
  return l
})
interface Ser { key: string; label: string; color: string; vals: number[]; rows: Page[][] }
const series = computed<Ser[]>(() => {
  const cum = (v: number[]) => { if (!cfg.value.cumulative) return v; let s = 0; return v.map((x) => (s += x)) }
  if (!sp.value) return [{ key: '', label: yp.value ? `${yp.value.name} · ${calcLabel(fn.value)}` : t('条目数'), color: 'var(--accent)', vals: cum(cats.value.map((c) => value(c.rows))), rows: cats.value.map((c) => c.rows) }]
  const gs = groupRows(db.rows.value, sp.value, { prop: sp.value.id }).filter((g) => g.rows.length)
  // 颜色跟着选项走而不是跟着名次走；没有自带颜色的按固定顺序取，第 9 个起并入「其他」
  const head = gs.length > 8 ? [...gs].sort((a, b) => b.rows.length - a.rows.length).slice(0, 7) : gs, tail = gs.filter((g) => !head.includes(g))
  const all = [...gs.filter((g) => head.includes(g)), ...(tail.length ? [{ key: '~other', label: t('其他'), color: 'gray', rows: tail.flatMap((g) => g.rows) } as Group] : [])]
  let auto = 0
  return all.map((g) => { const have = new Set(g.rows.map((r) => r.id)), rows = cats.value.map((c) => c.rows.filter((r) => have.has(r.id))); return { key: g.key, label: g.label, color: g.key === '~none' ? 'var(--s-gray)' : g.color ? `var(--${NAMED[g.color] ?? 's-gray'})` : `var(--s${(auto++ % 8) + 1})`, vals: cum(rows.map(value)), rows } })
})
const stacked = computed(() => series.value.length > 1 && cfg.value.type !== 'line')
const totals = computed(() => cats.value.map((_, i) => series.value.reduce((s, x) => s + x.vals[i]!, 0)))

// ── 坐标 ─────────────────────────────────────────────────
const host = ref<HTMLElement | null>(null), W = ref(800)
let ro: ResizeObserver
onMounted(() => { ro = new ResizeObserver(() => { W.value = Math.max(240, host.value!.clientWidth) }); ro.observe(host.value!) })
onBeforeUnmount(() => ro.disconnect())
const tile = db.tile
const H = computed(() => tile ? Math.max(110, tile.height.value - (series.value.length > 1 ? 46 : 16)) : ({ small: 220, medium: 320, large: 460 })[cfg.value.height ?? 'medium'] ?? 320)
const ticks = computed(() => {
  const all = stacked.value ? totals.value : series.value.flatMap((s) => s.vals), hi = Math.max(0, ...all), lo = Math.min(0, ...all), span = hi - lo || 1, raw = span / 4, k = 10 ** Math.floor(Math.log10(raw)), step0 = [1, 2, 2.5, 5, 10].map((m) => m * k).find((x) => x >= raw)!, step = !yp.value || /^count/.test(fn.value) ? Math.max(1, Math.ceil(step0)) : step0
  const a = Math.floor(lo / step) * step, out: number[] = []
  for (let v = a; v <= hi + step * 0.999 && out.length < 12; v += step) out.push(Number(v.toPrecision(12)))
  return out.length > 1 ? out : [0, 1]
})
const short = (n: number) => (Math.abs(n) >= 1e4 && !fn.value.startsWith('percent') ? new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(n) : show(n))
const L = computed(() => 14 + Math.max(...ticks.value.map((x) => short(x).length)) * 7.2), R = 12, T = 18, B = 34
const lo = computed(() => ticks.value[0]!), hi = computed(() => ticks.value.at(-1)!)
const Y = (v: number) => T + (H.value - T - B) * (1 - (v - lo.value) / (hi.value - lo.value))
const band = computed(() => (W.value - L.value - R) / Math.max(1, cats.value.length)), bw = computed(() => Math.max(3, Math.min(24 + (cats.value.length < 7 ? 20 : 0), band.value * 0.66)))
const X = (i: number) => L.value + band.value * (i + 0.5)
/** 横轴标签放不下时等距抽稀 */
const every = computed(() => Math.max(1, Math.ceil(Math.min(120, Math.max(...cats.value.map((c) => [...c.label].reduce((s, ch) => s + (ch.charCodeAt(0) > 255 ? 12.5 : 7), 0)), 10) + 10) / band.value)))
const clip = (s: string, w: number) => { let n = 0, o = ''; for (const ch of s) { n += ch.charCodeAt(0) > 255 ? 12.5 : 7; if (n > w) return o + '…'; o += ch } return o }
/** 柱子：数据端 4px 圆角，基线端是直角 */
function bar(i: number, a: number, b: number, round: boolean) { const x = X(i) - bw.value / 2, w = bw.value, y0 = Y(Math.max(a, b)), y1 = Y(Math.min(a, b)), h = Math.max(0, y1 - y0 - (a ? 2 : 0)), r = round ? Math.min(4, h, w / 2) : 0; return `M${x},${y0 + h}V${y0 + r}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}V${y0 + h}z` }
const stacks = computed(() => cats.value.map((_, i) => { let base = 0; const vis = series.value.map((s, k) => ({ s, k, v: s.vals[i]! })).filter((x) => x.v); return vis.map((x, n) => { const o = { ...x, a: base, b: base + x.v, top: n === vis.length - 1 }; base += x.v; return o }) }))
const line = (vals: number[], base?: number[]) => vals.map((v, i) => `${i ? 'L' : 'M'}${X(i)},${Y(v + (base?.[i] ?? 0))}`).join('')
const areas = computed(() => { let base = cats.value.map(() => 0); return series.value.map((s) => { const b = [...base]; base = base.map((x, i) => x + s.vals[i]!); const top = line(s.vals, b), bottom = [...b].map((x, i) => ({ x, i })).reverse().map((o) => `L${X(o.i)},${Y(o.x)}`).join(''); return { s, top, d: top + bottom + 'z' } }) })
// 条形图
const LW = computed(() => Math.min(W.value * 0.34, Math.max(60, ...cats.value.map((c) => [...c.label].reduce((s, ch) => s + (ch.charCodeAt(0) > 255 ? 13 : 7.4), 0) + 14)))), HX = (v: number) => LW.value + ((W.value - LW.value - 64) * v) / (Math.max(...totals.value, 0) || 1)
const ROW = 36
// 环形
const donut = computed(() => {
  let l = cats.value.map((c, i) => ({ label: c.label, v: Math.max(0, totals.value[i]!), rows: c.rows, color: c.color, none: c.key === '~none' })).filter((x) => x.v).sort((a, b) => b.v - a.v)
  if (l.length > 8) l = [...l.slice(0, 7), { label: t('其他'), v: l.slice(7).reduce((s, x) => s + x.v, 0), rows: l.slice(7).flatMap((x) => x.rows), color: 'gray', none: true }]
  const sum = l.reduce((s, x) => s + x.v, 0) || 1
  let a = -Math.PI / 2, auto = 0
  return { sum, parts: l.map((x) => { const d = (x.v / sum) * Math.PI * 2, r1 = 92, r0 = 62, gap = l.length > 1 ? 0.018 : 0, s = a + gap, e = Math.max(s + 0.005, a + d - gap), big = e - s > Math.PI ? 1 : 0, pt = (r: number, q: number) => `${100 + r * Math.cos(q)},${100 + r * Math.sin(q)}`; a += d; const full = l.length === 1; return { ...x, pct: x.v / sum, fill: x.none ? 'var(--s-gray)' : x.color ? `var(--${NAMED[x.color] ?? 's-gray'})` : `var(--s${(auto++ % 8) + 1})`, d: full ? `M100,8A92,92 0 1 1 99.99,8zM100,38A62,62 0 1 0 100.01,38z` : `M${pt(r1, s)}A${r1},${r1} 0 ${big} 1 ${pt(r1, e)}L${pt(r0, e)}A${r0},${r0} 0 ${big} 0 ${pt(r0, s)}z` } }) }
})

// ── 交互 ─────────────────────────────────────────────────
const tip = ref<{ x: number; y: number; title: string; rows: { label: string; v: string; color: string }[] } | null>(null), hot = ref(-1), drill = ref<{ x: number; y: number; title: string; rows: Page[] } | null>(null), asTable = ref(false), settings = ref<Element | null>(null)
function hover(e: PointerEvent, i: number) { hot.value = i; const s = series.value.map((x) => ({ label: x.label, v: show(x.vals[i]!), color: x.color, n: x.vals[i]! })).filter((x) => x.n || series.value.length === 1); tip.value = { x: e.clientX, y: e.clientY, title: cats.value[i]!.label, rows: s.length > 1 ? [...s, { label: t('合计'), v: show(totals.value[i]!), color: '' }] : s } }
function track(e: PointerEvent) { const r = (e.currentTarget as Element).getBoundingClientRect(), i = Math.floor((e.clientX - r.left - L.value) / band.value); if (i >= 0 && i < cats.value.length) hover(e, i); else leave() }
const leave = () => { tip.value = null; hot.value = -1 }
const open = (e: MouseEvent, title: string, rows: Page[]) => { leave(); if (rows.length) drill.value = { x: e.clientX, y: e.clientY, title, rows } }
const clickAt = (e: MouseEvent) => { const r = (e.currentTarget as Element).getBoundingClientRect(), i = Math.floor((e.clientX - r.left - L.value) / band.value); if (cats.value[i]) open(e, cats.value[i]!.label, cats.value[i]!.rows) }
const groupables = computed(() => db.props.value.filter((p) => GROUPABLE.includes(p.type))), measures = computed(() => db.props.value.filter((p) => ['number', 'formula', 'rollup', 'checkbox', 'unique_id'].includes(p.type) && p.type !== 'unique_id'))
const val = (e: Event) => (e.target as HTMLSelectElement).value
const summary = computed(() => value(db.rows.value))
defineExpose({ insertRow: () => db.create({ open: true }) })
</script>

<template>
  <div class="ch" :class="{ inline: !db.full, intile: tile }">
    <Teleport v-if="tile" defer :to="`#ct-${db.host}`"><button v-tip="asTable ? t('显示图表') : t('显示数据表')" class="icon-btn" :class="{ active: asTable }" @click="asTable = !asTable"><Table2 :size="16" /></button><button v-tip="t('图表设置')" class="icon-btn" @click="settings = $event.currentTarget as Element"><Settings2 :size="16" /></button></Teleport>
    <div v-else class="bar"><b>{{ cfg.type === 'number' ? '' : t('{y}，按{x}', { y: yp ? `${yp.name} · ${calcLabel(fn)}` : t('条目数'), x: xp?.name ?? '' }) }}</b><span class="grow" /><button v-tip="asTable ? t('显示图表') : t('显示数据表')" class="icon-btn" :class="{ active: asTable }" @click="asTable = !asTable"><Table2 :size="16" /></button><button class="btn sm ghost" @click="settings = $event.currentTarget as Element"><Settings2 :size="15" />{{ t('图表设置') }}</button></div>
    <div ref="host" class="host">
      <div v-if="!db.rows.value.length" class="empty"><span>{{ t('还没有数据') }}</span></div>
      <div v-else-if="asTable" class="tw"><table><thead><tr><th>{{ xp?.name }}</th><th v-for="s in series" :key="s.key" class="r">{{ s.label }}</th><th v-if="series.length > 1" class="r">{{ t('合计') }}</th></tr></thead><tbody><tr v-for="(c, i) in cats" :key="c.key" @click="open($event, c.label, c.rows)"><td>{{ c.label }}</td><td v-for="s in series" :key="s.key" class="r num">{{ show(s.vals[i]!) }}</td><td v-if="series.length > 1" class="r num"><b>{{ show(totals[i]!) }}</b></td></tr></tbody></table></div>
      <button v-else-if="cfg.type === 'number'" class="big" @click="open($event, series[0]!.label, db.rows.value)"><strong>{{ show(summary) }}</strong><span>{{ yp ? `${yp.name} · ${calcLabel(fn)}` : t('条目数') }}</span></button>
      <div v-else-if="cfg.type === 'donut'" class="donut"><svg viewBox="0 0 200 200" role="img" :aria-label="t('环形图')"><path v-for="(p, i) in donut.parts" :key="i" :d="p.d" :fill="p.fill" fill-rule="evenodd" :opacity="hot < 0 || hot === i ? 1 : .35" class="hit" @pointermove="hot = i; tip = { x: $event.clientX, y: $event.clientY, title: p.label, rows: [{ label: t('{p} 占比', { p: formatNumber(p.pct, { format: 'percent', decimals: 1 }) }), v: show(p.v), color: p.fill }] }" @pointerleave="leave" @click="open($event, p.label, p.rows)" /><text x="100" y="99" class="mid">{{ show(donut.sum) }}</text><text x="100" y="117" class="sub">{{ t('合计') }}</text></svg><ul><li v-for="(p, i) in donut.parts" :key="i" :class="{ dimx: hot >= 0 && hot !== i }" @pointerenter="hot = i" @pointerleave="hot = -1" @click="open($event, p.label, p.rows)"><i :style="{ background: p.fill }" /><span class="ellipsis">{{ p.label }}</span><b class="num">{{ show(p.v) }}</b><small class="num">{{ formatNumber(p.pct, { format: 'percent', decimals: 0 }) }}</small></li></ul></div>
      <svg v-else-if="cfg.type === 'hbar'" :width="W" :height="cats.length * ROW + 8" role="img" :aria-label="t('条形图')"><g v-for="(c, i) in cats" :key="c.key" class="hit" tabindex="0" @pointermove="hover($event, i)" @pointerleave="leave" @click="open($event, c.label, c.rows)"><rect x="0" :y="i * ROW" :width="W" :height="ROW" :fill="hot === i ? 'var(--bg-hover)' : 'transparent'" rx="6" /><text :x="LW - 10" :y="i * ROW + ROW / 2 + 4" text-anchor="end" class="cat">{{ clip(c.label, LW - 16) }}</text><rect v-for="x in stacks[i]" :key="x.k" :x="HX(x.a) + (x.a ? 2 : 0)" :y="i * ROW + (ROW - 18) / 2" :width="Math.max(1, HX(x.b) - HX(x.a) - (x.a ? 2 : 0))" height="18" :rx="x.top ? 4 : 0" :fill="x.s.color" /><text :x="HX(totals[i]!) + 8" :y="i * ROW + ROW / 2 + 4" class="val">{{ show(totals[i]!) }}</text></g></svg>
      <svg v-else :width="W" :height="H" role="img" :aria-label="t('图表')" class="hit" @pointermove="track" @pointerleave="leave" @click="clickAt">
        <g v-for="v in ticks" :key="v"><line :x1="L" :x2="W - R" :y1="Y(v)" :y2="Y(v)" :class="v === 0 ? 'base' : 'grid'" /><text :x="L - 8" :y="Y(v) + 4" text-anchor="end" class="ax num">{{ short(v) }}</text></g>
        <template v-for="(c, i) in cats" :key="c.key"><text v-if="i % every === 0" :x="X(i)" :y="H - 12" text-anchor="middle" class="ax">{{ clip(c.label, Math.min(120, band * every - 6)) }}</text></template>
        <template v-if="cfg.type === 'bar'"><rect v-if="hot >= 0" :x="X(hot) - band / 2" :y="T" :width="band" :height="H - T - B" fill="var(--bg-hover)" rx="4" /><g v-for="(st, i) in stacks" :key="i"><path v-for="x in st" :key="x.k" :d="bar(i, x.a, x.b, x.top)" :fill="x.s.color" /><text v-if="cfg.labels !== false && cats.length <= 14 && totals[i]" :x="X(i)" :y="Y(totals[i]!) - 6" text-anchor="middle" class="val">{{ short(totals[i]!) }}</text></g></template>
        <template v-else-if="cfg.type === 'area'"><g v-for="a in areas" :key="a.s.key"><path :d="a.d" :fill="a.s.color" :opacity="series.length > 1 ? .24 : .11" /><path :d="a.top" fill="none" :stroke="a.s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" /></g></template>
        <template v-else><path v-for="s in series" :key="s.key" :d="line(s.vals)" fill="none" :stroke="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" /><template v-for="s in series" :key="s.key + 'd'"><template v-if="cats.length <= 24"><circle v-for="(v, i) in s.vals" :key="i" :cx="X(i)" :cy="Y(v)" r="4" :fill="s.color" stroke="var(--bg)" stroke-width="2" /></template></template></template>
        <template v-if="hot >= 0 && cfg.type !== 'bar'"><line :x1="X(hot)" :x2="X(hot)" :y1="T" :y2="H - B" class="cross" /><template v-if="cfg.type === 'line'"><circle v-for="s in series" :key="s.key" :cx="X(hot)" :cy="Y(s.vals[hot]!)" r="5" :fill="s.color" stroke="var(--bg)" stroke-width="2" /></template></template>
      </svg>
      <ul v-if="series.length > 1 && !asTable && !['donut', 'number'].includes(cfg.type)" class="leg"><li v-for="s in series" :key="s.key"><i :class="{ ln: cfg.type === 'line' }" :style="{ background: s.color }" />{{ s.label }}</li></ul>
    </div>
    <Teleport to="body"><div v-if="tip" class="ct" :style="{ left: Math.min(tip.x + 14, innerW() - 210) + 'px', top: tip.y + 14 + 'px' }"><b>{{ tip.title }}</b><div v-for="(r, i) in tip.rows" :key="i"><i v-if="r.color" :style="{ background: r.color }" /><strong class="num">{{ r.v }}</strong><span class="ellipsis">{{ r.label }}</span></div></div></Teleport>
    <Popover v-if="drill" :anchor="{ x: drill.x, y: drill.y }" :width="280" @close="drill = null"><div class="dh"><b>{{ drill.title }}</b><span class="dimmer">{{ t('{n} 项', { n: drill.rows.length }) }}</span></div><div class="dl scroll"><button v-for="r in drill.rows.slice(0, 200)" :key="r.id" @click="db.open(r.id, $event, 'side')"><PageIcon :icon="r.icon" :size="16" /><span class="ellipsis">{{ pageTitle(r) }}</span></button></div></Popover>
    <Popover v-if="settings" :anchor="settings" :width="300" pad @close="settings = null">
      <div class="kinds"><button v-for="k in KINDS" :key="k[0]" :class="{ on: cfg.type === k[0] }" @click="set({ type: k[0] })"><component :is="k[1]" :size="18" />{{ k[2]() }}</button></div>
      <label v-if="cfg.type !== 'number'"><span>{{ cfg.type === 'hbar' ? t('纵轴') : cfg.type === 'donut' ? t('切分') : t('横轴') }}</span><select class="input sm" :value="xp?.id" @change="set({ x: val($event), by: undefined })"><option v-for="p in groupables" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
      <label v-if="isTime && cfg.type !== 'number'"><span>{{ t('按') }}</span><select class="input sm" :value="by" @change="set({ by: val($event) })"><option value="day">{{ t('天') }}</option><option value="week">{{ t('周') }}</option><option value="month">{{ t('月') }}</option><option value="year">{{ t('年') }}</option><option value="relative">{{ t('相对时间') }}</option></select></label>
      <label><span>{{ t('数值') }}</span><select class="input sm" :value="yp?.id ?? 'count'" @change="set({ y: val($event), fn: undefined })"><option value="count">{{ t('条目数') }}</option><option v-for="p in measures" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
      <label v-if="yp"><span>{{ t('计算方式') }}</span><select class="input sm" :value="fn" @change="set({ fn: val($event) })"><option v-for="f in calcOptions(yp)" :key="f" :value="f">{{ calcLabel(f) }}</option></select></label>
      <label v-if="!['donut', 'number'].includes(cfg.type)"><span>{{ t('再按…拆分') }}</span><select class="input sm" :value="cfg.series ?? ''" @change="set({ series: val($event) || undefined })"><option value="">{{ t('不拆分') }}</option><option v-for="p in groupables.filter((x) => x.id !== xp?.id && ['select', 'status', 'multi_select', 'person', 'checkbox', 'relation'].includes(x.type))" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
      <label v-if="!isTime && ['bar', 'hbar'].includes(cfg.type)"><span>{{ t('排序') }}</span><select class="input sm" :value="cfg.sort ?? ''" @change="set({ sort: val($event) || undefined })"><option value="">{{ t('默认顺序') }}</option><option value="desc">{{ t('从高到低') }}</option><option value="asc">{{ t('从低到高') }}</option></select></label>
      <label v-if="['bar', 'line', 'area'].includes(cfg.type)"><span>{{ t('高度') }}</span><select class="input sm" :value="cfg.height ?? 'medium'" @change="set({ height: val($event) })"><option value="small">{{ t('小') }}</option><option value="medium">{{ t('中') }}</option><option value="large">{{ t('大') }}</option></select></label>
      <button role="switch" :aria-checked="!!(cfg.cumulative)" v-if="['line', 'area'].includes(cfg.type)" class="sw" @click="set({ cumulative: !cfg.cumulative || undefined })"><span>{{ t('累计') }}</span><i class="switch" :class="{ on: cfg.cumulative }" /></button>
      <button role="switch" :aria-checked="!!(cfg.hide_empty === false)" v-if="!isTime && cfg.type !== 'number'" class="sw" @click="set({ hide_empty: cfg.hide_empty === false ? undefined : false })"><span>{{ t('显示空组') }}</span><i class="switch" :class="{ on: cfg.hide_empty === false }" /></button>
    </Popover>
  </div>
</template>

<script lang="ts">
const innerW = () => window.innerWidth
</script>

<style scoped>
.ch { font: 14px/1.5 var(--font); padding: 6px 56px 60px; position: sticky; left: 0; width: 100cqi; }
.ch.inline { padding: 4px 0 10px; position: static; width: auto; }
.bar { display: flex; align-items: center; gap: 4px; height: 36px; } .bar b { font-weight: 550; color: var(--fg-2); font-size: 13px; }
.host { padding: 8px 0; }
svg { display: block; overflow: visible; }
.grid { stroke: var(--line); } .base { stroke: var(--line-2); } .cross { stroke: var(--fg-4); }
text { fill: var(--fg-3); font-size: 12px; } .cat { fill: var(--fg-2); font-size: 13px; } .val { fill: var(--fg-2); font-size: 12px; font-weight: 550; font-variant-numeric: tabular-nums; }
.hit { cursor: pointer; outline: none; }
.leg { display: flex; flex-wrap: wrap; gap: 6px 16px; list-style: none; padding: 10px 0 0; margin: 0; justify-content: center; font-size: 13px; color: var(--fg-2); } .leg li { display: flex; align-items: center; gap: 6px; } .leg i { width: 10px; height: 10px; border-radius: 3px; } .leg .ln { width: 14px; height: 2px; }
.donut { display: flex; align-items: center; justify-content: center; gap: 36px; flex-wrap: wrap; } .donut svg { width: 240px; } .donut path { transition: opacity .12s; }
.mid { fill: var(--fg); font-size: 21px; font-weight: 650; text-anchor: middle; } .sub { text-anchor: middle; font-size: 11px; }
.donut ul { list-style: none; margin: 0; padding: 0; min-width: 220px; } .donut li { display: grid; grid-template-columns: 10px 1fr auto 40px; align-items: center; gap: 9px; height: 30px; padding: 0 8px; border-radius: var(--r-2); cursor: pointer; } .donut li:hover { background: var(--bg-hover); } .donut li i { width: 10px; height: 10px; border-radius: 3px; } .donut small { text-align: right; color: var(--fg-3); } .dimx { opacity: .45; }
.big { display: grid; justify-items: start; gap: 2px; padding: 8px 0 18px; } .big strong { font-size: 46px; font-weight: 650; letter-spacing: -.02em; line-height: 1.15; } .big span { color: var(--fg-3); }
.tw { overflow-x: auto; } table { border-collapse: collapse; min-width: 60%; } th, td { text-align: left; padding: 7px 14px 7px 6px; border-bottom: 1px solid var(--line); } th { color: var(--fg-3); font-weight: 500; font-size: 13px; } .r { text-align: right; } tbody tr { cursor: pointer; } tbody tr:hover { background: var(--bg-hover); }
.ct { position: fixed; z-index: 70; min-width: 120px; max-width: 240px; padding: 8px 11px; border-radius: var(--r-2); background: var(--bg-raise); box-shadow: var(--shadow-2); pointer-events: none; font-size: 13px; } .ct b { font-weight: 500; color: var(--fg-2); } .ct div { display: flex; align-items: center; gap: 7px; } .ct i { width: 12px; height: 3px; border-radius: 2px; flex: none; } .ct span { color: var(--fg-3); }
.dh { display: flex; justify-content: space-between; padding: 10px 13px 6px; } .dl { padding: 0 5px 6px; max-height: 320px; } .dl button { display: flex; align-items: center; gap: 8px; width: 100%; height: 30px; padding: 0 8px; border-radius: var(--r-2); } .dl button:hover { background: var(--bg-hover); }
.kinds { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-bottom: 10px; } .kinds button { display: grid; justify-items: center; gap: 4px; padding: 9px 2px 7px; border: 1px solid var(--line); border-radius: var(--r-2); font-size: 12px; color: var(--fg-2); } .kinds .on { border-color: var(--accent); background: var(--accent-soft); color: var(--accent-text); }
label, .sw { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 33px; width: 100%; } label .input { width: 160px; }
.ch.intile { padding-block: 4px 0; }
@media (max-width: 760px) { .ch { padding-inline: 16px; } }
</style>
