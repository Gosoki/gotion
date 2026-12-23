<script setup lang="ts">
/** 关系图：页面和条目之间谁链接了谁。可以看整个工作区，也可以以某一页、某张表为中心往外看几圈。画在 canvas 上，右边的清单是同一份内容的文字版。 */
import { ArrowDownLeft, ArrowUpRight, Focus, Maximize, Menu as MenuIcon, Minus, PanelLeft, PanelRight, Plus, Search, Waypoints, X } from '@lucide/vue'
import type { Simulation } from 'd3-force'
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { debounce, fuzzy } from '@/lib/util'
import { clickMode, openPage } from '@/store/nav'
import { rec, ws } from '@/store/records'
import { onConnected, onMessage } from '@/store/socket'
import { isMobile, panels, prefs, toastError } from '@/store/ui'
import PageIcon from '@/ui/PageIcon.vue'
import { carry, layout, placeLabels, radius, type Edge, type GraphData, type GraphNode } from './graphLayout'

document.title = `${t('关系图')} · Gotion`
const route = useRoute(), router = useRouter()
const root = computed(() => String(route.query.root ?? '')), depth = computed(() => Math.max(1, Math.min(4, Number(route.query.depth) || 2)))
const setQuery = (q: Record<string, string | undefined>) => router.push({ query: { ...route.query, peek: undefined, as: undefined, ...q } })
const data = shallowRef<GraphData | null>(null), sel = ref(''), q = ref(''), only = ref(''), hover = ref(''), loading = ref(false)
const name = (n: { title: string }) => n.title || t('无标题')
const byId = computed(() => new Map(data.value?.nodes.map((n) => [n.id, n])))

// ── 取数据 ────────────────────────────────────────────────
let sim: Simulation<GraphNode, Edge> | null = null, edges: Edge[] = [], raf = 0, touched = false, asked = 0
async function load(fresh = false) {
  const n = ++asked, id = ws.info?.id
  if (!id) return
  loading.value = true
  try {
    const d = await get<GraphData>(`/workspaces/${id}/graph?depth=${depth.value}${root.value ? `&root=${root.value}` : ''}`)
    if (n !== asked) return
    carry(data.value?.nodes ?? [], d)
    const first = fresh || !data.value?.nodes.length
    sim?.stop()
    ;({ sim, edges } = layout(d))
    data.value = d
    if (!byId.value.has(sel.value)) sel.value = root.value && byId.value.has(root.value) ? root.value : ''
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    sim.tick(first ? (still ? 300 : 90) : 1)  // 先在后台排个大概，免得一打开是一团乱线
    if (still) sim.alpha(0); else if (!first) sim.alpha(0.35)
    if (first) { touched = false; await nextTick(); fit() }
    run()
  } catch (e) { if (n === asked) toastError(e) } finally { if (n === asked) loading.value = false }
}
watch([root, depth, () => ws.info?.id], ([r], [old]) => { if (r !== old) { sel.value = r; only.value = '' } void load(true) })
const soon = debounce(() => void load(), 1500)
onUnmounted(onMessage((m) => { if (m.type === 'links') soon() }))
onUnmounted(onConnected((again) => { if (again) soon() }))

// ── 颜色：条目最多的三张表各一种，其余灰色（再多几种色弱的人就分不清了）。点图例可以单独看一张表 ─────
const slot = new Map<string, number>()  // 颜色跟着表走：换个中心、多几条数据，同一张表还是原来的颜色
const groups = computed(() => {
  const c = new Map<string, number>()
  for (const n of data.value?.nodes ?? []) { const k = n.db ?? (n.row ? '?' : 'page'); c.set(k, (c.get(k) ?? 0) + 1) }
  const l = [...c].filter(([k]) => k !== 'page' && k !== '?').sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([id, n]) => ({ id, n, name: data.value!.dbs[id]!.title || t('无标题'), color: '--s-gray' }))
  const used = new Set(l.map((g) => slot.get(g.id)).filter(Boolean)), free = [1, 2, 3].filter((i) => !used.has(i))
  for (const g of l) {
    if (!slot.has(g.id) && free.length) { const i = free.shift()!; for (const [k, v] of slot) if (v === i) slot.delete(k); slot.set(g.id, i) }
    if (slot.has(g.id)) g.color = `--s${slot.get(g.id)}`
  }
  if (c.has('page')) l.push({ id: 'page', n: c.get('page')!, name: t('页面'), color: '--fg-2' })
  if (c.has('?')) l.push({ id: '?', n: c.get('?')!, name: t('其他表的条目'), color: '--s-gray' })
  return l
})
const colorOf = computed(() => new Map(groups.value.map((g) => [g.id, g.color])))
const groupOf = (n: GraphNode) => n.db ?? (n.row ? '?' : 'page')

