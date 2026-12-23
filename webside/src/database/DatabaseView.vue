<script setup lang="ts">
/** 数据库：视图标签、工具栏、筛选条与当前布局。整页与页内嵌入共用。 */
import { ArrowDownUp, ArrowUpRight, ChevronDown, Ellipsis, FilePlus2, LayoutTemplate, ListFilter, PencilLine, Plus, Search, SlidersHorizontal, Star, Trash2, X, Zap } from '@lucide/vue'
import { computed, defineAsyncComponent, inject, nextTick, onMounted, onUnmounted, provide, ref, watch, type ComputedRef } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import type { OpenMode } from '@/store/nav'
import { openPage } from '@/store/nav'
import { dbRows, dbState, rec } from '@/store/records'
import { session } from '@/store/session'
import { sourcesOf } from '@/store/sources'
import { commit } from '@/store/tx'
import { isMobile, openMenu, type MenuItem } from '@/store/ui'
import { can, createPage, loadDatabase, pageTitle, useDatabase, viewLabel } from '@/store/workspace'
import type { Prop, ViewType } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'
import { createDb, DB, TILE } from './ctx'
import { countRules, kindOf, OPS } from './engine'
import FilterBar from './FilterBar.vue'
import { VIEW_ICONS } from './icons'
import TableView from './TableView.vue'
import ViewPanel from './ViewPanel.vue'

const LAYOUT: Record<ViewType, any> = {
  table: TableView, board: defineAsyncComponent(() => import('./BoardView.vue')), list: defineAsyncComponent(() => import('./ListView.vue')), gallery: defineAsyncComponent(() => import('./GalleryView.vue')), calendar: defineAsyncComponent(() => import('./CalendarView.vue')),
  timeline: defineAsyncComponent(() => import('./TimelineView.vue')), chart: defineAsyncComponent(() => import('./ChartView.vue')), form: defineAsyncComponent(() => import('./FormView.vue')), feed: defineAsyncComponent(() => import('./FeedView.vue')), dashboard: defineAsyncComponent(() => import('./DashboardView.vue')), map: defineAsyncComponent(() => import('./MapView.vue')),
}
const Automations = defineAsyncComponent(() => import('./Automations.vue'))
const p = defineProps<{ id: string; host?: string | null; full?: boolean; editable?: boolean }>()
const openMode = inject<ComputedRef<OpenMode>>('openMode', computed(() => 'full' as const))
const tile = inject(TILE, null)
provide(TILE, null as any)  // 只对这一层有效，不传给更里面的视图
const db = createDb({ id: p.id, host: p.host, full: p.full, editable: () => p.editable !== false, openMode: () => openMode.value, tile })
provide(DB, db)
let off: (() => void) | undefined
onMounted(() => { off = useDatabase(p.id) })
onUnmounted(() => off?.())
/** 合并进来的表也要加载并跟着更新 */
const offs = new Map<string, () => void>()
watch(() => sourcesOf(p.id).map((s) => s.db).join(), (l) => {
  const want = new Set(l ? l.split(',') : [])
  for (const [i, stop] of offs) if (!want.has(i)) { stop(); offs.delete(i) }
  for (const i of want) if (!offs.has(i)) offs.set(i, useDatabase(i, true))
}, { immediate: true })
onUnmounted(() => offs.forEach((f) => f()))
/** 引用别处的数据库：第一次可编辑地显示时，给这个块建一份自己的视图 */
const settled = ref(!tile)  // 仪表盘组件的视图是和组件一起建的，等一会儿还没有才补
if (tile) { const wait = setTimeout(() => { settled.value = true }, 5000); onUnmounted(() => clearTimeout(wait)) }
watch(() => settled.value && db.d.state.status === 'ready' && p.host && p.editable && !db.views.value.some((v) => v.host_id === p.host), (need) => {
  const v = need ? db.views.value[0] : undefined
  if (v) void commit({ op: 'view.create', id: newId(), database_id: p.id, host_id: p.host, name: v.name, type: v.type, config: { ...v.config }, position: 'V' }, { undo: false })
}, { immediate: true })

