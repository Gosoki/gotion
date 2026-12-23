<script setup lang="ts">
/** 总日历：所有表里的日期放在一起看，还能叠上 Google、节假日等别处的日历。点空白处随手记一条，日期就填好了。 */
import { CalendarPlus, ChevronLeft, ChevronRight, Layers, MapPin, Menu as MenuIcon, MoreHorizontal, PanelLeft, Plus, SquareArrowOutUpRight, Trash2 } from '@lucide/vue'
import { computed, onMounted, onUnmounted, reactive, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CaptureBox from '@/layout/CaptureBox.vue'
import { get, del, patch, post } from '@/lib/api'
import { itemTimes, timesValue, type CalItem } from '@/lib/calendar'
import { COLORS, colorName } from '@/lib/colors'
import { addDays, addMonths, fmt, formatDate, parseDate, startOfWeek, ymd, type DateValue } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { debounce } from '@/lib/util'
import { clickMode, openPage } from '@/store/nav'
import { pageMenu } from '@/store/pageMenu'
import { isLocked, rec, ws } from '@/store/records'
import { onConnected, onMessage } from '@/store/socket'
import { absorb, commit, unsaved } from '@/store/tx'
import { isMobile, openMenu, panels, prefs, toastError, type Anchor } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import type { Page, Prop } from '@/types'
import Dialog from '@/ui/Dialog.vue'
import MonthGrid from '@/ui/MonthGrid.vue'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'
import TimeGrid from '@/ui/TimeGrid.vue'

type Mode = 'month' | 'week' | 'day'
interface Table { id: string; title: string; icon: string | null; props: Prop[] }
interface Source { id: string; name: string; url: string; color: string }
interface Outside { title: string; start: string; end?: string; place?: string; note?: string; url?: string }
const route = useRoute(), router = useRouter()
const KEY = `gotion:calendar:${ws.info!.id}`
/** 不看哪些列、各张表用什么颜色、上次看的是月还是周：记在这台设备上 */
const own = reactive<{ mode: Mode; hidden: string[]; colors: Record<string, string> }>({ mode: isMobile.value ? 'day' : 'month', hidden: [], colors: {}, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') })
watch(own, () => localStorage.setItem(KEY, JSON.stringify(own)))
const mode = computed<Mode>(() => (['month', 'week', 'day'].includes(String(route.query.view)) ? (route.query.view as Mode) : own.mode))
const cursor = computed(() => (/^\d{4}-\d\d-\d\d$/.test(String(route.query.on)) ? parseDate(String(route.query.on)) : new Date()))
const go = (d: Date, m: Mode = mode.value) => { own.mode = m; void router.replace({ query: { ...route.query, on: ymd(d) === ymd(new Date()) ? undefined : ymd(d), view: undefined } }) }
const step = (n: number) => go(mode.value === 'month' ? addMonths(new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1), n) : addDays(cursor.value, n * (mode.value === 'day' ? 1 : days.value.length)))
/** 手机上七天挤不下，一次看三天 */
const days = computed(() => (mode.value === 'day' ? [cursor.value] : isMobile.value ? [0, 1, 2].map((i) => addDays(cursor.value, i)) : Array.from({ length: 7 }, (_, i) => addDays(startOfWeek(cursor.value, prefs.weekStart), i))).map((d) => new Date(d.getFullYear(), d.getMonth(), d.getDate())))
const range = computed(() => {
  if (mode.value !== 'month') return [ymd(days.value[0]!), ymd(days.value.at(-1)!)] as const
  const a = startOfWeek(new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1), prefs.weekStart)
  return [ymd(a), ymd(addDays(a, 41))] as const
})
const title = computed(() => (mode.value === 'day' ? fmt(cursor.value, { year: 'numeric', month: 'long', day: 'numeric' }) : fmt(mode.value === 'month' ? cursor.value : days.value[0]!, { year: 'numeric', month: 'long' })))
document.title = `${t('日历')} · Gotion`

// ── 数据 ─────────────────────────────────────────────────
const tables = shallowRef<Table[]>([]), ids = reactive(new Set<string>()), full = ref(false), cutoff = reactive(new Set<string>()), ready = ref(false)
const sources = ref<Source[]>([]), outside = reactive(new Map<string, Outside[]>()), broken = reactive(new Set<string>())
async function load() {
  const [start, end] = range.value
  try {
    const r = await get<{ rows: Page[]; roles: Record<string, any>; tables: Table[]; full: boolean }>(`/workspaces/${ws.info!.id}/calendar?start=${start}&end=${end}`)
    if (start !== range.value[0] || end !== range.value[1]) return
    absorb({ pages: r.rows, roles: r.roles })
    r.rows.forEach((x) => ids.add(x.id))
    tables.value = r.tables
    full.value = r.full
  } catch (e) { if (!(e as any).offline) toastError(e) }
  ready.value = true
}
async function loadOutside(s: Source) {
  const [start, end] = range.value
  if (own.hidden.includes(s.id)) return
  try {
    const r = await get<{ events: Outside[]; full: boolean }>(`/calendar-sources/${s.id}/events?start=${start}&end=${end}&tz=${encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone)}`)
    if (start === range.value[0] && end === range.value[1]) { outside.set(s.id, r.events); broken.delete(s.id); if (r.full) cutoff.add(s.id); else cutoff.delete(s.id) }
  } catch { broken.add(s.id) }
}
const all = () => { void load(); sources.value.forEach((s) => void loadOutside(s)) }
watch(range, (a, b) => { if (a[0] !== b[0] || a[1] !== b[1]) { outside.clear(); all() } })
const soon = debounce(load, 600)
const offs = [onConnected((again) => { if (again) all() }), onMessage((m) => {
  if (m.type !== 'records') return
  for (const x of m.pages ?? []) if (tables.value.some((d) => d.id === x.db_id)) ids.add(x.id)
  if ((m.props ?? []).some((x: Prop) => x.type === 'date' || x.type === 'status')) soon()
})]
onUnmounted(() => offs.forEach((f) => f()))
onMounted(async () => { void load(); try { sources.value = await get('/calendar-sources'); sources.value.forEach((s) => void loadOutside(s)) } catch { /* 离线 */ } })

const dates = (d: Table) => d.props.filter((x) => x.type === 'date')
const PALETTE = ['blue', 'green', 'orange', 'purple', 'pink', 'yellow', 'red', 'brown', 'gray']
const colorOf = computed(() => new Map(tables.value.map((d, i) => [d.id, own.colors[d.id] ?? PALETTE[i % PALETTE.length]!])))
const cellOf = (key: string) => { const [id, prop] = key.split('/') as [string, string], p = rec.get(id), d = tables.value.find((x) => x.id === p?.db_id); return { id, p, prop: d?.props.find((x) => x.id === prop) } }
const items = computed<CalItem[]>(() => {
  const out: CalItem[] = [], by = new Map(tables.value.map((d) => [d.id, { d, cols: dates(d), st: d.props.find((x) => x.type === 'status') }])), off = new Set(own.hidden)
  for (const id of ids) {
    const p = rec.get(id), x = p && !p.trashed_at && !p.archived_at ? by.get(p.db_id ?? '') : undefined
    if (!p || !x) continue
    const done = !!x.st && (x.st.config.options ?? []).find((o: any) => o.id === p.props?.[x.st!.id])?.group === 'done'
    for (const c of x.cols) {
      const v = p.props?.[c.id] as DateValue | undefined
      if (!v?.start || off.has(`${x.d.id}/${c.id}`)) continue
      out.push({ key: `${id}/${c.id}`, title: pageTitle(p), icon: p.icon, note: x.cols.length > 1 ? c.name : undefined, color: colorOf.value.get(x.d.id)!, ...itemTimes(v), movable: can(id, 'content') && !isLocked(c), done })
    }
  }
  for (const s of sources.value) if (!off.has(s.id)) (outside.get(s.id) ?? []).forEach((e, i) => out.push({ key: `@${s.id}/${i}`, title: e.title || t('无标题'), note: e.place, color: s.color, ...itemTimes(e), movable: false }))
  return out
})

// ── 操作 ─────────────────────────────────────────────────
function change(x: CalItem, start: Date, end: Date | null, allDay: boolean) {
  const { id, p, prop } = cellOf(x.key)
  if (p && prop) void commit({ op: 'page.props', id, set: { [prop.id]: timesValue(p.props?.[prop.id], start, end, allDay) } }, { label: t('调整日期') })
}
const seen = ref<{ e: Outside; s: Source; at: Anchor } | null>(null), adding = ref<{ when: DateValue; at: Anchor } | null>(null), list = ref<Element | null>(null)
function open(x: CalItem, e: MouseEvent | KeyboardEvent) {
  if (!x.key.startsWith('@')) { openPage(x.key.split('/')[0]!, e instanceof MouseEvent ? clickMode(e, 'side') : 'side'); return }
  const [sid, i] = x.key.slice(1).split('/') as [string, string], s = sources.value.find((y) => y.id === sid)!
  seen.value = { e: outside.get(sid)![Number(i)]!, s, at: (e.currentTarget as Element).getBoundingClientRect() }
}
const menu = (x: CalItem, e: MouseEvent) => { if (!x.key.startsWith('@')) openMenu(e, () => pageMenu(x.key.split('/')[0]!)) }
const writable = computed(() => ws.info?.role !== 'guest' || tables.value.some((d) => can(d.id, 'content')))
function create(start: Date, end: Date | null, allDay: boolean, at: DOMRect) { adding.value = { when: timesValue(undefined, start, end, allDay), at: isMobile.value ? { x: 12, y: Math.min(at.top, innerHeight - 260) } : at } }
async function saved(id: string) {
  adding.value = null
  ids.add(id)
  if (!tables.value.some((d) => d.id === rec.get(id)?.db_id && dates(d).length)) { await unsaved(id)?.settled; void load() }  // 刚建的表，或者刚加上日期列
}
const toggle = (keys: string[], on: boolean) => { own.hidden = on ? own.hidden.filter((k) => !keys.includes(k)) : [...new Set([...own.hidden, ...keys])]; if (on) sources.value.filter((s) => keys.includes(s.id) && !outside.has(s.id)).forEach((s) => void loadOutside(s)) }
const keysOf = (d: Table) => dates(d).map((c) => `${d.id}/${c.id}`)
const colors = (cur: string, set: (c: string) => void) => COLORS.map((k) => ({ label: colorName(k), color: `var(--c-${k})`, checked: cur === k, run: () => set(k) }))
const tableMenu = (d: Table, e: MouseEvent) => openMenu(e, () => [{ icon: SquareArrowOutUpRight, label: t('打开表格'), run: () => openPage(d.id) }, { title: t('颜色') }, ...colors(colorOf.value.get(d.id)!, (c) => { own.colors = { ...own.colors, [d.id]: c } })])

// ── 别处的日历 ───────────────────────────────────────────
const form = ref<{ url: string; name: string; busy: boolean; err: string } | null>(null)
async function addSource() {
  const f = form.value!
  f.busy = true; f.err = ''
  try { const s = await post<Source>('/calendar-sources', { url: f.url.trim(), name: f.name.trim(), color: PALETTE[(tables.value.length + sources.value.length) % PALETTE.length] }); sources.value.push(s); form.value = null; void loadOutside(s) } catch (e) { f.err = (e as Error).message; f.busy = false }
}
async function editSource(s: Source, set: Partial<Source>) { try { Object.assign(s, await patch(`/calendar-sources/${s.id}`, set)) } catch (e) { toastError(e) } }
async function dropSource(s: Source) { try { await del(`/calendar-sources/${s.id}`); sources.value = sources.value.filter((x) => x !== s); outside.delete(s.id) } catch (e) { toastError(e) } }
const sourceMenu = (s: Source, e: MouseEvent) => openMenu(e, () => [{ title: t('颜色') }, ...colors(s.color, (c) => void editSource(s, { color: c })), { divider: true }, { icon: Trash2, label: t('不再显示这个日历'), danger: true, run: () => void dropSource(s) }])

function keys(e: KeyboardEvent) {
  if (e.metaKey || e.ctrlKey || e.altKey || e.isComposing || (e.target as Element).closest?.('input, textarea, [contenteditable=true], .pop, .dialog')) return
  const f = ({ t: () => go(new Date()), m: () => go(cursor.value, 'month'), w: () => go(cursor.value, 'week'), d: () => go(cursor.value, 'day'), j: () => step(1), k: () => step(-1) } as Record<string, () => void>)[e.key]
  if (f) { e.preventDefault(); f() }
}
onMounted(() => addEventListener('keydown', keys))
onUnmounted(() => removeEventListener('keydown', keys))
const MODES = computed(() => [['month', t('月')], ['week', isMobile.value ? t('3 天') : t('周')], ['day', t('日')]] as [Mode, string][])
</script>

<template>
  <div class="cal">
    <header>
      <button v-if="isMobile" class="icon-btn" :aria-label="t('打开侧边栏')" @click="panels.sidebarMobile = true"><MenuIcon :size="19" /></button><button v-else-if="!prefs.sidebarOpen" class="icon-btn" :aria-label="t('展开侧边栏')" @click="prefs.sidebarOpen = true"><PanelLeft :size="17" /></button>
      <h1>{{ title }}</h1><span class="grow" />
      <button class="btn sm ghost" @click="list = $event.currentTarget as Element"><Layers :size="15" />{{ t('显示哪些') }}</button>
      <div class="seg" role="radiogroup" :aria-label="t('显示范围')"><button v-for="[m, name] in MODES" :key="m" role="radio" :aria-checked="mode === m" @click="go(cursor, m)">{{ name }}</button></div>
      <div class="nv"><button class="icon-btn" :aria-label="t('上一页')" @click="step(-1)"><ChevronLeft :size="17" /></button><button class="btn sm ghost" @click="go(new Date())">{{ t('今天') }}</button><button class="icon-btn" :aria-label="t('下一页')" @click="step(1)"><ChevronRight :size="17" /></button></div>
    </header>
    <p v-if="full || sources.some((s) => cutoff.has(s.id) && !own.hidden.includes(s.id))" class="warn">{{ t('这段时间的条目太多，只显示了一部分。可以换成按周或按日看。') }}</p>
    <main>
      <MonthGrid v-if="mode === 'month'" :month="cursor" :items="items" :writable="writable" @open="open" @menu="menu" @change="change" @create="create" @day="(d) => go(d, 'day')" />
      <TimeGrid v-else :key="mode" fill :days="days" :items="items" :writable="writable" @open="open" @menu="menu" @change="change" @create="create" @day="(d) => go(d, 'day')" />
      <div v-if="ready && !items.length && !tables.length && mode === 'month'" class="none">{{ t('点任意一天记一条。任何表格里有日期的条目，都会自动出现在这里。') }}</div>
    </main>

    <Popover v-if="adding" :anchor="adding.at" :width="isMobile ? 'calc(100vw - 24px)' : 460" placement="right-start" @close="adding = null"><div class="add"><div class="wh">{{ formatDate(adding.when, 'full') }}</div><CaptureBox focus :when="adding.when" @saved="saved" @leave="adding = null" /></div></Popover>
    <Popover v-if="seen" :anchor="seen.at" :width="320" placement="right-start" pad @close="seen = null"><div class="see"><b>{{ seen.e.title || t('无标题') }}</b><span>{{ formatDate(seen.e, 'full') }}</span><span v-if="seen.e.place" class="pl"><MapPin :size="14" />{{ seen.e.place }}</span><p v-if="seen.e.note" class="scroll">{{ seen.e.note }}</p><a v-if="seen.e.url" :href="seen.e.url" target="_blank" rel="noopener noreferrer">{{ t('打开链接') }}</a><small><i :style="{ background: `var(--c-${seen.s.color})` }" />{{ seen.s.name }}</small></div></Popover>
    <Popover v-if="list" :anchor="list" :width="320" placement="bottom-end" @close="list = null">
      <div class="ls scroll">
        <h2>{{ t('表格') }}</h2>
        <p v-if="!tables.length" class="hint">{{ t('还没有带日期列的表格') }}</p>
        <template v-for="d in tables" :key="d.id">
          <div class="it"><label><input type="checkbox" :checked="keysOf(d).some((k) => !own.hidden.includes(k))" :style="{ accentColor: `var(--c-${colorOf.get(d.id)})` }" @change="toggle(keysOf(d), ($event.target as HTMLInputElement).checked)"><PageIcon :icon="d.icon" kind="database" :size="16" /><span class="ellipsis">{{ d.title || t('未命名数据库') }}</span></label><button class="icon-btn sm" :aria-label="t('更多')" @click="tableMenu(d, $event)"><MoreHorizontal :size="15" /></button></div>
          <div v-for="c in dates(d).length > 1 ? dates(d) : []" :key="c.id" class="it sub"><label><input type="checkbox" :checked="!own.hidden.includes(`${d.id}/${c.id}`)" :style="{ accentColor: `var(--c-${colorOf.get(d.id)})` }" @change="toggle([`${d.id}/${c.id}`], ($event.target as HTMLInputElement).checked)"><span class="ellipsis">{{ c.name }}</span></label></div>
        </template>
        <h2>{{ t('别处的日历') }}</h2>
        <div v-for="s in sources" :key="s.id" class="it"><label><input type="checkbox" :checked="!own.hidden.includes(s.id)" :style="{ accentColor: `var(--c-${s.color})` }" @change="toggle([s.id], ($event.target as HTMLInputElement).checked)"><span class="ellipsis">{{ s.name }}</span><small v-if="broken.has(s.id)" class="bad">{{ t('取不到') }}</small></label><button class="icon-btn sm" :aria-label="t('更多')" @click="sourceMenu(s, $event)"><MoreHorizontal :size="15" /></button></div>
        <button class="it nw" @click="form = { url: '', name: '', busy: false, err: '' }; list = null"><Plus :size="16" />{{ t('用网址添加日历') }}</button>
      </div>
    </Popover>
    <Dialog v-if="form" :title="t('用网址添加日历')" :width="480" @close="form = null">
      <form class="fm" @submit.prevent="addSource">
        <p>{{ t('贴上以 .ics 结尾的日历网址。Google 日历在「设置 → 该日历 → iCal 格式的私密地址」，Outlook 在「共享日历 → 发布」。只显示，不会改动那边的内容。') }}</p>
        <label>{{ t('网址') }}<input v-model="form.url" class="input" type="text" inputmode="url" autofocus required placeholder="https://…/basic.ics"></label>
        <label>{{ t('名称') }}<input v-model="form.name" class="input" :placeholder="t('不填就用日历自己的名字')"></label>
        <p v-if="form.err" class="bad" role="alert">{{ form.err }}</p>
        <div class="end"><button type="button" class="btn" @click="form = null">{{ t('取消') }}</button><button class="btn primary" :disabled="form.busy || !form.url.trim()"><CalendarPlus :size="15" />{{ t('添加') }}</button></div>
      </form>
    </Dialog>
  </div>
</template>

<style scoped>
.cal { height: 100%; display: flex; flex-direction: column; background: var(--bg); }
header { display: flex; align-items: center; gap: 8px; min-height: 52px; padding: 8px 14px; border-bottom: 1px solid var(--line); } h1 { font-size: 17px; font-weight: 650; white-space: nowrap; } .grow { flex: 1; } header .btn { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
.seg { display: flex; padding: 2px; border-radius: var(--r-2); background: var(--bg-active); } .seg button { height: 26px; padding: 0 11px; border-radius: 5px; color: var(--fg-2); font-weight: 500; white-space: nowrap; } .seg [aria-checked=true] { background: var(--bg-raise); color: var(--fg); box-shadow: var(--shadow-1); } .nv { display: flex; align-items: center; }
main { position: relative; flex: 1; min-height: 0; overflow: auto; } .warn { margin: 0; padding: 7px 16px; background: var(--bg-soft); color: var(--fg-2); font-size: 14px; }
.none { position: absolute; left: 50%; bottom: 26px; translate: -50% 0; max-width: calc(100% - 32px); width: max-content; padding: 9px 16px; border-radius: 20px; background: var(--bg-raise); box-shadow: var(--shadow-2); color: var(--fg-2); pointer-events: none; }
.add { padding: 10px; } .wh { padding: 0 4px 8px; font-size: 14px; font-weight: 600; color: var(--fg-2); }
.see { display: flex; flex-direction: column; gap: 6px; } .see b { font-size: 16px; font-weight: 650; line-height: 1.35; overflow-wrap: anywhere; } .see span { color: var(--fg-2); } .pl { display: flex; gap: 6px; align-items: baseline; } .pl svg { flex: none; translate: 0 2px; } .see p { margin: 2px 0; max-height: 200px; white-space: pre-wrap; overflow-wrap: anywhere; } .see a { color: var(--accent-text); font-weight: 500; } .see small { display: flex; align-items: center; gap: 7px; font-size: 13px; color: var(--fg-3); } .see i { width: 9px; height: 9px; border-radius: 50%; }
.ls { max-height: min(70vh, 560px); padding: 4px 6px 8px; } h2 { margin: 8px 8px 3px; font-size: 13px; font-weight: 600; color: var(--fg-3); } .hint { margin: 2px 8px; color: var(--fg-3); }
.it { display: flex; align-items: center; min-height: 32px; padding: 0 4px 0 8px; border-radius: var(--r-2); } .it:hover { background: var(--bg-hover); } .it label { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; min-height: 32px; cursor: pointer; } .it input { width: 16px; height: 16px; flex: none; margin: 0; } .it.sub { padding-left: 32px; color: var(--fg-2); } .nw { width: 100%; gap: 8px; color: var(--fg-2); } .bad { color: var(--danger); font-size: 13px; }
.fm { display: flex; flex-direction: column; gap: 12px; padding: 4px 20px 20px; } .fm p { margin: 0; color: var(--fg-2); line-height: 1.6; } .fm label { display: flex; flex-direction: column; gap: 5px; font-weight: 500; } .fm .end { display: flex; justify-content: flex-end; gap: 8px; } .fm .btn { display: inline-flex; align-items: center; gap: 6px; }
@media (max-width: 760px) { header { flex-wrap: wrap; row-gap: 6px; } header .grow { flex: 1; } .seg { order: 3; flex: 1; } .seg button { flex: 1; height: 32px; text-align: center; justify-content: center; } .nv { order: 3; } .it, .it label { min-height: 40px; } }
</style>