// ── 选中、搜索 ─────────────────────────────────────────────
const near = computed(() => { const m = new Map<string, Set<string>>(); for (const [s, x] of data.value?.edges ?? []) { if (!m.has(s)) m.set(s, new Set()); if (!m.has(x)) m.set(x, new Set()); m.get(s)!.add(x); m.get(x)!.add(s) } return m })
const found = computed(() => { const s = q.value.trim(); return s ? data.value?.nodes.map((n) => ({ n, s: fuzzy(s, name(n)) })).filter((x) => x.s >= 0).sort((a, b) => b.s - a.s || b.n.n - a.n.n).map((x) => x.n) ?? [] : null })
/** 要突出的点；null = 都一样 */
const lit = computed<Set<string> | null>(() => {
  const at = hover.value || (sel.value === root.value ? '' : sel.value)  // 刚以它为中心打开时，外圈照常显示
  if (found.value) return new Set(found.value.map((n) => n.id))
  if (at && byId.value.has(at)) return new Set([at, ...(near.value.get(at) ?? [])])
  return only.value ? new Set(data.value!.nodes.filter((n) => groupOf(n) === only.value).map((n) => n.id)) : null
})
const chosen = computed(() => byId.value.get(sel.value))
const rank = (l: GraphNode[]) => l.sort((a, b) => b.n - a.n || name(a).localeCompare(name(b), undefined, { numeric: true }))
const outs = computed(() => rank([...new Set((data.value?.edges ?? []).filter((e) => e[0] === sel.value).map((e) => e[1]))].map((i) => byId.value.get(i)!)))
const ins = computed(() => rank([...new Set((data.value?.edges ?? []).filter((e) => e[1] === sel.value).map((e) => e[0]))].map((i) => byId.value.get(i)!)))
const top = computed(() => (found.value ?? rank([...(data.value?.nodes ?? [])].filter((n) => !only.value || groupOf(n) === only.value))).slice(0, 100))
function choose(id: string, move = false) { sel.value = id; const n = byId.value.get(id); if (move && n) { touched = true; const w = size(); view.x = w.w / 2 - n.x! * view.k; view.y = w.h / 2 - n.y! * view.k } run() }
const center = (id: string) => { q.value = ''; void setQuery({ root: id }) }
const rootName = computed(() => (byId.value.get(root.value)?.title ?? rec.get(root.value)?.title) || t('无标题'))