const comments = ref<Record<string, number>>({})
const layout = ref<any>(null), bar = ref<InstanceType<typeof FilterBar> | null>(null), panel = ref<{ el: Element; start?: string } | null>(null), showBar = ref(false), autos = ref(false), searching = ref(false), root = ref<HTMLElement | null>(null)
onMounted(() => { if (session.user && (db.page.value?.created_at ?? 0) < Date.now() - 10_000) get(`/databases/${p.id}/comment-counts`).then((c) => { comments.value = c }).catch(() => {}) })
const rules = computed(() => countRules(db.config.value.filter)), sorts = computed(() => db.config.value.sorts?.length ?? 0)
watch(() => db.view.value?.id, () => { showBar.value = rules.value + sorts.value > 0 }, { immediate: true })
function onFilter(e: MouseEvent) { if (rules.value) { showBar.value = !showBar.value; return } showBar.value = true; const el = e.currentTarget as Element; void nextTick(() => bar.value?.addFilter({ ...fake(el) } as any)) }
function onSort(e: MouseEvent) { const el = e.currentTarget as Element; showBar.value = true; void nextTick(() => (sorts.value ? bar.value?.openSort(el) : bar.value?.addSort(fake(el) as any))) }
/** openMenu 需要一个事件锚点；工具栏按钮触发时用它自己定位 */
const fake = (el: Element) => { const e = new MouseEvent('click'); Object.defineProperty(e, 'currentTarget', { value: el }); return e }
function filterBy(prop: Prop) { const k = kindOf(prop), f = db.config.value.filter, key = f?.or ? 'or' : 'and', r = { id: shortId(), prop: prop.id, op: OPS[k][0]!, ...(k === 'check' ? { value: true } : {}) }; db.set({ filter: { [key]: [...(f?.[key] ?? []), r] } }, t('调整筛选')); showBar.value = true; void nextTick(() => setTimeout(() => root.value?.querySelector<HTMLElement>(`[data-f="${r.id}"]`)?.click(), 30)) }

const rename = (e: Event) => void commit({ op: 'page.update', id: p.id, set: { title: (e.target as HTMLInputElement).value.trim() } }, { label: t('编辑标题') })

// ── 视图标签 ─────────────────────────────────────────────
const tabs = computed(() => db.views.value), dragTab = ref(''), overTab = ref('')
const tabStyle = computed(() => db.page.value?.settings?.tabs)
function dropTab() { const l = tabs.value.filter((v) => v.id !== dragTab.value), i = l.findIndex((v) => v.id === overTab.value); if (dragTab.value && i >= 0 && dragTab.value !== overTab.value) { const from = tabs.value.findIndex((v) => v.id === dragTab.value), to = tabs.value.findIndex((v) => v.id === overTab.value), at = to > from ? i + 1 : i; void commit({ op: 'view.update', id: dragTab.value, set: { position: posBetween(l[at - 1]?.position, l[at]?.position) } }, { label: t('调整视图顺序') }) } dragTab.value = overTab.value = '' }
const VIEWS = (['table', 'board', 'list', 'gallery', 'calendar', 'timeline', 'map', 'chart', 'dashboard', 'form', 'feed'] as ViewType[]).filter((x) => !tile || !['dashboard', 'form'].includes(x))
const addView = (e: MouseEvent) => openMenu(e, VIEWS.map((v): MenuItem => ({ icon: VIEW_ICONS[v], label: viewLabel(v), run: () => { db.addView(v) } })), { width: 190 })
const allViews = (e: MouseEvent) => openMenu(e, tabs.value.map((v) => ({ icon: VIEW_ICONS[v.type], label: v.name || viewLabel(v.type), checked: v.id === db.view.value?.id, run: () => db.select(v.id) })).concat(db.structural.value ? [{ divider: true }, { icon: Plus, label: t('新建视图'), children: VIEWS.map((v) => ({ icon: VIEW_ICONS[v], label: viewLabel(v), run: () => { db.addView(v) } })) }] as any : []))
function clickTab(e: MouseEvent, id: string) { if (id === db.view.value?.id) panel.value = { el: e.currentTarget as Element }; else db.select(id) }

