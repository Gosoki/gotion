<script setup lang="ts">
/** 视图设置：布局、属性、分组、打开方式……一个面板里逐级进入。 */
import { Archive, ArrowDownUp, ArrowLeft, CalendarPlus, Check, ChevronRight, Copy, Eye, Group as GroupIcon, Layers, LayoutTemplate, Link2, ListFilter, ListTree, Lock, PaintBucket, PanelRight, PanelTop, Plus, Rows3, SlidersHorizontal, Trash2, Zap } from '@lucide/vue'
import { computed, ref } from 'vue'
import { COLORS, colorName } from '@/lib/colors'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import { copyText, download } from '@/lib/util'
import { pageUrl } from '@/store/nav'
import { dbState, dbViews } from '@/store/records'
import { sourcesOf } from '@/store/sources'
import { commit } from '@/store/tx'
import { session } from '@/store/session'
import { panels, prefs, toast } from '@/store/ui'
import { can, canExport, pageTitle, viewLabel } from '@/store/workspace'
import type { Op, ViewConfig, ViewType, Widget } from '@/types'
import CalendarFeed from './CalendarFeed.vue'
import { csvOf } from './collect'
import { defaultConfig, useDb } from './ctx'
import { countRules, GROUPABLE, kindOf, OPS } from './engine'
import FilterGroupEditor from './FilterGroupEditor.vue'
import { PROP_ICONS, VIEW_ICONS } from './icons'
import PropPanel from './PropPanel.vue'
import PropsList from './PropsList.vue'
import SourcesPanel from './SourcesPanel.vue'

const db = useDb()
const emit = defineEmits<{ close: []; filter: []; sort: []; automations: [] }>()
const props = defineProps<{ start?: string }>()
const stack = ref<string[]>(props.start ? [props.start] : []), at = computed(() => stack.value.at(-1) ?? '')
const go = (p: string) => stack.value.push(p)
const c = db.config, v = db.view, T = db.type
const TYPES = (['table', 'board', 'list', 'gallery', 'calendar', 'timeline', 'map', 'chart', 'dashboard', 'form', 'feed'] as ViewType[]).filter((x) => !db.tile || !['dashboard', 'form'].includes(x))
const TITLE = computed<Record<string, string>>(() => ({ layout: t('布局'), props: t('属性'), group: t('分组'), subgroup: t('二级分组'), colors: t('条件配色'), db: t('数据库'), sources: t('合并别的表'), feed: t('订阅到日历') }))
const val = (e: Event) => (e.target as HTMLInputElement).value
const groupProps = computed(() => db.props.value.filter((p) => GROUPABLE.includes(p.type) && (T.value !== 'board' || !['title', 'text', 'url', 'email', 'phone'].includes(p.type))))
const group = computed(() => (c.value.group ? db.d.props.get(c.value.group.prop) : undefined)), dates = computed(() => db.props.value.filter((p) => ['date', 'created_time', 'updated_time', 'formula', 'rollup'].includes(p.type)))
function setType(x: ViewType) {
  if (!v.value || x === T.value) return
  const need = defaultConfig(x, db.props.value), patch = Object.fromEntries(Object.entries(need).filter(([k]) => c.value[k] === undefined))
  const renamed = v.value.name === viewLabel(T.value) || !v.value.name
  void commit({ op: 'view.update', id: v.value.id, set: { type: x, config: patch, ...(renamed ? { name: viewLabel(x) } : {}) } }, { label: t('更改布局') })
}
const rename = (s: string) => { if (v.value && s.trim() && s.trim() !== v.value.name) void commit({ op: 'view.update', id: v.value.id, set: { name: s.trim() } }, { label: t('重命名视图') }) }
/** 复制仪表盘时，每个组件的视图也各复制一份，两边互不影响 */
function cloneWidgets(l?: Widget[]) {
  const ops: Op[] = []
  return { ops, list: l?.map((w) => { const id = newId(); for (const x of dbViews(dbState(w.db), w.id)) ops.push({ op: 'view.create', id: newId(), database_id: w.db, host_id: id, name: x.name, type: x.type, config: x.config, position: x.position }); return { ...w, id } }) }
}
function duplicate() { const id = newId(), x = v.value!, i = db.views.value.indexOf(x); const w = cloneWidgets(c.value.widgets)
  void commit([...w.ops, { op: 'view.create', id, database_id: db.id, host_id: x.host_id, name: `${x.name} (1)`, type: x.type, config: { ...x.config, ...c.value, ...(w.list ? { widgets: w.list } : {}) }, position: posBetween(x.position, db.views.value[i + 1]?.position) }], { label: t('复制视图') }); db.select(id); emit('close') }