// ── 画 ───────────────────────────────────────────────────
const cv = ref<HTMLCanvasElement | null>(null), box = ref<HTMLElement | null>(null), view = { x: 0, y: 0, k: 1 }
const size = () => ({ w: box.value?.clientWidth ?? 0, h: box.value?.clientHeight ?? 0 })
let css: CSSStyleDeclaration | null = null
const ink = (v: string) => css!.getPropertyValue(v).trim()
function fit() {
  const l = data.value?.nodes ?? [], { w, h } = size()
  if (!l.length || !w) return
  const xs = l.map((n) => n.x!), ys = l.map((n) => n.y!), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys)
  view.k = Math.max(0.08, Math.min(1.6, (w - 150) / (x1 - x0 || 1), (h - 130) / (y1 - y0 || 1)))
  view.x = w / 2 - (x0 + x1) / 2 * view.k; view.y = h / 2 - (y0 + y1) / 2 * view.k
}
function draw() {
  const c = cv.value, d = data.value, { w, h } = size()
  if (!c || !d) return
  const dpr = devicePixelRatio || 1, g = c.getContext('2d')!
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr) }
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h)
  const L = lit.value, focus = found.value ? '' : hover.value || sel.value, X = (n: GraphNode) => n.x! * view.k + view.x, Y = (n: GraphNode) => n.y! * view.k + view.y
  const grow = Math.max(0.45, Math.min(1.35, view.k ** 0.6)), R = (n: GraphNode) => radius(n) * grow
  const line = (hot: boolean) => {
    g.beginPath()
    for (const e of edges) { const on = !!focus && (e.source.id === focus || e.target.id === focus); if (on === hot) { g.moveTo(X(e.source), Y(e.source)); g.lineTo(X(e.target), Y(e.target)) } }
    g.stroke()
  }
  g.strokeStyle = ink('--fg-4'); g.lineWidth = 1; g.globalAlpha = L ? 0.22 : 0.55; line(false)
  if (focus) { g.strokeStyle = ink('--accent'); g.lineWidth = 1.8; g.globalAlpha = 1; line(true) }
  const colors = new Map([...colorOf.value].map(([k, v]) => [k, ink(v)])), bg = ink('--bg')
  for (const n of d.nodes) {
    const x = X(n), y = Y(n), r = R(n)
    if (x < -r || y < -r || x > w + r || y > h + r) continue
    g.globalAlpha = !L || L.has(n.id) ? 1 : 0.18
    g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fillStyle = colors.get(groupOf(n))!
    if (n.row) g.fill(); else { g.fillStyle = bg; g.fill(); g.strokeStyle = colors.get(groupOf(n))!; g.lineWidth = Math.max(1.5, r * 0.3); g.stroke() }  // 页面是空心圈，条目是实心点
    if (n.id === sel.value || n.id === root.value) { g.beginPath(); g.arc(x, y, r + 4, 0, Math.PI * 2); g.strokeStyle = ink('--accent'); g.lineWidth = 2; g.stroke() }
  }
  g.globalAlpha = 1; g.textAlign = 'center'; g.textBaseline = 'top'
  const fs = 12.5, want = [...d.nodes].filter((n) => (!L || L.has(n.id)) && X(n) > -60 && X(n) < w + 60 && Y(n) > -20 && Y(n) < h).sort((a, b) => Number(b.id === focus) - Number(a.id === focus) || b.n - a.n).slice(0, 400)
  const cut = (s: string) => ([...s].length > 18 ? [...s].slice(0, 17).join('') + '…' : s)
  g.font = `500 ${fs}px ${ink('--font')}`
  const list = want.map((n) => { const s = cut(name(n)), tw = g.measureText(s).width; return { item: { s, n }, box: { x: X(n) - tw / 2 - 3, y: Y(n) + R(n) + 3, w: tw + 6, h: fs + 5 }, force: n.id === focus } })
  g.lineJoin = 'round'
  for (const { item, box: b } of placeLabels(list)) { g.strokeStyle = bg; g.lineWidth = 3.5; g.strokeText(item.s, b.x + b.w / 2, b.y + 1); g.fillStyle = ink(item.n.id === focus ? '--fg' : '--fg-2'); g.fillText(item.s, b.x + b.w / 2, b.y + 1) }
}
/** 还没静下来就一帧一帧往下算；静下来就只画一次，不空转。 */
function run() {
  cancelAnimationFrame(raf)
  raf = requestAnimationFrame(() => { if (sim && sim.alpha() > 0.012) { sim.tick(); if (!touched) fit(); draw(); run() } else draw() })
}
watch([lit, sel, only, colorOf], () => run())