// ── 新建与模板 ───────────────────────────────────────────
// 合集：新条目放进哪张表，就用哪张表的模板；合集自己原有的也列着
const templates = computed(() => [...new Set([db.home.value, p.id])].flatMap((i) => dbRows(dbState(i))).filter((r) => r.is_template)), def = computed(() => rec.get(db.home.value)?.settings?.default_template)
function add() { if (layout.value?.insertRow) layout.value.insertRow(); else db.create({ open: true }) }
const setDefault = (id: string | null) => void commit({ op: 'page.update', id: db.home.value, set: { settings: { default_template: id } } }, { label: t('设为默认模板') })
function newTemplate() { const id = createPage({ db_id: db.home.value, is_template: true, title: '' } as any); openPage(id, 'center') }
const tplMenu = (e: MouseEvent) => openMenu(e, () => [
  { title: t('模板') }, ...templates.value.map((x): MenuItem => ({ emoji: x.icon ?? '📄', label: pageTitle(x), hint: def.value === x.id ? t('默认') : '', run: () => { db.create({ template: x.id, open: true }) }, })),
  { icon: FilePlus2, label: t('空白页面'), hint: def.value ? '' : t('默认'), run: () => { db.create({ template: null, open: true }) } },
  ...(db.structural.value && can(db.home.value, 'edit') ? [{ divider: true }, ...(templates.value.length ? [{ icon: LayoutTemplate, label: t('管理模板'), children: templates.value.map((x): MenuItem => ({ emoji: x.icon ?? '📄', label: pageTitle(x), children: [{ icon: PencilLine, label: t('编辑'), run: () => openPage(x.id, 'center') }, { icon: Star, label: def.value === x.id ? t('取消默认') : t('设为默认'), run: () => setDefault(def.value === x.id ? null : x.id) }, { icon: Trash2, label: t('删除'), danger: true, run: () => void commit({ op: 'page.trash', id: x.id }, { label: t('删除模板') }) }] })) }] : []), { icon: Plus, label: t('新建模板'), run: newTemplate }] : []),
] as MenuItem[], { width: 250, placement: 'bottom-end' })
/** 放不下时把视图标签收成一个下拉，例如开着侧边预览 */
const barEl = ref<HTMLElement | null>(null), barW = ref(1000), ro = new ResizeObserver(([e]) => { barW.value = e!.contentRect.width })
onMounted(() => ro.observe(barEl.value!))
onUnmounted(() => ro.disconnect())
const compact = computed(() => isMobile.value || barW.value < 560)
const iconsOf = (v: ViewType) => VIEW_ICONS[v]
/** 从标题过来：write 在空表里写第一条（返回是否接手了键盘），enter 选中第一格 */
defineExpose({ write: () => !!db.writable.value && can(p.id, 'content') && !db.rows.value.length && !!layout.value?.write?.(), enter: () => layout.value?.enter?.() })
</script>

