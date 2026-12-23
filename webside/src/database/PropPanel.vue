<script setup lang="ts">
/** 属性设置：名称、说明、类型与各类型的专属选项。 */
import { Check, ChevronRight, Copy, GripVertical, Info, MoreHorizontal, Plus, Repeat, Sigma, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { colorName } from '@/lib/colors'
import { t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import { dbRows, dbs, liveProps, rec } from '@/store/records'
import { commit } from '@/store/tx'
import { openMenu, toast, type MenuItem } from '@/store/ui'
import { can, defaultOptions, page, pageTitle } from '@/store/workspace'
import type { Option, Page, Prop, PropType } from '@/types'
import PagePicker from '@/ui/PagePicker.vue'
import Popover from '@/ui/Popover.vue'
import ActionsEditor from './ActionsEditor.vue'
import { ADDABLE, propLabel } from './ctx'
import { calcLabel, calcOptions, ensureDb, linkIds, LINKS, options, STATUS, statusGroup } from './engine'
import FormulaEditor from './FormulaEditor.vue'
import { PROP_ICONS } from './icons'
import OptionTag from './OptionTag.vue'
import { COLORS } from '@/lib/colors'
import { canLimit, newOption, optionsOp } from './values'

const p = defineProps<{ prop: Prop; row?: Page; focusName?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const live = computed(() => dbs.get(p.prop.database_id)?.props.get(p.prop.id) ?? p.prop)
const c = computed(() => live.value.config), T = computed(() => live.value.type)
const editable = computed(() => can(p.prop.database_id, 'edit') && !rec.get(p.prop.database_id)?.settings?.locked)
const upd = (set: Record<string, any>, label = t('编辑属性')) => void commit({ op: 'prop.update', database_id: p.prop.database_id, id: p.prop.id, set }, { label })
const cfg = (x: Record<string, any>) => upd({ config: Object.fromEntries(Object.entries(x).map(([k, v]) => [k, v === undefined || v === '' ? null : v])) })
const rename = (v: string) => { const s = v.trim(); if (s && s !== live.value.name) upd({ name: s }, t('重命名属性')) }
const describing = ref(!!live.value.description), formula = ref<Element | null>(null), pickDb = ref<Element | null>(null), pending = ref<PropType | null>(null)

// ── 类型 ─────────────────────────────────────────────────
const typeItems = (): MenuItem[] => ADDABLE.map((x) => ({ icon: PROP_ICONS[x], label: propLabel(x), checked: x === T.value, run: (e) => convert(x, e) }))
let anchor: Element | null = null
function convert(x: PropType, _e?: Event, config?: Record<string, any>) {
  if (x === T.value && !config) return
  if (x === 'relation' && !config) { pending.value = x; pickDb.value = anchor; return }
  void commit({ op: 'prop.convert', database_id: p.prop.database_id, id: p.prop.id, type: x, config: config ?? (x === 'status' && !options(live.value).length ? { options: defaultOptions.status() } : {}) }, { label: t('更改属性类型') }).then((ok) => { if (ok && x === 'formula') formula.value = anchor })
}
const chooseType = (e: MouseEvent) => { anchor = e.currentTarget as Element; openMenu(e, typeItems, { search: true, width: 220 }) }

// ── 选项 ─────────────────────────────────────────────────
const opts = computed(() => options(live.value)), adding = ref(''), drag = ref('')
const saveOpts = (l: Option[], label = t('编辑选项')) => void commit(optionsOp(live.value, l), { label })
function addOpt(group?: Option['group']) { const s = adding.value.trim(); if (!s) return; if (!opts.value.some((o) => o.name.toLowerCase() === s.toLowerCase())) saveOpts([...opts.value, { ...newOption(live.value, s), ...(group ? { group } : {}) }], t('新建选项')); adding.value = '' }
function moveOpt(to: string, group?: Option['group']) {
  const l = [...opts.value], i = l.findIndex((o) => o.id === drag.value)
  if (i < 0 || drag.value === to) return
  const [x] = l.splice(i, 1), j = to ? l.findIndex((o) => o.id === to) : l.length
  l.splice(j, 0, group ? { ...x!, group } : x!)
  saveOpts(l, t('调整选项顺序'))
}
const optMenu = (e: MouseEvent, o: Option) => openMenu(e, () => { const cur = options(live.value).find((x) => x.id === o.id) ?? o; return [...(T.value === 'status' ? [{ title: t('分组') }, ...STATUS.map((g): MenuItem => ({ label: statusGroup(g), checked: (cur.group ?? 'todo') === g, run: () => saveOpts(opts.value.map((x) => (x.id === o.id ? { ...x, group: g } : x))) })), { divider: true }] : []), { title: t('颜色') }, ...COLORS.map((k): MenuItem => ({ label: colorName(k), color: `var(--t-${k})`, checked: (cur.color ?? 'gray') === k, run: () => saveOpts(opts.value.map((x) => (x.id === o.id ? { ...x, color: k } : x))) })), { divider: true }, { icon: Trash2, label: t('删除选项'), danger: true, run: () => saveOpts(opts.value.filter((x) => x.id !== o.id), t('删除选项')) }] })
const renameOpt = (o: Option, v: string) => { if (v.trim() && v.trim() !== o.name) saveOpts(opts.value.map((x) => (x.id === o.id ? { ...x, name: v.trim() } : x))) }
const sortOpts = () => saveOpts([...opts.value].sort((a, b) => a.name.localeCompare(b.name)), t('调整选项顺序'))

// ── 关联 / 汇总 ──────────────────────────────────────────
const mirror = computed(() => (c.value.mirror_id ? ensureDb(c.value.database_id)?.props.get(c.value.mirror_id) : undefined))
async function toggleMirror() {
  const other = c.value.database_id as string
  if (mirror.value && !mirror.value.deleted_at) { void commit([{ op: 'prop.update', database_id: p.prop.database_id, id: p.prop.id, set: { config: { mirror_id: null } } }, { op: 'prop.delete', database_id: other, id: mirror.value.id }], { label: t('双向关联') }); return }
  if (!can(other, 'edit')) { toast(t('没有编辑「{name}」的权限', { name: pageTitle(page(other)) }), { kind: 'error' }); return }
  const id = shortId(), od = ensureDb(other), pos = posBetween(od ? liveProps(od).at(-1)?.position : null, null)
  void commit([{ op: 'prop.create', database_id: other, id, name: pageTitle(page(p.prop.database_id)), type: 'relation', config: { database_id: p.prop.database_id, mirror_id: p.prop.id }, position: pos }, { op: 'prop.update', database_id: p.prop.database_id, id: p.prop.id, set: { config: { mirror_id: id } } }], { label: t('双向关联') })
}
const relations = computed(() => { const d = dbs.get(p.prop.database_id); return d ? liveProps(d).filter((x) => LINKS.includes(x.type)) : [] })
const relOf = computed(() => relations.value.find((x) => x.id === c.value.relation_prop))
/** 这一列链接到了哪些表，多的在前 */
const sourcesOf = (x: Prop) => { const n = new Map<string, number>(); for (const r of dbRows(dbs.get(x.database_id)!)) for (const i of linkIds(r, x)) { const k = page(i)?.db_id; if (k) n.set(k, (n.get(k) ?? 0) + 1) } return [...n].sort((a, b) => b[1] - a[1]).map(([k]) => k) }
const sources = computed(() => { const r = relOf.value; if (!r || r.type === 'relation') return []; const l = sourcesOf(r), at = c.value.target_db; return at && !l.includes(at) ? [...l, at] : l })
const fromDb = computed(() => (relOf.value?.type === 'relation' ? relOf.value.config.database_id : c.value.target_db) as string | undefined)
function setRel(id: string) { const r = relations.value.find((x) => x.id === id)!; cfg({ relation_prop: id, target_db: r.type === 'relation' ? undefined : sourcesOf(r)[0], target_prop: 'title', fn: 'show_original' }) }
const targets = computed(() => { if (relOf.value && !fromDb.value) return liveProps(dbs.get(p.prop.database_id)!).filter((x) => x.type === 'title'); const d = relOf.value && ensureDb(fromDb.value!); return d ? liveProps(d).filter((x) => x.type !== 'button' && x.id !== p.prop.id) : [] })
const target = computed(() => (fromDb.value ? targets.value.find((x) => x.id === c.value.target_prop) : targets.value[0]))
const fns = computed(() => ['show_original', 'show_unique', ...(target.value ? calcOptions(target.value) : ['count_all'])])
const isNum = computed(() => T.value === 'number' || T.value === 'formula' || (T.value === 'rollup' && !!c.value.fn && !c.value.fn.startsWith('show')))
const FORMATS = computed<[string, string][]>(() => [['', t('普通')], ['comma', t('千位分隔')], ['percent', t('百分比')], ['JPY', t('日元') + ' ¥'], ['CNY', t('人民币') + ' ¥'], ['USD', t('美元') + ' $'], ['EUR', t('欧元') + ' €'], ['GBP', t('英镑') + ' £'], ['KRW', t('韩元') + ' ₩'], ['TWD', t('新台币') + ' $'], ['HKD', t('港币') + ' $']])
const isDate = computed(() => ['date', 'created_time', 'updated_time'].includes(T.value))
const val = (e: Event) => (e.target as HTMLInputElement).value

// ── 整体操作 ─────────────────────────────────────────────
function duplicate() { const id = shortId(), l = liveProps(dbs.get(p.prop.database_id)!), i = l.findIndex((x) => x.id === p.prop.id); void commit({ op: 'prop.create', database_id: p.prop.database_id, id, name: `${live.value.name} (1)`, type: T.value, config: T.value === 'relation' ? { ...c.value, mirror_id: undefined } : c.value, position: posBetween(live.value.position, l[i + 1]?.position) }, { label: t('复制属性') }); emit('close') }
function remove() { void commit({ op: 'prop.delete', database_id: p.prop.database_id, id: p.prop.id }, { label: t('删除属性') }); toast(t('已删除属性「{name}」', { name: live.value.name }), { action: { label: t('撤销'), run: () => void commit({ op: 'prop.restore', database_id: p.prop.database_id, id: p.prop.id }, { undo: false }) } }); emit('close') }
</script>

<template>
  <div class="pp scroll">
    <div class="row head"><component :is="PROP_ICONS[T]" :size="17" class="dim" /><input class="input sm" :value="live.name" :autofocus="focusName" :readonly="!editable" :aria-label="t('属性名称')" @change="rename(val($event))" @keydown.enter="($event.target as HTMLInputElement).blur(); emit('close')"><button class="icon-btn" :class="{ on: describing }" :aria-label="t('说明')" @click="describing = !describing"><Info :size="15" /></button></div>
    <textarea v-if="describing" class="input sm desc" rows="2" :value="live.description" :placeholder="t('写给协作者的说明')" @change="upd({ description: val($event) || null })" />
    <template v-if="editable">
      <button v-if="T !== 'title'" class="opt" @click="chooseType"><Repeat :size="15" class="dim" /><span class="grow">{{ t('类型') }}</span><span class="dimmer">{{ propLabel(T) }}</span><ChevronRight :size="14" class="dimmer" /></button>

      <template v-if="T === 'select' || T === 'multi_select' || T === 'status'">
        <div class="divider" /><div class="sec">{{ t('选项') }}<button v-if="opts.length > 2 && T !== 'status'" class="lnk" @click="sortOpts">{{ t('按名称排序') }}</button></div>
        <div v-for="g in T === 'status' ? STATUS : [null]" :key="g ?? 'all'" @dragover.prevent @drop.prevent="moveOpt('', g ?? undefined)">
          <div v-if="g" class="sub">{{ statusGroup(g) }}</div>
          <div v-for="o in g ? opts.filter((x) => (x.group ?? 'todo') === g) : opts" :key="o.id" class="o" draggable="true" @dragstart.stop="drag = o.id" @dragover.prevent @drop.prevent.stop="moveOpt(o.id, g ?? undefined)"><GripVertical :size="13" class="grip" /><OptionTag :name="o.name" :color="o.color" :dot="T === 'status'" class="tagw" /><input class="nm" :value="o.name" :aria-label="t('选项名称')" @change="renameOpt(o, val($event))"><button class="icon-btn sm" :aria-label="t('更多')" @click="optMenu($event, o)"><MoreHorizontal :size="15" /></button></div>
        </div>
        <form class="row addo" @submit.prevent="addOpt()"><Plus :size="14" class="dimmer" /><input v-model="adding" class="input sm" :placeholder="t('新选项，回车添加')"></form>
      </template>

      <template v-else-if="T === 'relation'">
        <button class="opt" @click="pickDb = $event.currentTarget as Element"><span class="grow">{{ t('关联到') }}</span><span class="dimmer ellipsis" style="max-width: 130px">{{ pageTitle(page(c.database_id)) }}</span></button>
        <button class="opt" @click="cfg({ limit: c.limit === 1 ? undefined : 1 })"><span class="grow">{{ t('只能选一项') }}</span><span class="switch" :class="{ on: c.limit === 1 }" /></button>
        <button class="opt" @click="toggleMirror"><span class="grow">{{ t('在对方数据库中显示') }}</span><span class="switch" :class="{ on: mirror && !mirror.deleted_at }" /></button>
      </template>

      <template v-else-if="T === 'rollup'">
        <label class="opt"><span>{{ t('沿着哪一列') }}</span><select class="input sm" :value="c.relation_prop ?? ''" @change="setRel(val($event))"><option value="" disabled>{{ t('选择…') }}</option><option v-for="x in relations" :key="x.id" :value="x.id">{{ x.name }}</option></select></label>
        <div v-if="!relations.length" class="hint" style="padding: 4px 8px">{{ t('先添加一列「自由链接」「关联」或「反向链接」，才能汇总对方的数据。') }}</div>
        <label v-if="relOf && relOf.type !== 'relation'" class="opt"><span>{{ t('只看哪张表') }}</span><select class="input sm" :value="c.target_db ?? ''" @change="cfg({ target_db: val($event) || undefined, target_prop: 'title', fn: 'show_original' })"><option value="">{{ t('不限（所有链接）') }}</option><option v-for="i in sources" :key="i" :value="i">{{ pageTitle(page(i)) }}</option></select></label>
        <label v-if="relOf && fromDb" class="opt"><span>{{ t('目标属性') }}</span><select class="input sm" :value="c.target_prop ?? ''" @change="cfg({ target_prop: val($event), fn: 'show_original' })"><option v-for="x in targets" :key="x.id" :value="x.id">{{ x.name }}</option></select></label>
        <label v-if="target" class="opt"><span>{{ t('计算方式') }}</span><select class="input sm" :value="c.fn ?? 'show_original'" @change="cfg({ fn: val($event) })"><option v-for="f in fns" :key="f" :value="f">{{ calcLabel(f) }}</option></select></label>
      </template>

      <button v-else-if="T === 'formula'" class="opt" @click="formula = $event.currentTarget as Element"><Sigma :size="15" class="dim" /><span class="grow">{{ t('编辑公式') }}</span><ChevronRight :size="14" class="dimmer" /></button>
      <label v-else-if="T === 'unique_id'" class="opt"><span>{{ t('前缀') }}</span><input class="input sm" :value="c.prefix" maxlength="12" placeholder="TASK" @change="cfg({ prefix: val($event).trim().replace(/-+$/, '') })"></label>
      <template v-else-if="T === 'button'"><label class="opt"><span>{{ t('按钮文字') }}</span><input class="input sm" :value="c.label" :placeholder="live.name" @change="cfg({ label: val($event) })"></label><div class="sec">{{ t('点击时') }}</div><ActionsEditor :model-value="c.actions ?? []" :database-id="prop.database_id" button class="acts" @update:model-value="cfg({ actions: $event })" /></template>
      <button v-else-if="T === 'person'" class="opt" @click="cfg({ limit: c.limit === 1 ? undefined : 1 })"><span class="grow">{{ t('只能选一位') }}</span><span class="switch" :class="{ on: c.limit === 1 }" /></button>

      <label v-if="isDate" class="opt"><span>{{ t('日期格式') }}</span><select class="input sm" :value="c.format ?? 'auto'" @change="cfg({ format: val($event) === 'auto' ? undefined : val($event) })"><option value="auto">{{ t('自动') }}</option><option value="full">{{ t('完整（含星期）') }}</option><option value="ymd">2026-01-31</option><option value="slash">2026/01/31</option><option value="relative">{{ t('相对（今天、3 天后）') }}</option></select></label>
      <template v-if="isNum">
        <label class="opt"><span>{{ t('数字格式') }}</span><select class="input sm" :value="c.format ?? ''" @change="cfg({ format: val($event) })"><option v-for="f in FORMATS" :key="f[0]" :value="f[0]">{{ f[1] }}</option></select></label>
        <label class="opt"><span>{{ t('小数位') }}</span><select class="input sm" :value="c.decimals ?? ''" @change="cfg({ decimals: val($event) === '' ? undefined : Number(val($event)) })"><option value="">{{ t('自动') }}</option><option v-for="n in 6" :key="n" :value="n - 1">{{ n - 1 }}</option></select></label>
        <label class="opt"><span>{{ t('显示为') }}</span><select class="input sm" :value="c.show ?? 'number'" @change="cfg({ show: val($event) === 'number' ? undefined : val($event) })"><option value="number">{{ t('数字') }}</option><option value="bar">{{ t('进度条') }}</option><option value="ring">{{ t('圆环') }}</option></select></label>
        <template v-if="c.show"><label class="opt"><span>{{ t('满格值') }}</span><input class="input sm" inputmode="decimal" :value="c.max" :placeholder="c.format === 'percent' ? '1' : '100'" @change="cfg({ max: Number(val($event)) || undefined })"></label><div class="cols"><button v-for="k in COLORS" :key="k" :aria-label="colorName(k)" :style="{ background: `var(--c-${k})` }" @click="cfg({ color: k })"><Check v-if="(c.color ?? 'green') === k" :size="11" color="#fff" /></button></div></template>
      </template>

      <template v-if="T !== 'title'">
        <div class="divider" />
        <label class="opt"><span>{{ t('在页面中') }}</span><select class="input sm" :value="c.visibility ?? 'show'" @change="cfg({ visibility: val($event) === 'show' ? undefined : val($event) })"><option value="show">{{ t('始终显示') }}</option><option value="nonempty">{{ t('为空时收起') }}</option><option value="hide">{{ t('始终收起') }}</option></select></label>
        <label v-if="canLimit(T)" class="opt"><span>{{ t('列权限') }}</span><select class="input sm" :value="c.restrict ?? ''" @change="cfg({ restrict: val($event) })"><option value="">{{ t('不限') }}</option><option v-if="T !== 'formula' && T !== 'rollup'" value="locked">{{ t('其他人只读') }}</option><option value="hidden">{{ t('其他人看不到') }}</option></select></label>
        <div v-if="canLimit(T) && c.restrict" class="hint" style="padding: 0 8px 6px">{{ c.restrict === 'hidden' ? t('只有「可编辑」以上权限的人看得到。搜索、导出、公开页面里也不会出现；引用它的公式，其他人算不出结果。') : t('只有「可编辑」以上权限的人能改，其他人只能看。') }}</div>
        <button class="opt" @click="duplicate"><Copy :size="15" class="dim" />{{ t('复制属性') }}</button>
        <button class="opt danger" @click="remove"><Trash2 :size="15" />{{ t('删除属性') }}</button>
      </template>
    </template>
    <Popover v-if="formula" :anchor="formula" placement="right-start" width="auto" @close="formula = null"><FormulaEditor :prop="live" :row="row" @close="formula = null" /></Popover>
    <PagePicker v-if="pickDb" :anchor="pickDb" kind="database" @close="pickDb = null; pending = null" @pick="(id) => { pickDb = null; if (pending || T !== 'relation') convert('relation', undefined, { database_id: id }); else if (id !== c.database_id) convert('relation', undefined, { ...c, database_id: id, mirror_id: undefined }); pending = null }" />
  </div>
</template>

<style scoped>
.pp { padding: 8px; }
.head { gap: 7px; padding: 0 2px 6px 6px; }
.desc { margin-bottom: 6px; font-size: 13px; }
.opt { display: flex; align-items: center; gap: 9px; width: 100%; min-height: 31px; padding: 2px 8px; border-radius: var(--r-2); }
button.opt:hover { background: var(--bg-hover); }
label.opt > span { flex: 1; }
label.opt > .input { width: 148px; }
.danger { color: var(--danger); }
.sec { display: flex; justify-content: space-between; padding: 4px 8px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.lnk { font-weight: 500; color: var(--accent-text); }
.sub { padding: 5px 8px 1px; font-size: 12px; color: var(--fg-3); }
.o { display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 2px 0 4px; border-radius: var(--r-2); position: relative; }
.o:hover { background: var(--bg-hover); }
.grip { color: var(--fg-4); cursor: grab; }
.tagw { max-width: 160px; }
.nm { flex: 1; min-width: 0; height: 26px; border: 0; background: none; padding: 0 6px; border-radius: 4px; opacity: 0; } .o:hover .nm { opacity: .55; } .nm:focus { opacity: 1 !important; background: var(--bg); box-shadow: 0 0 0 1.5px var(--accent); outline: none; }
.addo { padding: 4px 4px 2px 6px; }
.acts { padding: 4px; }
.cols { display: flex; gap: 6px; padding: 5px 8px; } .cols button { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; }
</style>