// ── 鼠标、触摸 ─────────────────────────────────────────────
const at = (e: { clientX: number; clientY: number }) => { const r = cv.value!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top } }
function pick(p: { x: number; y: number }, slack = 4): GraphNode | null {
  let best: GraphNode | null = null, bd = Infinity
  for (const n of data.value?.nodes ?? []) { const dd = Math.hypot(n.x! * view.k + view.x - p.x, n.y! * view.k + view.y - p.y) - radius(n) * Math.max(0.45, Math.min(1.35, view.k ** 0.6)); if (dd < slack && dd < bd) { bd = dd; best = n } }
  return best
}
function zoom(f: number, p = { x: size().w / 2, y: size().h / 2 }) { touched = true; const k = Math.max(0.08, Math.min(5, view.k * f)); view.x = p.x - (p.x - view.x) * k / view.k; view.y = p.y - (p.y - view.y) * k / view.k; view.k = k; run() }
const fingers = new Map<number, { x: number; y: number }>()
let grab: { n: GraphNode | null; x: number; y: number; moved: boolean } | null = null, lastTap = { id: '', t: 0 }
function down(e: PointerEvent) {
  if (e.button) return
  const p = at(e)
  cv.value!.setPointerCapture(e.pointerId); fingers.set(e.pointerId, p)
  if (fingers.size === 1) grab = { n: pick(p, e.pointerType === 'mouse' ? 4 : 14), ...p, moved: false }
}
function move(e: PointerEvent) {
  const p = at(e), old = fingers.get(e.pointerId)
  if (!old) { const n = pick(p); hover.value = n?.id ?? ''; cv.value!.style.cursor = n ? 'pointer' : 'grab'; return }
  if (fingers.size === 2) {  // 双指缩放
    const o = [...fingers].find(([k]) => k !== e.pointerId)![1], a = Math.hypot(old.x - o.x, old.y - o.y), b = Math.hypot(p.x - o.x, p.y - o.y)
    fingers.set(e.pointerId, p); if (grab) grab.moved = true; if (a) zoom(b / a, { x: (p.x + o.x) / 2, y: (p.y + o.y) / 2 })
    return
  }
  fingers.set(e.pointerId, p)
  if (!grab || (!grab.moved && Math.hypot(p.x - grab.x, p.y - grab.y) < 4)) return
  grab.moved = touched = true
  if (grab.n) { grab.n.fx = (p.x - view.x) / view.k; grab.n.fy = (p.y - view.y) / view.k; if (sim && sim.alpha() < 0.15) sim.alpha(0.15) } else { view.x += p.x - old.x; view.y += p.y - old.y }
  run()
}
function up(e: PointerEvent) {
  fingers.delete(e.pointerId)
  const g = grab
  if (!g || fingers.size) return
  grab = null
  if (g.n && g.moved) { g.n.fx = g.n.fy = null; return }
  if (g.moved || e.type === 'pointercancel') return
  const id = g.n?.id ?? '', twice = id && lastTap.id === id && Date.now() - lastTap.t < 400
  lastTap = { id, t: Date.now() }
  if (twice) openPage(id, clickMode(e, 'side')); else { q.value = ''; sel.value = id; if (!id) only.value = '' }
}
function wheel(e: WheelEvent) { e.preventDefault(); zoom(Math.exp(-(e.deltaMode ? e.deltaY * 20 : e.deltaY) * (e.ctrlKey ? 0.01 : 0.0022)), at(e)) }
function keys(e: KeyboardEvent) {
  const s = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key]
  if (s) { touched = true; view.x += s[0]!; view.y += s[1]!; run() } else if (e.key === '+' || e.key === '=') zoom(1.25); else if (e.key === '-') zoom(0.8); else if (e.key === '0') { touched = false; fit(); run() } else if (e.key === 'Escape') { sel.value = ''; only.value = '' } else return
  e.preventDefault()
}

const showList = ref(!isMobile.value)
let ro: ResizeObserver | null = null, mo: MutationObserver | null = null
onMounted(() => {
  css = getComputedStyle(document.documentElement)
  ro = new ResizeObserver(() => { if (!touched) fit(); draw() }); ro.observe(box.value!)
  mo = new MutationObserver(() => draw()); mo.observe(document.documentElement, { attributes: true })  // 换主题后重新取色
  sel.value = root.value
  void load(true)
})
onUnmounted(() => { ro?.disconnect(); mo?.disconnect(); cancelAnimationFrame(raf); sim?.stop() })
</script>

