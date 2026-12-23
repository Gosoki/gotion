<script setup lang="ts">
/** 地图：有坐标的条目落点，挤在一起时合并；拖动改位置，搜索或在图上右键直接新建；没有坐标的收在「待定位」里。 */
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { ArrowUpRight, Copy, LoaderCircle, LocateFixed, MapPin, MapPinOff, Maximize, Minus, Plus, Search, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { coordText, located, parseCoord, placeName, type Place, type Spot } from '@/lib/geo'
import { t } from '@/lib/i18n'
import { copyText } from '@/lib/util'
import { mapLink, searchPlace, whereIs } from '@/store/places'
import { rec } from '@/store/records'
import { session } from '@/store/session'
import { asRow } from '@/store/sources'
import { openMenu, toast, toastError } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'
import Card from './Card.vue'
import { useDb } from './ctx'
import { isDone } from './engine'
import { rowMenu } from './rowMenu'
import { isEditable, setValue } from './values'

const p = defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config
const prop = computed(() => (c.value.place ? db.d.props.get(c.value.place) : db.props.value.find((x) => x.type === 'place')))
const at = (r: Page) => (prop.value ? (r.props?.[prop.value.id] as Place | undefined) : undefined)
const spots = computed(() => db.rows.value.flatMap((r) => { const v = at(r); return located(v) ? [{ r, v }] : [] })), lost = computed(() => db.rows.value.filter((r) => !located(at(r))))
const status = computed(() => db.props.value.find((x) => x.type === 'status'))

// ── 底图 ─────────────────────────────────────────────────
const box = ref<HTMLElement | null>(null), map = shallowRef<L.Map>(), pane = shallowRef<HTMLElement>(), tick = ref(0), zooming = ref(false)
const memo = computed(() => `gotion:map:${db.view.value?.id}`)
let ro: ResizeObserver | undefined, fitted = false
function fit(anim = true) {
  if (!map.value || !spots.value.length) return
  map.value.fitBounds(L.latLngBounds(spots.value.map((s) => [s.v.lat, s.v.lng])), { padding: [56, 56], maxZoom: 15, animate: anim })
}
onMounted(() => {
  const m = L.map(box.value!, { zoomControl: false, attributionControl: false, worldCopyJump: true, minZoom: 2, maxZoom: 19, center: [25, 110], zoom: 2 })
  L.tileLayer(session.map.tiles, { maxZoom: 19 }).addTo(m)
  pane.value = m.createPane('pins')
  pane.value.classList.add('leaflet-zoom-hide')  // 缩放动画期间先藏起来，结束后按新位置出现
  pane.value.style.zIndex = '620'
  try { const s = JSON.parse(localStorage.getItem(memo.value) ?? 'null'); if (s) { m.setView([s[0], s[1]], s[2], { animate: false }); fitted = true } } catch { /* 存坏了就当没有 */ }
  m.on('zoomstart', () => { zooming.value = true; picked.value = '' })
  m.on('zoomend', () => { zooming.value = false })
  m.on('moveend', () => { tick.value++; const x = m.getCenter(); localStorage.setItem(memo.value, JSON.stringify([x.lat, x.lng, m.getZoom()])) })
  m.on('click', () => { picked.value = '' })
  m.on('contextmenu', (e) => here(e.latlng, e.originalEvent))
  map.value = m
  ro = new ResizeObserver(() => { m.invalidateSize({ animate: false }); tick.value++ })
  ro.observe(box.value!)
})
onBeforeUnmount(() => { ro?.disconnect(); map.value?.remove() })
watch([() => spots.value.length > 0, map], ([has]) => { if (has && map.value && !fitted) { fitted = true; void nextTick(() => fit(false)) } }, { immediate: true })
watch(() => prop.value?.id, (a, b) => { if (b && a) fit() })

// ── 落点 ─────────────────────────────────────────────────
interface Pin { key: string; x: number; y: number; rows: Page[]; one?: { r: Page; v: Spot } }
const CELL = 46
const pins = computed<Pin[]>(() => {
  void tick.value
  const m = map.value
  if (!m || zooming.value) return []
  const z = m.getZoom(), size = m.getSize(), pad = 80, cells = new Map<string, { x: number; y: number; l: { r: Page; v: Spot }[] }>(), out: Pin[] = []
  for (const s of spots.value) {
    const q = m.latLngToContainerPoint([s.v.lat, s.v.lng])
    if (q.x < -pad || q.y < -pad || q.x > size.x + pad || q.y > size.y + pad) continue
    // 按世界坐标分格，平移地图时分组不变
    const w = m.project([s.v.lat, s.v.lng], z), k = `${Math.floor(w.x / CELL)}:${Math.floor(w.y / CELL)}`, g = cells.get(k) ?? { x: 0, y: 0, l: [] }
    g.x += q.x; g.y += q.y; g.l.push(s); cells.set(k, g)
  }
  for (const [k, g] of cells) {
    const q = m.containerPointToLayerPoint([g.x / g.l.length, g.y / g.l.length])
    out.push(g.l.length === 1 ? { key: g.l[0]!.r.id, x: q.x, y: q.y, rows: [g.l[0]!.r], one: g.l[0] } : { key: k, x: q.x, y: q.y, rows: g.l.map((s) => s.r) })
  }
  return out
})
const labels = computed(() => (void tick.value, pins.value.length <= 60 || (map.value?.getZoom() ?? 0) >= 14))
const picked = ref(''), card = computed(() => pins.value.find((x) => x.one && x.one.r.id === picked.value)), many = ref<{ el: Element; ids: string[] } | null>(null)
function open(x: Pin, e: MouseEvent) {
  if (moved) { moved = false; return }
  if (x.one) { if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) db.open(x.one.r.id, e); else picked.value = picked.value === x.one.r.id ? '' : x.one.r.id; return }
  const m = map.value!, b = L.latLngBounds(x.rows.map((r) => { const v = at(r) as Spot; return [v.lat, v.lng] as [number, number] }))
  // 同一个地点放大也分不开：列出来挑
  if (m.getZoom() >= 18 || b.getNorthEast().distanceTo(b.getSouthWest()) < 5) many.value = { el: e.currentTarget as Element, ids: x.rows.map((r) => r.id) }
  else m.fitBounds(b, { padding: [80, 80], maxZoom: 18 })
}
const drag = ref<{ id: string; x: number; y: number } | null>(null)
let moved = false
function grab(e: PointerEvent, x: Pin) {
  moved = false
  if (e.button || !x.one || !canAdd.value || e.pointerType === 'touch') return
  const m = map.value!, { r, v } = x.one, sx = e.clientX, sy = e.clientY
  const move = (n: PointerEvent) => { if (!moved && Math.hypot(n.clientX - sx, n.clientY - sy) < 5) return; moved = true; picked.value = ''; drag.value = { id: r.id, x: x.x + n.clientX - sx, y: x.y + n.clientY - sy } }
  const up = () => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up)
    const d = drag.value
    drag.value = null
    if (!d) return
    const q = m.layerPointToLatLng([d.x, d.y]).wrap()
    // 地名照旧，地址说的是原来的位置，不再准确
    setValue(r.id, prop.value!, { ...(v.name ? { name: v.name } : {}), lat: q.lat, lng: q.lng })
  }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}