<template>
  <div ref="root" class="dbv" :class="{ full, tile }">
    <div ref="barEl" class="bar">
      <div v-if="!full && !tile" class="ttl"><PageIcon v-if="db.page.value?.icon" :icon="db.page.value.icon" :size="20" /><input v-if="db.structural.value" class="nm" :value="db.page.value?.title" :placeholder="t('未命名数据库')" :aria-label="t('数据库名称')" @change="rename" @keydown.enter="!$event.isComposing && ($event.target as HTMLInputElement).blur()"><b v-else class="ellipsis">{{ pageTitle(db.page.value) }}</b><button v-tip="t('打开为整页')" class="icon-btn sm go" @click="openPage(id, openMode)"><ArrowUpRight :size="15" /></button></div>
      <div class="line">
        <button v-if="tile && tabs.length < 2" class="tname" :title="pageTitle(db.page.value)" @click="panel = { el: $event.currentTarget as Element }"><b class="ellipsis">{{ db.view.value?.name || viewLabel(db.type.value) }}</b><small class="ellipsis">{{ pageTitle(db.page.value) }}</small></button>
        <div v-else class="tabs" role="tablist">
          <template v-if="!compact"><button v-for="v in tabs" :key="v.id" role="tab" class="tab" :title="tabStyle === 'icon' ? v.name || viewLabel(v.type) : undefined" :aria-label="v.name || viewLabel(v.type)" :aria-selected="v.id === db.view.value?.id" :class="{ on: v.id === db.view.value?.id, over: overTab === v.id && dragTab }" :draggable="db.structural.value" @click="clickTab($event, v.id)" @contextmenu.prevent="db.select(v.id); panel = { el: $event.currentTarget as Element }" @dragstart="dragTab = v.id" @dragover="dragTab && ($event.preventDefault(), overTab = v.id)" @drop.prevent="dropTab" @dragend="dragTab = overTab = ''"><component v-if="tabStyle !== 'text'" :is="iconsOf(v.type)" :size="15" /><span v-if="tabStyle !== 'icon'" class="ellipsis">{{ v.name || viewLabel(v.type) }}</span></button><button v-if="db.structural.value" v-tip="t('新建视图')" class="icon-btn sm addv" @click="addView"><Plus :size="16" /></button></template>
          <button v-else-if="db.view.value" class="tab on" @click="allViews"><component :is="iconsOf(db.view.value.type)" :size="15" /><span class="ellipsis">{{ db.view.value.name || viewLabel(db.view.value.type) }}</span><ChevronDown :size="13" /></button>
        </div>
        <span class="grow" />
        <div class="tools" :class="{ slim: tile && isMobile }">
          <label v-if="db.type.value !== 'dashboard' && (searching || db.quick.value)" class="find"><Search :size="14" /><input v-model="db.quick.value" :placeholder="t('在视图中查找')" autofocus @vue:mounted="({ el }: any) => el.focus()" @keydown.esc.stop="db.quick.value = ''; searching = false" @blur="searching = false"><button v-if="db.quick.value" :aria-label="t('清除')" @mousedown.prevent="db.quick.value = ''"><X :size="13" /></button></label>
          <button v-else-if="db.type.value !== 'dashboard'" v-tip="t('查找')" class="icon-btn" @click="searching = true"><Search :size="16" /></button>
          <template v-if="!['form', 'dashboard'].includes(db.type.value)"><button v-tip="t('筛选')" class="icon-btn" :class="{ active: rules }" @click="onFilter"><ListFilter :size="16" /></button><button v-if="db.type.value !== 'chart'" v-tip="t('排序')" class="icon-btn" :class="{ active: sorts }" @click="onSort"><ArrowDownUp :size="16" /></button></template>
          <button v-if="db.structural.value && !isMobile && !tile" v-tip="t('自动化')" class="icon-btn" @click="autos = true"><Zap :size="16" /></button>
          <span v-if="tile && db.type.value === 'chart'" :id="`ct-${host}`" class="extra" />
          <button v-tip="t('视图设置')" class="icon-btn set" @click="panel = { el: $event.currentTarget as Element }"><component :is="isMobile ? Ellipsis : SlidersHorizontal" :size="16" /></button>
          <button v-if="tile && db.writable.value" v-tip="t('新建')" class="icon-btn" @click="add"><Plus :size="17" /></button><button v-if="tile" v-tip="t('打开为整页')" class="icon-btn" @click="openPage(id, openMode)"><ArrowUpRight :size="16" /></button>
          <div v-else-if="db.writable.value && can(id, 'content')" class="new"><button @click="add">{{ t('新建') }}</button><button :aria-label="t('模板')" @click="tplMenu"><ChevronDown :size="14" /></button></div>
        </div>
      </div>
      <FilterBar v-show="showBar && !['form', 'dashboard'].includes(db.type.value)" ref="bar" />
    </div>
    <div v-if="db.d.state.status === 'error'" class="empty"><b>{{ t('数据库加载失败') }}</b><button class="btn" @click="loadDatabase(id, true)">{{ t('重试') }}</button></div>
    <div v-else-if="!db.view.value" class="sk"><div v-for="i in 6" :key="i" class="skeleton" /></div>
    <component :is="LAYOUT[db.type.value]" v-else ref="layout" :key="db.view.value.id + db.type.value" :comments="comments" @filter="filterBy" />
    <Popover v-if="panel" :anchor="panel.el" :width="316" @close="panel = null"><ViewPanel :start="panel.start" @close="panel = null" @filter="showBar = true" @sort="showBar = true" @automations="autos = true" /></Popover>
    <Automations v-if="autos" @close="autos = false" />
  </div>