<template>
  <div class="gr">
    <header>
      <button v-if="isMobile" class="icon-btn" :aria-label="t('打开侧边栏')" @click="panels.sidebarMobile = true"><MenuIcon :size="19" /></button><button v-else-if="!prefs.sidebarOpen" class="icon-btn" :aria-label="t('展开侧边栏')" @click="prefs.sidebarOpen = true"><PanelLeft :size="17" /></button>
      <h1>{{ t('关系图') }}</h1>
      <template v-if="root">
        <span class="chip"><Focus :size="14" /><span class="ellipsis">{{ rootName }}</span><button :aria-label="t('看整个工作区')" :title="t('看整个工作区')" @click="setQuery({ root: undefined, depth: undefined })"><X :size="14" /></button></span>
        <label class="dep"><span>{{ t('往外') }}</span><select class="input sm" :value="depth" @change="setQuery({ depth: ($event.target as HTMLSelectElement).value })"><option v-for="n in 4" :key="n" :value="n">{{ t('{n} 圈', { n }) }}</option></select></label>
      </template>
      <span class="grow" />
      <label class="find"><Search :size="15" class="dimmer" /><input v-model="q" class="input" type="search" :placeholder="t('按名称查找…')" :aria-label="t('按名称查找…')" @keydown.enter="found?.[0] && (choose(found[0].id, true), q = '')" @keydown.esc="q = ''"></label>
      <button class="icon-btn" :class="{ on: showList }" :aria-label="t('清单')" :aria-pressed="showList" @click="showList = !showList"><PanelRight :size="17" /></button>
    </header>
    <div v-if="data?.nodes.length" class="legend scroll"><button v-for="g in groups" :key="g.id" :aria-pressed="only === g.id" :class="{ on: only === g.id, off: only && only !== g.id }" @click="only = only === g.id ? '' : g.id; sel = ''"><i class="dot" :class="{ ring: g.id === 'page' }" :style="{ '--c': `var(${g.color})` }" /><span class="ellipsis">{{ g.name }}</span><small>{{ g.n }}</small></button></div>
    <div class="body">
      <div ref="box" class="map">
        <canvas ref="cv" tabindex="0" role="application" :aria-label="t('关系图：方向键移动，加减号缩放。旁边的清单里有同样的内容')" @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="up" @pointerleave="hover = ''" @wheel="wheel" @keydown="keys" />
        <p v-if="data?.more" class="more">{{ t('链接太多，只画出最主要的 {n} 个', { n: data.nodes.length }) }}</p>
        <div v-if="data && data.nodes.length < 2 && !loading" class="empty"><Waypoints :size="34" /><b>{{ root ? t('这一页还没有和别的页面相连') : t('还没有任何链接') }}</b><span>{{ t('在正文或表格的文字里输入 @ 或 [[，选一个页面，两者就连起来了') }}</span></div>
        <div class="zoom"><button class="icon-btn" :aria-label="t('放大')" @click="zoom(1.3)"><Plus :size="16" /></button><button class="icon-btn" :aria-label="t('缩小')" @click="zoom(1 / 1.3)"><Minus :size="16" /></button><button class="icon-btn" :aria-label="t('缩放到全部')" :title="t('缩放到全部')" @click="touched = false; fit(); run()"><Maximize :size="15" /></button></div>
      </div>
      <aside v-if="showList && data?.nodes.length" class="scroll">
        <template v-if="chosen && !found">
          <div class="who"><PageIcon :icon="chosen.icon" :kind="chosen.kind" :size="22" /><b>{{ name(chosen) }}</b><button class="icon-btn" :aria-label="t('取消选中')" @click="sel = ''"><X :size="15" /></button></div>
          <div class="acts"><button class="btn sm" @click="openPage(chosen.id, clickMode($event, 'side'))">{{ t('打开') }}</button><button v-if="chosen.id !== root" class="btn sm" @click="center(chosen.id)">{{ t('以它为中心') }}</button></div>
          <section v-if="outs.length"><h2><ArrowUpRight :size="14" />{{ t('它链接到') }}<small>{{ outs.length }}</small></h2><button v-for="n in outs" :key="n.id" class="ln" @click="choose(n.id, true)"><PageIcon v-if="n.icon" :icon="n.icon" :size="17" /><i v-else class="dot" :class="{ ring: !n.row }" :style="{ '--c': `var(${colorOf.get(groupOf(n))})` }" /><span class="ellipsis">{{ name(n) }}</span></button></section>
          <section v-if="ins.length"><h2><ArrowDownLeft :size="14" />{{ t('链接到它的') }}<small>{{ ins.length }}</small></h2><button v-for="n in ins" :key="n.id" class="ln" @click="choose(n.id, true)"><PageIcon v-if="n.icon" :icon="n.icon" :size="17" /><i v-else class="dot" :class="{ ring: !n.row }" :style="{ '--c': `var(${colorOf.get(groupOf(n))})` }" /><span class="ellipsis">{{ name(n) }}</span></button></section>
        </template>
        <section v-else><h2>{{ found ? t('找到 {n} 个', { n: found.length }) : t('链接最多的') }}</h2><button v-for="n in top" :key="n.id" class="ln" @click="choose(n.id, true); q = ''"><PageIcon v-if="n.icon" :icon="n.icon" :size="17" /><i v-else class="dot" :class="{ ring: !n.row }" :style="{ '--c': `var(${colorOf.get(groupOf(n))})` }" /><span class="ellipsis">{{ name(n) }}</span><small>{{ n.n }}</small></button></section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.gr { height: 100%; display: flex; flex-direction: column; background: var(--bg); }
