<script setup lang="ts">
/** 视图上方的排序 / 筛选胶囊。 */
import { ArrowDownUp, ArrowUp, ArrowDown, ChevronDown, GripVertical, Plus, Trash2, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { member } from '@/store/records'
import { openMenu, type MenuItem } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import type { FilterGroup, FilterNode, FilterRule, Prop, SortRule } from '@/types'
import Popover from '@/ui/Popover.vue'
import { useDb } from './ctx'
import { countRules, dateRelLabel, isActive, isGroup, kindOf, NO_VALUE, opLabel, OPS, optionOf, statusGroup } from './engine'
import FilterGroupEditor from './FilterGroupEditor.vue'
import FilterValue from './FilterValue.vue'
import { PROP_ICONS } from './icons'

const db = useDb()
const f = computed<FilterGroup>(() => db.config.value.filter ?? { and: [] }), sorts = computed(() => db.config.value.sorts ?? [])
const key = computed<'and' | 'or'>(() => (f.value.or ? 'or' : 'and')), list = computed<FilterNode[]>(() => f.value[key.value] ?? [])
const at = ref<{ el: Element; id: string } | null>(null), sortAt = ref<Element | null>(null), advanced = ref<Element | null>(null), bar = ref<HTMLElement | null>(null)
const setFilter = (g: FilterGroup) => db.set({ filter: (g.and ?? g.or ?? []).length ? g : undefined }, t('调整筛选'))
const save = (l: FilterNode[]) => setFilter({ [key.value]: l })
const find = (id: string) => list.value.find((n) => n.id === id)
const upd = (id: string, x: FilterNode) => save(list.value.map((n) => (n.id === id ? x : n)))
const propOf = (r: FilterRule) => db.d.props.get(r.prop)
/** 旧数据里的条件可能没有 id：补上，胶囊才能逐个编辑 */
watch(list, (l) => { if (l.some((n) => !n.id) && db.structural.value) save(l.map((n) => (n.id ? n : { ...n, id: shortId() }))) }, { immediate: true })

function text(r: FilterRule): string {
  const p = propOf(r)
  if (!p) return t('属性已删除')
  const k = kindOf(p)
  if (!isActive(r)) return p.name
  if (NO_VALUE.has(r.op)) return `${p.name} ${opLabel(r.op, k)}`
  const a = Array.isArray(r.value) ? r.value : [r.value]
  let v: string
  if (k === 'select' || p.type === 'multi_select') v = a.map((x: string) => (x.startsWith?.('group:') ? statusGroup(x.slice(6)) : (optionOf(p, x)?.name ?? '?'))).join(', ')
  else if (['person', 'created_by', 'updated_by'].includes(p.type)) v = a.map((x: string) => (x === 'me' ? t('我') : (member(x)?.name ?? '?'))).join(', ')
  else if (k === 'multi') v = a.map((x: string) => pageTitle(page(x))).join(', ')
  else if (k === 'check') v = r.value ? t('已勾选') : t('未勾选')
  else if (r.op === 'within') { const one = r.value.dir === 'this', u = ({ day: one ? t('天¦本') : t('天¦单位'), week: one ? t('周¦本') : t('周¦单位'), month: one ? t('月¦本') : t('月¦单位'), year: one ? t('年¦本') : t('年¦单位') } as Record<string, string>)[r.value.unit]; v = r.value.dir === 'this' ? t('本{u}', { u: u! }) : r.value.dir === 'past' ? t('过去 {n} {u}', { n: r.value.n ?? 1, u: u! }) : t('未来 {n} {u}', { n: r.value.n ?? 1, u: u! }) } else if (k === 'date') v = a.map((x: string) => dateRelLabel(x)).join(' – ')
  else v = String(r.value)
  const op = ['is', 'contains', 'eq', 'within', 'between'].includes(r.op) ? ':' : ' ' + opLabel(r.op, k)
  return `${p.name}${op} ${v}`
}
function add(p: Prop, el: Element) {
  const r: FilterRule = { id: shortId(), prop: p.id, op: OPS[kindOf(p)][0]!, ...(kindOf(p) === 'check' ? { value: true } : {}) }
  save([...list.value, r])
  setTimeout(() => { at.value = { el: bar.value?.querySelector(`[data-f="${r.id}"]`) ?? el, id: r.id! } }, 40)
}
const addFilter = (e: MouseEvent) => { const el = e.currentTarget as Element; openMenu(e, [...db.props.value.filter((p) => p.type !== 'button').map((p): MenuItem => ({ icon: PROP_ICONS[p.type], label: p.name, run: () => add(p, el) })), { divider: true }, { icon: Plus, label: t('高级筛选…'), run: () => { advanced.value = el } }], { search: t('按哪个属性筛选…') }) }
const opMenu = (e: MouseEvent, r: FilterRule) => { const k = kindOf(propOf(r)!); openMenu(e, OPS[k].map((o) => ({ label: opLabel(o, k), checked: r.op === o, run: () => upd(r.id!, { ...r, op: o, ...((o === 'within') !== (r.op === 'within') || (o === 'between') !== (r.op === 'between') ? { value: o === 'within' ? { dir: 'this', unit: 'week', n: 1 } : undefined } : {}) }) }))) }
const dropRule = (id: string) => { at.value = null; save(list.value.filter((n) => n.id !== id)) }
const nested = computed(() => list.value.some(isGroup) || (key.value === 'or' && list.value.length > 1))

// ── 排序 ─────────────────────────────────────────────────
const setSorts = (l: SortRule[]) => db.set({ sorts: l.length ? l : undefined }, t('调整排序'))
const addSort = (e: MouseEvent) => openMenu(e, db.props.value.filter((p) => p.type !== 'button' && !sorts.value.some((s) => s.prop === p.id)).map((p) => ({ icon: PROP_ICONS[p.type], label: p.name, run: () => setSorts([...sorts.value, { prop: p.id, dir: 'asc' }]) })), { search: true })
const drag = ref(-1)
function dropSort(i: number) { if (drag.value < 0 || drag.value === i) return; const l = [...sorts.value], [x] = l.splice(drag.value, 1); l.splice(i, 0, x!); setSorts(l); drag.value = -1 }
defineExpose({ addFilter, addSort, openSort: (el: Element) => { sortAt.value = el } })
</script>

<template>
  <div ref="bar" class="fb">
    <button v-if="sorts.length" class="chip on" @click="sortAt = $event.currentTarget as Element"><component :is="sorts.length > 1 ? ArrowDownUp : sorts[0]!.dir === 'asc' ? ArrowUp : ArrowDown" :size="13" />{{ sorts.length > 1 ? t('{n} 项排序', { n: sorts.length }) : db.d.props.get(sorts[0]!.prop)?.name }}<ChevronDown :size="12" /></button>
    <button v-if="nested" class="chip on" @click="advanced = $event.currentTarget as Element">{{ t('{n} 条筛选规则', { n: countRules(f) }) }}<ChevronDown :size="12" /></button>
    <template v-else><button v-for="r in (list as FilterRule[])" :key="r.id" :data-f="r.id" class="chip" :class="{ on: isActive(r) }" @click="at = { el: $event.currentTarget as Element, id: r.id! }"><component :is="PROP_ICONS[propOf(r)?.type ?? 'text']" :size="13" /><span class="ellipsis">{{ text(r) }}</span><ChevronDown :size="12" /></button></template>
    <button class="chip add" @click="addFilter"><Plus :size="13" />{{ t('筛选') }}</button>
    <span class="grow" />
    <button v-if="db.isLocal.value" class="chip add" @click="db.resetLocal()">{{ t('还原（仅影响你自己）') }}</button>
    <Popover v-if="at && find(at.id)" :anchor="at.el" :width="290" pad @close="at = null">
      <div class="col">
        <div class="row"><span class="dim ellipsis">{{ propOf(find(at.id) as FilterRule)?.name }}</span><button v-if="propOf(find(at.id) as FilterRule)" class="btn sm ghost" @click="opMenu($event, find(at.id) as FilterRule)">{{ opLabel((find(at.id) as FilterRule).op, kindOf(propOf(find(at.id) as FilterRule)!)) }}<ChevronDown :size="12" /></button><span class="grow" /><button class="icon-btn sm" :aria-label="t('删除筛选')" @click="dropRule(at.id)"><Trash2 :size="14" /></button></div>
        <FilterValue v-if="propOf(find(at.id) as FilterRule)" :prop="propOf(find(at.id) as FilterRule)!" :rule="find(at.id) as FilterRule" autofocus @change="upd(at!.id, { ...(find(at!.id) as FilterRule), value: $event })" />
      </div>
    </Popover>
    <Popover v-if="advanced" :anchor="advanced" :width="560" pad @close="advanced = null"><FilterGroupEditor :group="f" :props="db.props.value" @change="setFilter" /><div class="divider" /><button class="btn sm ghost danger" @click="setFilter({ and: [] }); advanced = null"><Trash2 :size="14" />{{ t('清除全部筛选') }}</button></Popover>
    <Popover v-if="sortAt" :anchor="sortAt" :width="320" pad @close="sortAt = null">
      <div class="col">
        <div v-for="(s, i) in sorts" :key="s.prop" class="row" draggable="true" @dragstart="drag = i" @dragover.prevent @drop.prevent="dropSort(i)"><GripVertical :size="14" class="dimmer" style="cursor: grab" /><span class="grow ellipsis">{{ db.d.props.get(s.prop)?.name ?? t('属性已删除') }}</span><select class="input sm" style="width: 92px" :value="s.dir" @change="setSorts(sorts.map((x, j) => (j === i ? { ...x, dir: ($event.target as HTMLSelectElement).value as any } : x)))"><option value="asc">{{ t('升序') }}</option><option value="desc">{{ t('降序') }}</option></select><button class="icon-btn sm" :aria-label="t('移除')" @click="setSorts(sorts.filter((_, j) => j !== i))"><X :size="14" /></button></div>
        <div class="row"><button class="btn sm ghost" @click="addSort"><Plus :size="14" />{{ t('添加排序') }}</button><span class="grow" /><button v-if="sorts.length" class="btn sm ghost danger" @click="setSorts([]); sortAt = null">{{ t('清除排序') }}</button></div>
      </div>
    </Popover>
  </div>
</template>

<style scoped>
.fb { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 8px 0 6px; }
.chip { display: inline-flex; align-items: center; gap: 5px; height: 25px; max-width: 280px; padding: 0 9px; border-radius: 13px; border: 1px solid var(--line-2); font-size: 13px; color: var(--fg-2); }
.chip:hover { background: var(--bg-hover); }
.chip.on { background: var(--accent-soft); color: var(--accent-text); border-color: transparent; }
.chip.add { border-color: transparent; color: var(--fg-3); }
</style>