// ── 新建与搜索 ───────────────────────────────────────────
const q = ref(''), hits = ref<Spot[] | null>(null), busy = ref(false), found = ref<Spot | null>(null)
const foundAt = computed(() => { void tick.value; const f = found.value, m = map.value; return f && m && !zooming.value ? m.latLngToLayerPoint([f.lat, f.lng]) : null })
const canAdd = computed(() => db.writable.value && prop.value?.type === 'place' && isEditable(prop.value))
async function search() {
  const s = q.value.trim(), x = parseCoord(s)
  if (!s) return
  if (x) { go(x); return }
  if (!session.map.search) { toast(t('管理员没有开启地名搜索，可以粘贴坐标或地图网址')); return }
  busy.value = true
  try { hits.value = await searchPlace(s) } catch (e) { toastError(e) } finally { busy.value = false }
}
function go(s: Spot) { hits.value = null; found.value = s; map.value!.setView([s.lat, s.lng], Math.max(map.value!.getZoom(), 15)) }
function add(v: Spot, title = v.name) { found.value = null; q.value = ''; picked.value = db.create({ title: title ?? '', values: { [prop.value!.id]: v }, ...(title ? {} : { open: true }) }) }
function here(at: L.LatLng, e: MouseEvent) {
  const w = at.wrap(), v: Spot = { lat: Number(w.lat.toFixed(6)), lng: Number(w.lng.toFixed(6)) }
  openMenu({ x: e.clientX, y: e.clientY }, [
    ...(canAdd.value ? [{ icon: Plus, label: t('在这里新建'), run: () => void create(v) }] : []),
    { icon: Copy, label: coordText(v), run: () => { void copyText(`${v.lat}, ${v.lng}`); toast(t('坐标已复制')) } },
  ], { width: 220 })
}
async function create(v: Spot) {
  const id = db.create({ values: { [prop.value!.id]: v }, open: true })
  if (!session.map.search) return
  // 顺手补上地址；期间被改过就不动
  try { const w = await whereIs(v.lat, v.lng), r = rec.get(id), now = r && (at(asRow(r, db.id)) as Spot | undefined); if (w && now && !now.name && now.lat === v.lat && now.lng === v.lng) setValue(id, prop.value!, { ...v, name: w.name, address: w.address }) } catch { /* 查不到地址不影响坐标 */ }
}