header { display: flex; align-items: center; gap: 10px; min-height: 52px; padding: 8px 14px; border-bottom: 1px solid var(--line); } h1 { font-size: 16px; font-weight: 650; white-space: nowrap; } .grow { flex: 1; }
.chip { display: flex; align-items: center; gap: 6px; min-width: 0; max-width: 260px; height: 30px; padding: 0 5px 0 10px; border-radius: 15px; background: var(--accent-soft); color: var(--accent-text); font-weight: 500; } .chip button { display: grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; flex: none; } .chip button:hover { background: var(--bg-hover); }
.dep { display: flex; align-items: center; gap: 6px; color: var(--fg-3); white-space: nowrap; } .dep select { width: auto; padding-right: 26px; }
.find { position: relative; flex: 0 1 230px; min-width: 90px; } .find svg { position: absolute; left: 10px; top: 50%; translate: 0 -50%; } .find .input { width: 100%; padding-left: 32px; }
.body { flex: 1; min-height: 0; display: flex; } .map { position: relative; flex: 1; min-width: 0; overflow: hidden; } canvas { position: absolute; inset: 0; width: 100%; height: 100%; touch-action: none; cursor: grab; } canvas:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.legend { display: flex; gap: 4px; flex: none; padding: 6px 12px; overflow-x: auto; scrollbar-width: none; border-bottom: 1px solid var(--line); } .legend button { display: flex; align-items: center; gap: 7px; flex: none; max-width: 220px; height: 30px; padding: 0 10px; border-radius: 15px; } .legend button:hover, .legend .on { background: var(--bg-hover); } .legend .off { opacity: .55; }
.dot { width: 11px; height: 11px; border-radius: 50%; background: var(--c); flex: none; } .dot.ring { background: none; border: 2.5px solid var(--c); } .ln .dot { margin: 0 3px; } .legend small, .ln small, h2 small { color: var(--fg-3); font-size: 13px; font-weight: 400; font-variant-numeric: tabular-nums; } .ln small, h2 small { margin-left: auto; padding-left: 8px; }
.zoom { position: absolute; right: 12px; bottom: 12px; display: flex; flex-direction: column; padding: 3px; border-radius: var(--r-3); background: var(--bg-raise); box-shadow: var(--shadow-2); }
.more { position: absolute; top: 12px; left: 50%; translate: -50% 0; margin: 0; padding: 5px 12px; border-radius: 14px; background: var(--bg-raise); box-shadow: var(--shadow-2); color: var(--fg-2); }
.empty { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; padding: 0 30px 60px; text-align: center; color: var(--fg-3); pointer-events: none; } .empty b { font-size: 16px; font-weight: 600; color: var(--fg); }
aside { width: 280px; flex: none; border-left: 1px solid var(--line); padding: 14px 12px 40px; } .who { display: flex; align-items: flex-start; gap: 8px; } .who b { flex: 1; min-width: 0; font-size: 16px; font-weight: 650; line-height: 1.35; overflow-wrap: anywhere; } .who .icon-btn { margin: -3px -3px 0 0; } .acts { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 4px; }
section { margin-top: 14px; } h2 { display: flex; align-items: center; gap: 6px; margin: 0 0 4px; padding: 0 8px; font-size: 13px; font-weight: 600; color: var(--fg-3); } .ln { display: flex; align-items: center; gap: 8px; width: 100%; padding: 6px 8px; border-radius: var(--r-2); text-align: left; } .ln:hover { background: var(--bg-hover); }
@media (max-width: 760px) { header { flex-wrap: wrap; } .chip { order: 2; max-width: none; flex: 1 1 200px; } .dep { order: 2; } .body { flex-direction: column; } aside { width: auto; max-height: 42%; border-left: 0; border-top: 1px solid var(--line); } .ln { padding: 9px 8px; } .find { flex: 1 1 110px; } header .grow { display: none; } }
</style>
