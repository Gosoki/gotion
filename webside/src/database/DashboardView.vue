<script setup lang="ts">
/** 仪表盘：把多张表的视图拼在一页。12 格一行，拖标题换位置，拖边缘改大小；共同筛选一次作用到所有相关组件。 */
import { ChevronDown, Copy, GripVertical, LayoutDashboard, PencilRuler, Plus, Trash2, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { newId, shortId } from '@/lib/ids'
import { dbs, dbState, dbViews, liveProps, type DbState } from '@/store/records'
import { commit } from '@/store/tx'
import { isMobile, openMenu, toastError, type MenuItem } from '@/store/ui'
import { loadDatabase, page, pageTitle, viewLabel } from '@/store/workspace'
import type { FilterRule, Op, Prop, ViewConfig, ViewType, Widget } from '@/types'
import PagePicker from '@/ui/PagePicker.vue'
import Popover from '@/ui/Popover.vue'
import DashTile from './DashTile.vue'
import { defaultConfig, useDb } from './ctx'
import { isActive, kindOf, opLabel, OPS, options } from './engine'
import FilterValue from './FilterValue.vue'
import { PROP_ICONS, VIEW_ICONS } from './icons'
import { ruleText } from './ruleText'

defineProps<{ comments: Record<string, number> }>()
const db = useDb(), root = ref<HTMLElement | null>(null)
const widgets = computed(() => db.config.value.widgets ?? []), editing = ref(false), edit = computed(() => editing.value && db.structural.value)
const COLS = 12, GAP = 14, MIN_H = 120
const save = (l: Widget[], label = t('调整仪表盘'), ops: Op[] = []) => { if (ops.length) void commit([...ops, { op: 'view.update', id: db.view.value!.id, set: { config: { widgets: l } } }], { label }); else db.set({ widgets: l }, label) }

/** 按宽度排成行：同一行的组件一样高 */
const live = ref<Widget[] | null>(null), list = computed(() => live.value ?? widgets.value)
const rows = computed(() => { const out: Widget[][] = []; let used = COLS; for (const w of list.value) { if (used + w.w > COLS) { out.push([]); used = 0 } out.at(-1)!.push(w); used += w.w } return out })
const rowOf = (id: string) => rows.value.find((r) => r.some((w) => w.id === id)) ?? []
/** 行尾只剩一点空时由最后一个补满，看着整齐 */
const spanOf = (w: Widget) => { const r = rowOf(w.id), free = COLS - r.reduce((n, x) => n + x.w, 0); return w.w + (r.at(-1)?.id === w.id && free <= 3 ? free : 0) }
const heightOf = (w: Widget) => isMobile.value ? w.h : Math.max(...rowOf(w.id).map((x) => x.h))

// ── 添加 ─────────────────────────────────────────────────
type Pick = { type: ViewType; chart?: string }
const KINDS: (Pick & { label: () => string; w: number; h: number })[] = [
  { type: 'chart', chart: 'number', label: () => t('数字'), w: 3, h: 150 }, { type: 'chart', chart: 'bar', label: () => t('柱状图'), w: 6, h: 320 }, { type: 'chart', chart: 'line', label: () => t('折线图'), w: 6, h: 320 }, { type: 'chart', chart: 'donut', label: () => t('环形图'), w: 6, h: 320 },
  ...(['table', 'list', 'board', 'calendar', 'timeline', 'gallery', 'map', 'feed'] as ViewType[]).map((type) => ({ type, label: () => viewLabel(type), w: ['table', 'board', 'timeline', 'calendar'].includes(type) ? 12 : 6, h: type === 'list' ? 320 : 420 })),
]
const picking = ref<Element | null>(null)
const kindMenu = (el: Element, id: string) => openMenu(el, [{ title: pageTitle(page(id)) }, ...KINDS.map((k): MenuItem => ({ icon: VIEW_ICONS[k.type], label: k.label(), run: () => void add(id, k) })), ...(id === db.id ? [{ divider: true }, { icon: Plus, label: t('来自其他数据库…'), run: () => { picking.value = el } }] : [])], { width: 220 })
async function add(id: string, k: (typeof KINDS)[number]) {
  try { await loadDatabase(id) } catch (e) { toastError(e); return }
  const d = dbState(id), props = liveProps(d), wid = newId(), dt = props.find((p) => p.type === 'date' || p.type === 'created_time')
  const cfg: ViewConfig = k.chart ? { chart: { ...defaultConfig('chart', props).chart, type: k.chart, ...(k.chart === 'line' && dt ? { x: dt.id, by: 'month' } : {}) } } : defaultConfig(k.type, props)
  editing.value = true
  save([...widgets.value, { id: wid, db: id, w: k.w, h: k.h }], t('添加组件'), [{ op: 'view.create', id: newId(), database_id: id, host_id: wid, name: k.label(), type: k.type, config: cfg, position: 'V' }])
}
/** 第一次打开：按这张表现有的内容给一套能直接用的 */
async function starter() {
  const props = db.props.value, st = props.find((p) => p.type === 'status' || p.type === 'select'), num = props.find((p) => p.type === 'number'), ops: Op[] = [], l: Widget[] = []
  const put = (w: number, h: number, name: string, type: ViewType, config: ViewConfig) => { const id = newId(); l.push({ id, db: db.id, w, h }); ops.push({ op: 'view.create', id: newId(), database_id: db.id, host_id: id, name, type, config, position: 'V' }) }
  put(3, 150, t('总数'), 'chart', { chart: { type: 'number', y: 'count' } })
  if (num) put(3, 150, num.name, 'chart', { chart: { type: 'number', y: num.id, fn: 'sum' } })
  if (st) { put(num ? 6 : 9, 300, st.name, 'chart', { chart: { type: 'hbar', x: st.id, y: 'count' } }) }
  put(12, 380, t('最近更新'), 'table', { sorts: [] })
  editing.value = true
  save(l, t('添加组件'), ops)
}
function copy(w: Widget) {
  const id = newId(), i = widgets.value.findIndex((x) => x.id === w.id)
  save([...widgets.value.slice(0, i + 1), { ...w, id }, ...widgets.value.slice(i + 1)], t('复制组件'), dbViews(dbState(w.db), w.id).map((v) => ({ op: 'view.create', id: newId(), database_id: w.db, host_id: id, name: v.name, type: v.type, config: v.config, position: v.position })))
}
const remove = (w: Widget) => save(widgets.value.filter((x) => x.id !== w.id), t('移除组件'))

// ── 拖动与缩放 ───────────────────────────────────────────
const moving = ref('')
function track(e: PointerEvent, on: (m: PointerEvent) => void, done: () => void) {
  e.preventDefault()
  const up = () => { removeEventListener('pointermove', on); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); done() }
  addEventListener('pointermove', on)
  addEventListener('pointerup', up)
  addEventListener('pointercancel', up)
}
const finish = () => { const l = live.value; moving.value = ''; live.value = null; if (l && JSON.stringify(l) !== JSON.stringify(widgets.value)) save(l) }
function grab(e: PointerEvent, w: Widget) {
  if (e.button) return
  moving.value = w.id
  track(e, (m) => {
    const el = document.elementFromPoint(m.clientX, m.clientY)?.closest<HTMLElement>('[data-w]'), over = el?.dataset.w
    if (!over || over === w.id || !root.value?.contains(el)) return
    const b = el.getBoundingClientRect(), after = m.clientX > b.left + b.width / 2, l = list.value.filter((x) => x.id !== w.id)
    l.splice(l.findIndex((x) => x.id === over) + (after ? 1 : 0), 0, w)
    if (l.map((x) => x.id).join() !== list.value.map((x) => x.id).join()) live.value = l
  }, finish)
}
function resize(e: PointerEvent, w: Widget, axis: 'w' | 'h') {
  if (e.button) return
  const x = e.clientX, y = e.clientY, unit = (root.value!.querySelector('.grid')!.clientWidth + GAP) / COLS, from = spanOf(w), h = heightOf(w), row = new Set(rowOf(w.id).map((o) => o.id))
  track(e, (m) => {
    live.value = widgets.value.map((o) => (axis === 'w' ? (o.id === w.id ? { ...o, w: Math.max(2, Math.min(COLS, Math.round(from + (m.clientX - x) / unit))) } : o) : row.has(o.id) ? { ...o, h: Math.max(MIN_H, Math.round((h + m.clientY - y) / 10) * 10) } : o))
  }, finish)
}
function nudge(e: KeyboardEvent, w: Widget) {
  const i = widgets.value.indexOf(w), d = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0
  if (!d || i + d < 0 || i + d >= widgets.value.length) return
  e.preventDefault()
  const l = [...widgets.value]
  l.splice(i, 1)
  l.splice(i + d, 0, w)
  save(l)
}