// ── 待定位 ───────────────────────────────────────────────
const poolAt = ref<Element | null>(null), working = ref(''), stop = ref(false)
const query = (r: Page) => { const v = at(r); return v?.address || v?.name || '' }
async function locate(r: Page): Promise<boolean> {
  const s = query(r)
  if (!s) return false
  working.value = r.id
  try {
    const x = (await searchPlace(s))[0]
    if (x && prop.value) setValue(r.id, prop.value, { ...x, name: at(r)?.name ?? x.name })
    return !!x
  } finally { working.value = '' }
}
async function one(r: Page) { try { if (await locate(r)) { const v = at(asRow(rec.get(r.id)!, db.id)) as Spot; map.value!.setView([v.lat, v.lng], Math.max(map.value!.getZoom(), 13)) } else toast(t('没有找到这个地方')) } catch (e) { toastError(e) } }
async function all() {
  const l = lost.value.filter(query)
  let n = 0
  stop.value = false
  try { for (const r of l) { if (stop.value) break; if (await locate(r)) n++ } } catch (e) { toastError(e) }
  toast(t('已定位 {n} 个，{m} 个没有找到', { n, m: l.length - n }))
  fit()
}
onBeforeUnmount(() => { stop.value = true })
defineExpose({ insertRow: () => db.create({ open: true }) })
</script>

