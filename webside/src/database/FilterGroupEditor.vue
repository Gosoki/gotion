<script setup lang="ts">
/** 高级筛选：任意嵌套的「且 / 或」条件组。 */
import { Copy, FolderPlus, MoreHorizontal, Plus, Trash2, Undo2 } from '@lucide/vue'
import { computed } from 'vue'
import { t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { openMenu } from '@/store/ui'
import type { FilterGroup, FilterNode, FilterRule, Prop } from '@/types'
import { isGroup, kindOf, opLabel, OPS } from './engine'
import FilterValue from './FilterValue.vue'
import { PROP_ICONS } from './icons'

const p = defineProps<{ group: FilterGroup; props: Prop[]; depth?: number }>()
const emit = defineEmits<{ change: [g: FilterGroup]; remove: [] }>()
const mode = computed<'and' | 'or'>(() => (p.group.or ? 'or' : 'and')), list = computed<FilterNode[]>(() => p.group[mode.value] ?? [])
const filterable = computed(() => p.props.filter((x) => x.type !== 'button'))
const save = (l: FilterNode[], m = mode.value) => emit('change', { id: p.group.id, [m]: l })
const upd = (i: number, x: FilterNode) => save(list.value.map((n, j) => (j === i ? x : n)))
const propOf = (r: FilterRule) => p.props.find((x) => x.id === r.prop)
const blank = (x: Prop): FilterRule => ({ id: shortId(), prop: x.id, op: OPS[kindOf(x)][0]!, ...(kindOf(x) === 'check' ? { value: true } : {}) })
const addMenu = (e: MouseEvent) => openMenu(e, [{ icon: Plus, label: t('添加条件'), run: () => save([...list.value, blank(filterable.value[0]!)]) }, { icon: FolderPlus, label: t('添加条件组'), disabled: (p.depth ?? 0) > 2, desc: t('用来组合「且」与「或」'), run: () => save([...list.value, { id: shortId(), and: [blank(filterable.value[0]!)] }]) }])
const pickProp = (e: MouseEvent, i: number) => openMenu(e, filterable.value.map((x) => ({ icon: PROP_ICONS[x.type], label: x.name, checked: (list.value[i] as FilterRule).prop === x.id, run: () => upd(i, { ...blank(x), id: list.value[i]!.id }) })), { search: true })
const pickOp = (e: MouseEvent, i: number, r: FilterRule) => { const k = kindOf(propOf(r)!); openMenu(e, OPS[k].map((o) => ({ label: opLabel(o, k), checked: r.op === o, run: () => upd(i, { ...r, op: o, ...((o === 'within') !== (r.op === 'within') || (o === 'between') !== (r.op === 'between') ? { value: o === 'within' ? { dir: 'this', unit: 'week', n: 1 } : undefined } : {}) }) }))) }
const copyOf = (n: FilterNode): FilterNode => ({ ...(JSON.parse(JSON.stringify(n)) as FilterRule), id: shortId() })
const more = (e: MouseEvent, i: number) => openMenu(e, [{ icon: Copy, label: t('复制'), run: () => save([...list.value.slice(0, i + 1), copyOf(list.value[i]!), ...list.value.slice(i + 1)]) }, ...(isGroup(list.value[i]!) ? [{ icon: Undo2, label: t('拆开条件组'), run: () => { const g = list.value[i] as FilterGroup; save([...list.value.slice(0, i), ...(g.and ?? g.or ?? []), ...list.value.slice(i + 1)]) } }] : [{ icon: FolderPlus, label: t('放进条件组'), run: () => upd(i, { id: shortId(), and: [list.value[i]!] }) }]), { icon: Trash2, label: t('删除'), danger: true, run: () => save(list.value.filter((_, j) => j !== i)) }])
</script>

<template>
  <div class="g" :class="{ nest: depth }">
    <div v-for="(n, i) in list" :key="n.id ?? i" class="r">
      <span class="lead"><template v-if="i === 0">{{ t('当') }}</template><button v-else-if="i === 1" class="btn sm" @click="save(list, mode === 'and' ? 'or' : 'and')">{{ mode === 'and' ? t('且') : t('或') }}</button><template v-else>{{ mode === 'and' ? t('且') : t('或') }}</template></span>
      <FilterGroupEditor v-if="isGroup(n)" class="grow" :group="n" :props="props" :depth="(depth ?? 0) + 1" @change="upd(i, $event)" @remove="save(list.filter((_, j) => j !== i))" />
      <template v-else-if="propOf(n)"><button class="btn sm pr" @click="pickProp($event, i)"><component :is="PROP_ICONS[propOf(n)!.type]" :size="14" class="dim" /><span class="ellipsis">{{ propOf(n)!.name }}</span></button><button class="btn sm" @click="pickOp($event, i, n)">{{ opLabel(n.op, kindOf(propOf(n)!)) }}</button><div class="v"><FilterValue :prop="propOf(n)!" :rule="n" @change="upd(i, { ...(n as FilterRule), value: $event })" /></div></template>
      <span v-else class="hint grow">{{ t('属性已删除') }}</span>
      <button class="icon-btn sm" :aria-label="t('更多')" @click="more($event, i)"><MoreHorizontal :size="15" /></button>
    </div>
    <button class="btn sm ghost" @click="addMenu"><Plus :size="14" />{{ t('添加条件') }}</button>
  </div>
</template>

<style scoped>
.g { display: grid; gap: 7px; justify-items: start; min-width: 0; }
.nest { background: var(--bg-soft); border-radius: var(--r-2); padding: 8px; }
.r { display: flex; align-items: flex-start; gap: 6px; width: 100%; }
.lead { width: 44px; flex: none; text-align: right; line-height: 26px; color: var(--fg-2); font-size: 13px; }
.pr { max-width: 130px; flex: none; }
.v { flex: 1; min-width: 130px; }
@media (max-width: 760px) { .r { flex-wrap: wrap; } .v { flex-basis: 100%; padding-left: 50px; } }
</style>