</template>

<style scoped>
.dbv { font: 14px/1.5 var(--font); container-type: normal; }
.bar { background: var(--bg); }
.full > .bar { position: sticky; left: 0; width: 100cqi; padding: 0 56px; }
.line { display: flex; align-items: center; gap: 8px; min-height: 40px; }
.ttl { display: flex; align-items: center; gap: 6px; font-size: 18px; } .ttl b, .nm { font-weight: 650; min-width: 0; } .nm { border: 0; background: none; outline: none; color: inherit; font-size: inherit; padding: 2px 0; field-sizing: content; max-width: 100%; border-radius: var(--r-1); } .nm::placeholder { color: var(--fg-4); } .go { opacity: 0; } .ttl:hover .go, .go:focus-visible { opacity: 1; }
.tabs { display: flex; align-items: center; gap: 2px; min-width: 0; overflow-x: auto; scrollbar-width: none; margin-left: -8px; }
.tab { display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 9px; border-radius: var(--r-2); color: var(--fg-3); max-width: 180px; flex: none; font-weight: 500; } .tab:hover { background: var(--bg-hover); } .tab.on { color: var(--fg); background: var(--bg-hover); } .over { box-shadow: -2px 0 0 var(--accent); }
.addv { opacity: 0; } .dbv:hover .addv, .addv:focus-visible { opacity: 1; }
.tools { display: flex; align-items: center; gap: 1px; flex: none; }
.find { display: flex; align-items: center; gap: 6px; height: 28px; padding: 0 9px; border-radius: 14px; background: var(--bg-hover); color: var(--fg-3); } .find input { width: 130px; border: 0; background: none; outline: none; color: var(--fg); }
.new { display: flex; margin-left: 8px; border-radius: var(--r-2); overflow: hidden; background: var(--accent); color: var(--accent-fg); } .new button { height: 28px; padding: 0 11px; font-weight: 550; } .new button + button { padding: 0 6px; border-left: 1px solid rgba(255, 255, 255, .25); } .new button:hover { background: rgba(255, 255, 255, .13); }
.sk { padding: 14px 56px; display: grid; gap: 10px; } .sk .skeleton { height: 26px; }
@container (max-width: 820px) { .full > .bar { padding-inline: 32px; } }
@media (max-width: 760px) { .full > .bar { padding-inline: 14px; } .find input { width: 90px; font-size: 16px; } }
/* 仪表盘组件：标题和工具收成一行，工具在悬停时出现 */
.tile > .bar { position: sticky; top: 0; left: 0; z-index: 8; padding: 6px 8px 0 14px; } .tile .line { min-height: 32px; } .tile > :not(.bar) { padding-inline: 14px !important; } .tile .tools { position: absolute; right: 8px; top: 6px; height: 32px; padding-left: 6px; background: var(--bg); opacity: 0; transition: opacity .12s; } .tile:hover .tools, .tile .tools:focus-within { opacity: 1; }
.extra { display: contents; }
.tname { display: flex; align-items: baseline; gap: 8px; min-width: 0; font-size: 14px; } .tname b { font-weight: 600; } .tname small { font-size: 12px; color: var(--fg-3); opacity: 0; transition: opacity .12s; } .tile:hover .tname small { opacity: 1; }
@media (hover: none) { .tile .tools { opacity: 1; } .slim > :not(.set) { display: none; } }
@media print { .tools, .addv { display: none; } }
</style>