<template>
  <div class="mv" :class="{ inline: !db.full }">
    <div v-if="!prop" class="empty"><span>{{ t('在视图设置里选择地点属性，即可显示地图。') }}</span></div>
    <div v-show="prop" class="frame" :style="db.tile ? { height: Math.max(180, db.tile.height.value - 14) + 'px' } : undefined" @keydown.esc="picked = ''; found = null; hits = null">
      <div ref="box" class="map" />
      <div class="find" @keydown.stop>
        <label><LoaderCircle v-if="busy" :size="15" class="spin" /><Search v-else :size="15" class="dimmer" /><input v-model="q" :placeholder="t('搜索地点')" :aria-label="t('搜索地点')" @keydown.enter="!$event.isComposing && search()" @keydown.esc="q = ''; hits = null" @input="hits = null"><button v-if="q || found" class="icon-btn sm" :aria-label="t('清除')" @click="q = ''; hits = null; found = null"><X :size="14" /></button></label>
        <div v-if="hits" class="hits scroll"><button v-for="(h, i) in hits" :key="i" @click="go(h)"><MapPin :size="15" class="dimmer" /><span><b class="ellipsis">{{ placeName(h) }}</b><small>{{ h.address }}</small></span></button><p v-if="!hits.length" class="hint">{{ t('没有找到这个地方') }}</p></div>
      </div>
      <div class="tools"><button v-if="lost.length" class="btn sm" @click="poolAt = $event.currentTarget as Element"><MapPinOff :size="14" />{{ t('待定位 {n}', { n: lost.length }) }}</button></div>
      <div class="zoom"><button :aria-label="t('显示全部')" :disabled="!spots.length" @click="fit()"><Maximize :size="15" /></button><button :aria-label="t('放大')" @click="map!.zoomIn()"><Plus :size="16" /></button><button :aria-label="t('缩小')" @click="map!.zoomOut()"><Minus :size="16" /></button></div>
      <component :is="/openstreetmap/i.test(session.map.attribution) ? 'a' : 'span'" class="attr" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">{{ session.map.attribution }}</component>
      <Teleport v-if="pane" :to="pane">
        <button v-for="x in pins" :key="x.key" class="pin" :class="{ many: !x.one, on: x.one && picked === x.one.r.id, done: x.one && isDone(x.one.r, status), moving: x.one && drag?.id === x.one.r.id }" :style="{ transform: `translate(${(x.one && drag?.id === x.one.r.id ? drag.x : x.x).toFixed(1)}px, ${(x.one && drag?.id === x.one.r.id ? drag.y : x.y).toFixed(1)}px)`, '--pin': x.one && db.tint(x.one.r)?.row ? `var(--c-${db.tint(x.one.r)!.row})` : undefined }" :aria-label="x.one ? pageTitle(x.one.r) : t('{n} 个条目', { n: x.rows.length })" @pointerdown.stop="grab($event, x)" @mousedown.stop @dblclick.stop @click.stop="open(x, $event)" @contextmenu.stop.prevent="x.one && openMenu($event, () => rowMenu(db, x.one!.r), { width: 236 })">
          <template v-if="x.one"><i class="dot"><PageIcon v-if="x.one.r.icon" :icon="x.one.r.icon" :size="15" /></i><span v-if="labels" class="lb">{{ pageTitle(x.one.r) }}</span></template><b v-else class="num">{{ x.rows.length }}</b>
        </button>
        <div v-if="foundAt && found" class="new" :style="{ transform: `translate(${foundAt.x}px, ${foundAt.y}px)` }" @mousedown.stop @pointerdown.stop @dblclick.stop @click.stop><div><b>{{ placeName(found) }}</b><small v-if="found.address">{{ found.address }}</small><button v-if="canAdd" class="btn sm primary" @click="add(found)"><Plus :size="14" />{{ t('添加到数据库') }}</button></div></div>
        <div v-if="card" class="peek" :style="{ transform: `translate(${card.x}px, ${card.y}px)` }" @mousedown.stop @pointerdown.stop @dblclick.stop @click.stop @wheel.stop><div><Card :key="picked" :row="card.one!.r" cover :comments="p.comments[picked]" /><a :href="mapLink(card.one!.v)" target="_blank" rel="noopener" :title="t('在地图中打开')"><MapPin :size="13" /><span class="ellipsis grow">{{ card.one!.v.address || placeName(card.one!.v) }}</span><ArrowUpRight :size="13" /></a></div></div>
      </Teleport>
    </div>
    <Popover v-if="many" :anchor="many.el" :width="260" @close="many = null"><div class="ll scroll"><button v-for="id in many.ids" :key="id" @click="db.open(id, $event)"><PageIcon :icon="rec.get(id)?.icon" :size="16" /><span class="ellipsis grow">{{ pageTitle(rec.get(id)) }}</span></button></div></Popover>
    <Popover v-if="poolAt" :anchor="poolAt" :width="320" placement="bottom-end" @close="poolAt = null; stop = true">
      <div class="lh"><span class="grow">{{ t('这些条目还没有坐标') }}</span><button v-if="canAdd && session.map.search && lost.some(query)" class="btn sm" @click="working ? (stop = true) : all()"><LocateFixed :size="14" />{{ working ? t('停止') : t('全部定位') }}</button></div>
      <div class="ll scroll"><div v-for="r in lost.slice(0, 200)" :key="r.id" class="li"><button class="grow" @click="db.open(r.id, $event)"><PageIcon :icon="r.icon" :size="16" /><span class="ellipsis">{{ pageTitle(r) }}<small v-if="query(r)"> · {{ query(r) }}</small></span></button><LoaderCircle v-if="working === r.id" :size="15" class="spin" /><button v-else-if="canAdd && session.map.search && query(r)" class="icon-btn sm" :aria-label="t('定位')" @click="one(r)"><LocateFixed :size="15" /></button></div></div>
    </Popover>
  </div>