function remove() { if (db.views.value.length < 2) { toast(t('至少要保留一个视图')); return } const id = v.value!.id; db.select(db.views.value.find((x) => x.id !== id)!.id); void commit({ op: 'view.delete', id }, { label: t('删除视图') }); emit('close') }
const setG = (x: Record<string, any>) => db.set({ group: { ...c.value.group!, ...x } }, t('调整分组'))
type Rule = NonNullable<ViewConfig['colors']>[number]
const setRules = (l: Rule[]) => db.set({ colors: l.length ? l : undefined }, t('条件配色'))
const rule = (id: string, x: Partial<Rule>) => setRules(c.value.colors!.map((r) => (r.id === id ? { ...r, ...x } : r)))
function addRule() {
  const p = db.props.value.find((x) => x.type === 'status' || x.type === 'select') ?? db.props.value[0]!, l = c.value.colors ?? []
  setRules([...l, { id: shortId(), color: COLORS[(l.length * 3 + 4) % COLORS.length]!, on: 'row', filter: { and: [{ id: shortId(), prop: p.id, op: OPS[kindOf(p)][0]! }] } }])
}
const s = computed(() => db.page.value?.settings ?? {})
const setting = (x: Record<string, any>, label = t('更改数据库设置')) => void commit({ op: 'page.update', id: db.id, set: { settings: x } }, { label })
/** 子项：自动建一对互相指向的关联属性 */
function toggleSub() {
  if (s.value.subitems) { setting({ subitems: null }, t('关闭子项')); return }
  const up = shortId(), down = shortId(), last = db.props.value.at(-1)?.position, a = posBetween(last, null), b = posBetween(a, null)
  void commit([{ op: 'prop.create', database_id: db.id, id: up, name: t('上级项'), type: 'relation', config: { database_id: db.id, mirror_id: down, limit: 1 }, position: a }, { op: 'prop.create', database_id: db.id, id: down, name: t('子项'), type: 'relation', config: { database_id: db.id, mirror_id: up }, position: b }, { op: 'page.update', id: db.id, set: { settings: { subitems: { parent: up, child: down } } } }, ...(v.value && T.value === 'table' ? [{ op: 'view.update', id: v.value.id, set: { config: { hidden: [...(c.value.hidden ?? []), up, down] } } }] : [])], { label: t('启用子项') })
}
/** 依赖：自动建一对互相指向的关联列，并直接用上 */
function addDep() {
  const pre = shortId(), post = shortId(), last = db.props.value.at(-1)?.position, a = posBetween(last, null), b = posBetween(a, null), have = new Set(db.props.value.map((p) => p.name)), named = (n: string) => { let x = n; for (let i = 1; have.has(x); i++) x = `${n} ${i}`; return x }
  void commit([{ op: 'prop.create', database_id: db.id, id: pre, name: named(t('前置条目')), type: 'relation', config: { database_id: db.id, mirror_id: post }, position: a }, { op: 'prop.create', database_id: db.id, id: post, name: named(t('后续条目')), type: 'relation', config: { database_id: db.id, mirror_id: pre }, position: b }, { op: 'view.update', id: v.value!.id, set: { config: { depends_on: pre } } }], { label: t('启用依赖') })
}
const modes = computed(() => [['side', t('侧边预览')], ['center', t('居中预览')], ['full', t('整页')]] as const)
async function link() { await copyText(`${pageUrl(db.id)}?v=${v.value!.id}`); toast(t('链接已复制')) }
/** 订阅只支持真正的日期属性：公式和创建时间是在浏览器里算的 */
const feedProp = computed(() => { const x = T.value === 'calendar' && session.user ? db.d.props.get(c.value.date ?? '') : undefined; return x?.type === 'date' ? x : undefined })
function exportCsv() {
  if (!sourcesOf(db.id).length) { download(`/api/pages/${db.id}/export?format=csv`); return }
  const url = URL.createObjectURL(new Blob([csvOf(db.rows.value, db.props.value)], { type: 'text/csv' }))
  download(url, `${pageTitle(db.page.value)}.csv`)
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
const canLock = computed(() => can(db.id, 'edit'))
</script>

<template>
  <div class="vp scroll">
    <header v-if="at"><button class="icon-btn sm" :aria-label="t('返回')" @click="stack.pop()"><ArrowLeft :size="16" /></button><b>{{ at.startsWith('p:') ? t('编辑属性') : TITLE[at] }}</b></header>

    <template v-if="!at && v">
      <div class="row nm"><component :is="VIEW_ICONS[T]" :size="17" class="dim" /><input class="input sm" :value="v.name" :readonly="!db.structural.value" :aria-label="t('视图名称')" @change="rename(val($event))" @keydown.enter="($event.target as HTMLInputElement).blur()"></div>
      <button v-if="db.structural.value" class="opt" @click="go('layout')"><component :is="VIEW_ICONS[T]" :size="16" /><span>{{ t('布局') }}</span><em>{{ viewLabel(T) }}</em><ChevronRight :size="14" /></button>
      <button v-if="!['chart', 'form', 'dashboard'].includes(T)" class="opt" @click="go('props')"><Eye :size="16" /><span>{{ t('属性') }}</span><em>{{ t('显示 {n} 个', { n: db.shown.value.length }) }}</em><ChevronRight :size="14" /></button>
      <button v-if="!['form', 'dashboard'].includes(T)" class="opt" @click="emit('filter'); emit('close')"><ListFilter :size="16" /><span>{{ t('筛选') }}</span><em>{{ countRules(c.filter) || '' }}</em><ChevronRight :size="14" /></button>
      <button v-if="!['form', 'chart', 'dashboard'].includes(T)" class="opt" @click="emit('sort'); emit('close')"><ArrowDownUp :size="16" /><span>{{ t('排序') }}</span><em>{{ c.sorts?.length || '' }}</em><ChevronRight :size="14" /></button>
      <button v-if="['table', 'board', 'list', 'gallery', 'timeline'].includes(T)" class="opt" @click="go('group')"><GroupIcon :size="16" /><span>{{ t('分组') }}</span><em class="ellipsis">{{ group?.name ?? t('无') }}</em><ChevronRight :size="14" /></button>
      <button v-if="!['chart', 'form', 'feed', 'dashboard'].includes(T)" class="opt" @click="go('colors')"><PaintBucket :size="16" /><span>{{ t('条件配色') }}</span><em>{{ c.colors?.length || '' }}</em><ChevronRight :size="14" /></button>
      <template v-if="db.structural.value">
        <button class="opt" @click="emit('automations'); emit('close')"><Zap :size="16" /><span>{{ t('自动化') }}</span><ChevronRight :size="14" /></button>
        <button class="opt" @click="go('sources')"><Layers :size="16" /><span>{{ t('合并别的表') }}</span><em>{{ sourcesOf(db.id).length ? t('{n} 张', { n: sourcesOf(db.id).length }) : '' }}</em><ChevronRight :size="14" /></button>
        <button class="opt" @click="go('db')"><SlidersHorizontal :size="16" /><span>{{ t('数据库') }}</span><em>{{ t('子项、锁定、导入导出') }}</em><ChevronRight :size="14" /></button>
      </template>
      <div class="divider" />
      <button class="opt" @click="link"><Link2 :size="16" /><span>{{ t('复制视图链接') }}</span></button>
      <button v-if="feedProp" class="opt" @click="go('feed')"><CalendarPlus :size="16" /><span>{{ t('订阅到日历') }}</span><ChevronRight :size="14" /></button>
      <template v-if="db.structural.value"><button class="opt" @click="duplicate"><Copy :size="16" /><span>{{ t('复制视图') }}</span></button><button class="opt danger" @click="remove"><Trash2 :size="16" /><span>{{ t('删除视图') }}</span></button></template>
    </template>

    <template v-else-if="at === 'layout'">
      <div class="types"><button v-for="x in TYPES" :key="x" :class="{ on: x === T }" @click="setType(x)"><component :is="VIEW_ICONS[x]" :size="19" :stroke-width="1.6" />{{ viewLabel(x) }}</button></div>
      <template v-if="T === 'table'"><button role="switch" :aria-checked="!!(c.wrap)" class="opt" @click="db.set({ wrap: c.wrap ? undefined : true, wraps: undefined })"><span>{{ t('自动换行') }}</span><i class="switch" :class="{ on: c.wrap }" /></button></template>
      <label v-if="T === 'table'" class="opt"><span>{{ t('行高') }}</span><select class="input sm" :value="c.row_height ?? 'short'" @change="db.set({ row_height: val($event) as any })"><option value="short">{{ t('紧凑') }}</option><option value="medium">{{ t('适中') }}</option><option value="tall">{{ t('宽松') }}</option></select></label>
      <template v-if="T === 'gallery' || T === 'board'">
        <label class="opt"><span>{{ t('卡片预览') }}</span><select class="input sm" :value="c.card_cover ?? 'none'" @change="db.set({ card_cover: val($event) === 'none' ? undefined : val($event) })"><option value="none">{{ t('无') }}</option><option value="cover">{{ t('页面封面') }}</option><option value="content">{{ t('页面内容') }}</option><option v-for="p in db.props.value.filter((x) => x.type === 'files')" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
        <label class="opt"><span>{{ t('卡片大小') }}</span><select class="input sm" :value="c.card_size ?? 'medium'" @change="db.set({ card_size: val($event) as any })"><option value="small">{{ t('小') }}</option><option value="medium">{{ t('中') }}</option><option value="large">{{ t('大') }}</option></select></label>
        <button role="switch" :aria-checked="!!(c.cover_fit === 'contain')" v-if="c.card_cover && c.card_cover !== 'content'" class="opt" @click="db.set({ cover_fit: c.cover_fit === 'contain' ? undefined : 'contain' })"><span>{{ t('完整显示图片') }}</span><i class="switch" :class="{ on: c.cover_fit === 'contain' }" /></button>
        <button role="switch" :aria-checked="!!(c.color_columns !== false)" v-if="T === 'board'" class="opt" @click="db.set({ color_columns: c.color_columns === false ? undefined : false })"><span>{{ t('列背景着色') }}</span><i class="switch" :class="{ on: c.color_columns !== false }" /></button>
      </template>
      <template v-if="T === 'calendar' || T === 'timeline'">
        <label class="opt"><span>{{ T === 'calendar' ? t('日期依据') : t('开始日期') }}</span><select class="input sm" :value="c.date ?? ''" @change="db.set({ date: val($event) })"><option value="" disabled>{{ t('选择…') }}</option><option v-for="p in dates" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
        <label v-if="T === 'timeline'" class="opt"><span>{{ t('结束日期') }}</span><select class="input sm" :value="c.date_end ?? ''" @change="db.set({ date_end: val($event) || undefined })"><option value="">{{ t('用同一属性的区间') }}</option><option v-for="p in dates.filter((x) => x.id !== c.date)" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
        <label v-if="T === 'timeline'" class="opt"><span>{{ t('依赖关系') }}</span><select class="input sm" :value="c.depends_on ?? ''" @change="val($event) === '+' ? addDep() : db.set({ depends_on: val($event) || undefined })"><option value="">{{ t('不使用') }}</option><option v-for="p in db.props.value.filter((x) => x.type === 'relation' && x.config.database_id === db.id && x.id !== s.subitems?.parent && x.id !== s.subitems?.child)" :key="p.id" :value="p.id">{{ p.name }}</option><option v-if="db.structural.value" value="+">{{ t('＋ 新建「前置条目」列') }}</option></select></label>
        <template v-if="T === 'timeline' && c.depends_on">
          <label class="opt"><span>{{ t('前面的挪动后') }}</span><select class="input sm" :value="c.dep_shift ?? 'overlap'" @change="db.set({ dep_shift: val($event) === 'overlap' ? undefined : (val($event) as any) })"><option value="overlap">{{ t('撞上了才顺延') }}</option><option value="gap">{{ t('保持间隔一起挪') }}</option><option value="off">{{ t('后面的不动') }}</option></select></label>
          <button v-if="c.dep_shift !== 'off'" role="switch" :aria-checked="!!c.dep_workdays" class="opt" @click="db.set({ dep_workdays: c.dep_workdays ? undefined : true })"><span>{{ t('顺延时避开周末') }}</span><i class="switch" :class="{ on: c.dep_workdays }" /></button>
        </template>
        <label v-if="T === 'calendar'" class="opt"><span>{{ t('每周从') }}</span><select class="input sm" :value="prefs.weekStart" @change="prefs.weekStart = Number(val($event)) as 0 | 1"><option :value="1">{{ t('周一开始') }}</option><option :value="0">{{ t('周日开始') }}</option></select></label>
        <button v-if="T === 'calendar'" role="switch" :aria-checked="!c.hide_weekends" class="opt" @click="db.set({ hide_weekends: c.hide_weekends ? undefined : true })"><span>{{ t('显示周末') }}</span><i class="switch" :class="{ on: !c.hide_weekends }" /></button>
      </template>
      <label v-if="T === 'map'" class="opt"><span>{{ t('地点依据') }}</span><select class="input sm" :value="c.place ?? ''" @change="db.set({ place: val($event) })"><option value="" disabled>{{ t('选择…') }}</option><option v-for="p in db.props.value.filter((x) => x.type === 'place')" :key="p.id" :value="p.id">{{ p.name }}</option></select></label>
      <label v-if="s.subitems && ['table', 'list', 'timeline', 'board', 'gallery'].includes(T)" class="opt"><ListTree :size="16" /><span>{{ t('子项') }}</span><select class="input sm" :value="c.sub_show ?? ''" @change="db.set({ sub_show: (val($event) || undefined) as any }, t('子项'))"><option value="">{{ t('按层级显示') }}</option><option value="parents">{{ t('筛选只看上级') }}</option><option value="flat">{{ t('不分层级') }}</option></select></label>
      <button v-if="!['form', 'dashboard'].includes(T)" role="switch" :aria-checked="!!c.archived" class="opt" @click="db.set({ archived: c.archived ? undefined : true })"><Archive :size="16" /><span>{{ t('显示已归档的条目') }}</span><i class="switch" :class="{ on: c.archived }" /></button>
      <label v-if="!['chart', 'form', 'dashboard'].includes(T)" class="opt"><PanelRight :size="16" /><span>{{ t('条目打开方式') }}</span><select class="input sm" :value="c.open_in ?? ''" @change="db.set({ open_in: (val($event) || undefined) as any })"><option value="">{{ t('默认') }}</option><option v-for="m in modes" :key="m[0]" :value="m[0]">{{ m[1] }}</option></select></label>
    </template>

    <CalendarFeed v-else-if="at === 'feed' && feedProp" :database-id="db.id" :prop-id="feedProp.id" :prop-name="feedProp.name" />
    <PropsList v-else-if="at === 'props'" @edit="go('p:' + $event)" />
    <PropPanel v-else-if="at.startsWith('p:') && db.d.props.get(at.slice(2))" :key="at" :prop="db.d.props.get(at.slice(2))!" style="padding: 0" @close="stack.pop()" />

    <template v-else-if="at === 'group'">
      <button v-if="T !== 'board'" class="opt" @click="db.set({ group: undefined, subgroup: undefined })"><span>{{ t('不分组') }}</span><Check v-if="!group" :size="15" /></button>
      <button v-for="p in groupProps" :key="p.id" class="opt" @click="db.set({ group: { prop: p.id }, collapsed: undefined })"><component :is="PROP_ICONS[p.type]" :size="16" /><span class="ellipsis">{{ p.name }}</span><Check v-if="group?.id === p.id" :size="15" /></button>
      <template v-if="group">
        <div class="divider" />
        <label v-if="['date', 'created_time', 'updated_time'].includes(group.type)" class="opt"><span>{{ t('按') }}</span><select class="input sm" :value="c.group!.by ?? 'relative'" @change="setG({ by: val($event) })"><option value="relative">{{ t('相对时间') }}</option><option value="day">{{ t('天') }}</option><option value="week">{{ t('周') }}</option><option value="month">{{ t('月') }}</option><option value="year">{{ t('年') }}</option></select></label>
        <label v-if="group.type === 'status'" class="opt"><span>{{ t('按') }}</span><select class="input sm" :value="c.group!.by ?? ''" @change="setG({ by: val($event) || undefined })"><option value="">{{ t('选项') }}</option><option value="group">{{ t('待办 / 进行中 / 完成') }}</option></select></label>
        <label v-if="group.type === 'number'" class="opt"><span>{{ t('区间大小') }}</span><input class="input sm" inputmode="decimal" :value="c.group!.by" :placeholder="t('不合并')" @change="setG({ by: val($event) || undefined })"></label>
        <label v-if="['text', 'title', 'url', 'email'].includes(group.type)" class="opt"><span>{{ t('按') }}</span><select class="input sm" :value="c.group!.by ?? ''" @change="setG({ by: val($event) || undefined })"><option value="">{{ t('完整内容') }}</option><option value="alpha">{{ t('首字') }}</option></select></label>
        <label class="opt"><span>{{ t('组的顺序') }}</span><select class="input sm" :value="c.group!.sort ?? 'asc'" @change="setG({ sort: val($event) === 'asc' ? undefined : val($event) })"><option value="asc">{{ t('正序') }}</option><option value="desc">{{ t('倒序') }}</option></select></label>
        <button role="switch" :aria-checked="!!(c.group!.hide_empty)" class="opt" @click="setG({ hide_empty: c.group!.hide_empty ? undefined : true })"><span>{{ t('隐藏空组') }}</span><i class="switch" :class="{ on: c.group!.hide_empty }" /></button>
        <button v-if="c.group!.hidden?.length" class="opt" @click="setG({ hidden: undefined })"><span>{{ t('显示 {n} 个已隐藏的组', { n: c.group!.hidden!.length }) }}</span></button>
        <button v-if="T === 'board'" class="opt" @click="go('subgroup')"><Rows3 :size="16" /><span>{{ t('二级分组（泳道）') }}</span><em>{{ c.subgroup ? db.d.props.get(c.subgroup.prop)?.name : t('无') }}</em><ChevronRight :size="14" /></button>
      </template>
    </template>
    <template v-else-if="at === 'subgroup'"><button class="opt" @click="db.set({ subgroup: undefined })"><span>{{ t('不分组') }}</span><Check v-if="!c.subgroup" :size="15" /></button><button v-for="p in groupProps.filter((x) => x.id !== group?.id)" :key="p.id" class="opt" @click="db.set({ subgroup: { prop: p.id } })"><component :is="PROP_ICONS[p.type]" :size="16" /><span class="ellipsis">{{ p.name }}</span><Check v-if="c.subgroup?.prop === p.id" :size="15" /></button></template>

    <template v-else-if="at === 'colors'">
      <p class="hint" style="padding: 0 8px 8px">{{ t('满足条件的条目自动上色，靠上的规则优先。') }}</p>
      <section v-for="r in c.colors ?? []" :key="r.id" class="cr">
        <FilterGroupEditor :group="r.filter" :props="db.props.value" :depth="0" @change="rule(r.id, { filter: $event })" />
        <div class="sws"><button v-for="x in COLORS" :key="x" :class="{ on: r.color === x }" :style="{ background: `var(--t-${x})` }" :aria-label="colorName(x)" :aria-pressed="r.color === x" @click="rule(r.id, { color: x })" /></div>
        <div class="row"><select class="input sm grow" :value="r.on" :aria-label="t('上色范围')" @change="rule(r.id, { on: val($event) })"><option value="row">{{ t('整个条目') }}</option><option v-for="p in db.props.value" :key="p.id" :value="p.id">{{ t('只给「{name}」', { name: p.name }) }}</option></select><button class="icon-btn sm" :aria-label="t('删除规则')" @click="setRules(c.colors!.filter((x) => x.id !== r.id))"><Trash2 :size="15" /></button></div>
      </section>
      <button class="opt" @click="addRule"><Plus :size="16" /><span>{{ t('添加规则') }}</span></button>
    </template>

    <SourcesPanel v-else-if="at === 'sources'" />
    <template v-else-if="at === 'db'">
      <button role="switch" :aria-checked="!!(s.subitems)" class="opt" @click="toggleSub"><ListTree :size="16" /><span>{{ t('子项') }}</span><i class="switch" :class="{ on: s.subitems }" /></button>
      <button role="switch" :aria-checked="!!(s.locked)" v-if="canLock" class="opt" @click="setting({ locked: s.locked ? null : true }); emit('close')"><Lock :size="16" /><span>{{ t('锁定结构') }}</span><i class="switch" :class="{ on: s.locked }" /></button>
      <label class="opt"><PanelRight :size="16" /><span>{{ t('条目默认打开方式') }}</span><select class="input sm" :value="s.open_in ?? 'side'" @change="setting({ open_in: val($event) })"><option v-for="m in modes" :key="m[0]" :value="m[0]">{{ m[1] }}</option></select></label>
      <label class="opt"><PanelTop :size="16" /><span>{{ t('视图标签') }}</span><select class="input sm" :value="s.tabs ?? ''" @change="setting({ tabs: val($event) || null })"><option value="">{{ t('图标和文字') }}</option><option value="text">{{ t('仅文字') }}</option><option value="icon">{{ t('仅图标') }}</option></select></label>
      <button class="opt" @click="panels.importer = { parent_id: db.id }; emit('close')"><LayoutTemplate :size="16" /><span>{{ t('导入 CSV 到此数据库') }}</span></button>
      <button v-if="canExport()" class="opt" @click="exportCsv"><Copy :size="16" /><span>{{ t('导出 CSV') }}</span></button>
    </template>
  </div>
</template>

<style scoped>
.vp { padding: 8px; }
header { display: flex; align-items: center; gap: 6px; padding: 0 2px 8px; }
header b { font-weight: 600; }
.nm { padding: 0 2px 6px 6px; }
.opt { display: flex; align-items: center; gap: 9px; width: 100%; min-height: 32px; padding: 2px 8px; border-radius: var(--r-2); }
button.opt:hover { background: var(--bg-hover); }
.opt > svg { color: var(--fg-2); } .opt > span { flex: 1; min-width: 0; }
.opt em { font-style: normal; color: var(--fg-3); max-width: 140px; }
.opt > .input { width: 138px; flex: none; }
.danger, .danger svg { color: var(--danger) !important; }
.cr { display: grid; gap: 10px; padding: 10px; margin-bottom: 8px; border-radius: var(--r-2); box-shadow: 0 0 0 1px var(--line); }
.cr :deep(.r) { flex-wrap: wrap; } .cr :deep(.lead) { width: auto; min-width: 20px; } .cr :deep(.v) { flex-basis: 60%; }
.sws { display: flex; gap: 7px; } .sws button { width: 20px; height: 20px; border-radius: 50%; } .sws .on { box-shadow: 0 0 0 2px var(--bg-raise), 0 0 0 4px var(--accent); }
.types { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; padding-bottom: 8px; }
.types button { display: flex; flex-direction: column; align-items: center; gap: 5px; padding: 10px 4px 8px; border-radius: var(--r-2); border: 1px solid var(--line); color: var(--fg-2); font-size: 12.5px; }
.types button:hover { background: var(--bg-hover); }
.types .on { border-color: var(--accent); background: var(--accent-soft); color: var(--accent-text); }
</style>