// ── 共同筛选 ─────────────────────────────────────────────
type Global = FilterRule & { db: string }
const globals = computed<Global[]>(() => db.config.value.globals ?? []), at = ref<{ el: Element; id: string } | null>(null), bar = ref<HTMLElement | null>(null)
const setGlobals = (l: Global[]) => db.set({ globals: l.length ? l : undefined }, t('调整筛选'))
const propOf = (g: Global) => dbs.get(g.db)?.props.get(g.prop), picked = computed(() => globals.value.find((g) => g.id === at.value?.id))
const updG = (x: Partial<Global>) => setGlobals(globals.value.map((g) => (g.id === at.value!.id ? { ...g, ...x } : g)))
const NOT = new Set(['button', 'relation', 'rollup', 'formula', 'page_ref', 'backlinks', 'files'])
const same = (a: Prop, b: Prop) => a.name.trim().toLowerCase() === b.name.trim().toLowerCase() && kindOf(a) === kindOf(b)
function addGlobal(e: MouseEvent) {
  const el = e.currentTarget as Element, seen: { d: string; p: Prop; n: number }[] = []
  for (const id of new Set(widgets.value.map((w) => w.db))) for (const x of liveProps(dbState(id))) { if (NOT.has(x.type)) continue; const hit = seen.find((s) => same(s.p, x)); if (hit) hit.n++; else seen.push({ d: id, p: x, n: 1 }) }
  openMenu(e, seen.sort((a, b) => b.n - a.n).map(({ d, p, n }): MenuItem => ({ icon: PROP_ICONS[p.type], label: p.name, hint: n > 1 ? t('{n} 张表', { n }) : '', run: () => {
    const g: Global = { id: shortId(), db: d, prop: p.id, op: OPS[kindOf(p)][0]!, ...(kindOf(p) === 'check' ? { value: true } : {}) }
    setGlobals([...globals.value, g])
    setTimeout(() => { at.value = { el: bar.value?.querySelector(`[data-g="${g.id}"]`) ?? el, id: g.id! } }, 40)
  } })), { search: t('按哪个属性筛选…') })
}
const opMenu = (e: MouseEvent, g: Global) => { const k = kindOf(propOf(g)!); openMenu(e, OPS[k].map((o) => ({ label: opLabel(o, k), checked: g.op === o, run: () => updG({ op: o, ...((o === 'within') !== (g.op === 'within') || (o === 'between') !== (g.op === 'between') ? { value: o === 'within' ? { dir: 'this', unit: 'week', n: 1 } : undefined } : {}) }) }))) }
/** 折算到某张表：找同名同类的属性，选项按名字对应 */
function rules(d: DbState): FilterRule[] {
  return globals.value.flatMap((g): FilterRule[] => {
    const src = propOf(g), p = src && (d.id === g.db ? src : liveProps(d).find((x) => same(x, src)))
    if (!src || !p || !isActive(g)) return []
    if (p === src || !['select', 'status', 'multi_select'].includes(src.type) || g.value === undefined) return [{ ...g, prop: p.id }]
    const names = new Map(options(src).map((o) => [o.id, o.name.toLowerCase()])), v = (Array.isArray(g.value) ? g.value : [g.value]).flatMap((x: string) => (x.startsWith('group:') ? [x] : options(p).filter((o) => o.name.toLowerCase() === names.get(x)).map((o) => o.id)))
    return [{ ...g, prop: p.id, value: v.length ? v : ['~none'] }]
  })
}
defineExpose({ insertRow: () => db.create({ open: true }) })
</script>