</template>

<style scoped>
.mv { font: 14px/1.5 var(--font); padding: 8px 56px 40px; position: sticky; left: 0; width: 100cqi; }
.mv.inline { padding: 8px 0 12px; position: static; width: auto; }
.frame { position: relative; isolation: isolate; height: max(440px, calc(100vh - 250px)); border-radius: var(--r-3); overflow: hidden; box-shadow: 0 0 0 1px var(--line); } .inline .frame { height: 440px; }
.map { position: absolute; inset: 0; z-index: 0; background: var(--bg-soft); font: inherit; outline: none; }
[data-theme=dark] .map :deep(.leaflet-tile-pane) { filter: invert(1) hue-rotate(180deg) brightness(.92) contrast(.88) saturate(.7); }
.find { position: absolute; z-index: 5; left: 10px; top: 10px; width: min(270px, calc(100% - 150px)); }
.find label { display: flex; align-items: center; gap: 7px; height: 34px; padding: 0 6px 0 10px; background: var(--bg-raise); border-radius: var(--r-2); box-shadow: 0 0 0 1px var(--line), var(--shadow-1); } .find label:focus-within { box-shadow: 0 0 0 2px var(--accent); }
.find input { flex: 1; min-width: 0; border: 0; background: none; outline: none; }
.hits { margin-top: 5px; max-height: 300px; padding: 5px; background: var(--bg-raise); border-radius: var(--r-3); box-shadow: var(--shadow-2); } .hits button { display: flex; gap: 8px; width: 100%; padding: 6px 8px; border-radius: var(--r-2); text-align: left; } .hits button:hover, .hits button:focus-visible { background: var(--bg-hover); } .hits svg { flex: none; margin-top: 3px; } .hits span { min-width: 0; } .hits b { display: block; font-weight: 500; } .hits small { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; color: var(--fg-3); line-height: 1.4; } .hits p { padding: 6px 8px; }
.tools { position: absolute; z-index: 4; right: 10px; top: 10px; } .tools .btn { background: var(--bg-raise); height: 34px; box-shadow: 0 0 0 1px var(--line), var(--shadow-1); }
.zoom { position: absolute; z-index: 4; right: 10px; bottom: 28px; display: grid; background: var(--bg-raise); border-radius: var(--r-2); box-shadow: 0 0 0 1px var(--line), var(--shadow-1); overflow: hidden; } .zoom button { width: 32px; height: 32px; display: grid; place-items: center; color: var(--fg-2); } .zoom button + button { border-top: 1px solid var(--line); } .zoom button:hover { background: var(--bg-hover); } .zoom button:disabled { opacity: .35; }
.attr { position: absolute; z-index: 4; right: 0; bottom: 0; padding: 1px 7px; font-size: 11px; color: var(--fg-2); background: color-mix(in srgb, var(--bg) 78%, transparent); border-top-left-radius: var(--r-1); }
/* 尖端正好落在坐标上：按钮底边中点 = 坐标 */
.pin { position: absolute; left: -14px; top: -34px; width: 28px; height: 34px; cursor: pointer; pointer-events: auto; user-select: none; font: 500 12px/1 var(--font); } .pin:hover, .pin:focus-visible, .on { z-index: 3; } .moving { z-index: 4; cursor: grabbing; }
.dot { position: absolute; left: 14px; bottom: 0; width: 28px; height: 28px; display: grid; place-items: center; border-radius: 50% 50% 50% 3px; rotate: -45deg; background: var(--pin, var(--accent)); box-shadow: 0 0 0 2px var(--bg-raise), 0 2px 7px rgba(20, 18, 10, .35); transition: scale .12s; transform-origin: 0 100%; } .dot > * { rotate: 45deg; } .dot:empty::after { content: ""; width: 9px; height: 9px; border-radius: 50%; background: #fff; }
.pin:hover .dot, .on .dot, .pin:focus-visible .dot { scale: 1.12; } .done .dot { opacity: .55; }
.lb { position: absolute; left: 33px; top: 4px; max-width: 150px; padding: 4px 7px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--fg); background: color-mix(in srgb, var(--bg-raise) 92%, transparent); border-radius: var(--r-1); box-shadow: 0 0 0 1px var(--line); }
.pin.many { left: 0; top: 0; width: auto; height: 36px; translate: -50% -50%; } .pin:focus-visible { outline: none; } .pin:focus-visible .dot, .many:focus-visible b { outline: 2px solid var(--fg); outline-offset: 3px; }
.many b { min-width: 36px; height: 36px; padding: 0 7px; display: grid; place-items: center; border-radius: 18px; color: #fff; font-size: 13px; font-weight: 650; background: var(--accent); box-shadow: 0 0 0 4px color-mix(in srgb, var(--accent) 28%, transparent), 0 2px 7px rgba(20, 18, 10, .3); }
.peek, .new { position: absolute; left: 0; top: 0; z-index: 6; width: 0; height: 0; pointer-events: auto; cursor: default; font: 14px/1.5 var(--font); } .peek > *, .new > * { position: absolute; bottom: 46px; left: -120px; width: 240px; box-shadow: var(--shadow-2); }
.peek > div { background: var(--bg-raise); border-radius: var(--r-3); } .peek > div > :deep(:first-child) { box-shadow: none; border-radius: var(--r-3) var(--r-3) 0 0; } .peek a { display: flex; align-items: center; gap: 6px; padding: 6px 10px 7px; border-top: 1px solid var(--line); font-size: 12.5px; color: var(--fg-2); } .peek a:hover { color: var(--accent-text); } .peek a svg { flex: none; }
.new::before { content: ""; position: absolute; left: -9px; top: -9px; width: 18px; height: 18px; border-radius: 50%; background: var(--danger); box-shadow: 0 0 0 3px #fff, 0 2px 7px rgba(20, 18, 10, .4); } .new > div { bottom: 18px; background: var(--bg-raise); border-radius: var(--r-3); padding: 11px 12px; display: grid; gap: 6px; } .new b { font-weight: 600; } .new small { color: var(--fg-3); line-height: 1.4; } .new .btn { justify-self: start; }
.lh { display: flex; align-items: center; gap: 8px; min-height: 42px; padding: 6px 8px 2px 12px; font-weight: 550; font-size: 13px; color: var(--fg-2); }
.ll { padding: 5px; max-height: 320px; } .ll button.grow, .ll > button { display: flex; align-items: center; gap: 8px; min-width: 0; width: 100%; height: 31px; padding: 0 8px; border-radius: var(--r-2); text-align: left; } .ll button.grow:hover, .ll > button:hover { background: var(--bg-hover); } .li { display: flex; align-items: center; gap: 4px; padding-right: 4px; } .li small { color: var(--fg-3); }
.spin { animation: spin 1s linear infinite; flex: none; }
@media (max-width: 760px) { .mv { padding-inline: 12px; } .frame { height: max(380px, calc(100dvh - 210px)); } }
</style>