<template>
  <div ref="root" class="dash" :class="{ inline: !db.full, edit }">
    <div v-if="widgets.length" ref="bar" class="top">
      <button v-for="g in globals" :key="g.id" :data-g="g.id" class="chip" :class="{ on: isActive(g) }" @click="at = { el: $event.currentTarget as Element, id: g.id! }"><component :is="PROP_ICONS[propOf(g)?.type ?? 'text']" :size="13" /><span class="ellipsis">{{ ruleText(g, propOf(g)) }}</span><ChevronDown :size="12" /></button>
      <button class="chip add" @click="addGlobal"><Plus :size="13" />{{ t('筛选全部组件') }}</button>
      <button v-if="db.isLocal.value" class="chip add" @click="db.resetLocal()">{{ t('还原（仅影响你自己）') }}</button>
      <span class="grow" />
      <template v-if="db.structural.value && !isMobile"><button v-if="edit" class="btn sm" @click="kindMenu($event.currentTarget as Element, db.id)"><Plus :size="14" />{{ t('添加组件') }}</button><button class="btn sm" :class="edit ? 'primary' : 'ghost'" :aria-pressed="edit" @click="editing = !editing"><PencilRuler v-if="!edit" :size="14" />{{ edit ? t('完成') : t('编辑布局') }}</button></template>
    </div>
    <div v-if="!widgets.length" class="empty"><LayoutDashboard :size="30" :stroke-width="1.4" /><b>{{ t('把几张表的重点放到一页') }}</b><span>{{ t('数字、图表、清单都可以，数据来自任何数据库。') }}</span><div v-if="db.structural.value" class="row"><button class="btn primary" @click="starter">{{ t('按这张表自动生成') }}</button><button class="btn" @click="kindMenu($event.currentTarget as Element, db.id)"><Plus :size="14" />{{ t('自己添加') }}</button></div></div>
    <TransitionGroup tag="div" name="mv" class="grid">
      <section v-for="w in list" :key="w.id" :data-w="w.id" class="w" :class="{ moving: moving === w.id }" :style="{ '--w': spanOf(w), height: heightOf(w) + 'px' }">
        <DashTile v-if="page(w.db)" :widget="w" :editable="db.structural.value || db.writable.value" :rules="rules" />
        <div v-else class="empty"><span>{{ page(w.db) === null ? t('数据库已删除，或你没有访问权限') : '…' }}</span></div>
        <template v-if="edit">
          <div class="hd"><button class="icon-btn sm" :aria-label="t('移动组件，左右方向键也可以')" style="cursor: grab" @pointerdown="grab($event, w)" @keydown="nudge($event, w)"><GripVertical :size="15" /></button><button class="icon-btn sm" :aria-label="t('复制组件')" @click="copy(w)"><Copy :size="14" /></button><button class="icon-btn sm" :aria-label="t('移除组件')" @click="remove(w)"><Trash2 :size="14" /></button></div>
          <i class="rx" @pointerdown="resize($event, w, 'w')" /><i class="ry" @pointerdown="resize($event, w, 'h')" />
        </template>
      </section>
    </TransitionGroup>
    <PagePicker v-if="picking" :anchor="picking" kind="database" @close="picking = null" @pick="(id) => { const el = picking!; picking = null; kindMenu(el, id) }" />
    <Popover v-if="at && picked && propOf(picked)" :anchor="at.el" :width="290" pad @close="at = null">
      <div class="col">
        <div class="row"><span class="dim ellipsis">{{ propOf(picked)!.name }}</span><button class="btn sm ghost" @click="opMenu($event, picked)">{{ opLabel(picked.op, kindOf(propOf(picked)!)) }}<ChevronDown :size="12" /></button><span class="grow" /><button class="icon-btn sm" :aria-label="t('删除筛选')" @click="setGlobals(globals.filter((g) => g.id !== at!.id)); at = null"><X :size="15" /></button></div>
        <FilterValue :prop="propOf(picked)!" :rule="picked" autofocus @change="updG({ value: $event })" />
        <p class="hint">{{ t('对所有带「{name}」属性的组件生效，选项按名字对应。', { name: propOf(picked)!.name }) }}</p>
      </div>
    </Popover>
  </div>
</template>

<style scoped>
.dash { font: 14px/1.5 var(--font); padding: 6px 56px 60px; position: sticky; left: 0; width: 100cqi; } .dash.inline { padding: 4px 0 12px; position: static; width: auto; }
.top { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 4px 0 10px; }
.chip { display: inline-flex; align-items: center; gap: 5px; height: 26px; max-width: 280px; padding: 0 10px; border-radius: 13px; border: 1px solid var(--line-2); font-size: 13px; color: var(--fg-2); } .chip:hover { background: var(--bg-hover); } .chip.on { background: var(--accent-soft); color: var(--accent-text); border-color: transparent; } .chip.add { border-color: transparent; color: var(--fg-3); }
.grid { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 14px; }
.w { position: relative; grid-column: span var(--w); min-width: 0; border-radius: var(--r-3); box-shadow: 0 0 0 1px var(--line), var(--shadow-1); }
.w > .empty { height: 100%; }
.edit .w { box-shadow: 0 0 0 1px var(--line-2), var(--shadow-1); user-select: none; } .moving { opacity: .55; box-shadow: 0 0 0 2px var(--accent) !important; }
.mv-move { transition: transform .18s ease; }
.hd { position: absolute; z-index: 9; top: -13px; right: 12px; display: flex; padding: 1px; border-radius: var(--r-2); background: var(--bg-raise); box-shadow: 0 0 0 1px var(--line-2), var(--shadow-1); }
.rx, .ry { position: absolute; z-index: 9; touch-action: none; } .rx { top: 12px; bottom: 12px; right: -9px; width: 14px; cursor: ew-resize; } .ry { left: 12px; right: 12px; bottom: -9px; height: 14px; cursor: ns-resize; }
.rx::after, .ry::after { content: ""; position: absolute; border-radius: 2px; background: var(--line-2); transition: background .12s; } .rx::after { left: 5px; top: calc(50% - 18px); width: 4px; height: 36px; } .ry::after { top: 5px; left: calc(50% - 18px); height: 4px; width: 36px; } .rx:hover::after, .ry:hover::after { background: var(--accent); }
.empty .row { justify-content: center; margin-top: 8px; }
.hint { margin-top: 8px; }
@media (max-width: 760px) { .dash { padding-inline: 14px; } .w { grid-column: span 12; } }
@media print { .hd, .rx, .ry { display: none; } }
</style>
