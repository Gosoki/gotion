<script setup lang="ts">
/** 筛选条件右侧的取值控件，按属性类型与运算符变化。 */
import { ChevronDown } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { debounce } from '@/lib/util'
import { member } from '@/store/records'
import { openMenu } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import type { FilterRule, Prop } from '@/types'
import DatePicker from '@/ui/DatePicker.vue'
import Popover from '@/ui/Popover.vue'
import { DATE_REL, dateRelLabel, kindOf, NO_VALUE, options, STATUS, statusGroup } from './engine'
import OptionTag from './OptionTag.vue'
import PersonPicker from './PersonPicker.vue'
import RelationPicker from './RelationPicker.vue'

const p = defineProps<{ prop: Prop; rule: FilterRule; autofocus?: boolean }>()
const emit = defineEmits<{ change: [v: any] }>()
const k = computed(() => kindOf(p.prop)), at = ref<Element | null>(null), dateAt = ref<{ el: Element; i: number } | null>(null)
const arr = computed<string[]>(() => (Array.isArray(p.rule.value) ? p.rule.value : p.rule.value ? [p.rule.value] : []))
const flip = (id: string) => emit('change', arr.value.includes(id) ? arr.value.filter((x) => x !== id) : [...arr.value, id])
const typing = debounce((v: string) => emit('change', v), 160)
const isPeople = computed(() => ['person', 'created_by', 'updated_by'].includes(p.prop.type))
const label = computed(() => arr.value.map((x) => (isPeople.value ? (x === 'me' ? t('我') : (member(x)?.name ?? '?')) : pageTitle(page(x)))).join(', '))
const relMenu = (e: MouseEvent, i = 0) => { const el = e.currentTarget as Element; openMenu(e, [...DATE_REL.map((d) => ({ label: dateRelLabel(d), checked: cur(i) === d, run: () => setDate(i, d) })), { divider: true }, { label: t('选择具体日期…'), run: () => { dateAt.value = { el, i } } }]) }
const cur = (i: number): string => (p.rule.op === 'between' ? (p.rule.value?.[i] ?? '') : (p.rule.value ?? ''))
const setDate = (i: number, v: string) => emit('change', p.rule.op === 'between' ? (i ? [cur(0), v] : [v, cur(1)]) : v)
const within = computed(() => (p.rule.value && typeof p.rule.value === 'object' && !Array.isArray(p.rule.value) ? p.rule.value : { dir: 'this', n: 1, unit: 'week' }))
const val = (e: Event) => (e.target as HTMLInputElement).value
</script>

<template>
  <template v-if="!NO_VALUE.has(rule.op)">
    <div v-if="k === 'select' || (k === 'multi' && prop.type === 'multi_select')" class="opts"><template v-if="prop.type === 'status'"><button v-for="g in STATUS" :key="g" class="grp" :class="{ on: arr.includes('group:' + g) }" @click="flip('group:' + g)">{{ statusGroup(g) }}</button></template><button v-for="o in options(prop)" :key="o.id" class="ob" :class="{ on: arr.includes(o.id) }" @click="flip(o.id)"><OptionTag :name="o.name" :color="o.color" :dot="prop.type === 'status'" /></button><span v-if="!options(prop).length" class="hint">{{ t('还没有选项') }}</span></div>
    <template v-else-if="k === 'multi'">
      <button class="input sm pick" @click="at = $event.currentTarget as Element"><span class="ellipsis" :class="{ dimmer: !label }">{{ label || t('选择…') }}</span><ChevronDown :size="13" class="dimmer" /></button>
      <Popover v-if="at" :anchor="at" :width="280" @close="at = null"><PersonPicker v-if="isPeople" me :model-value="arr" @update:model-value="emit('change', $event)" @done="at = null" /><RelationPicker v-else :prop="{ ...prop, config: { ...prop.config, limit: undefined } }" :model-value="arr" @update:model-value="emit('change', $event)" @done="at = null" /></Popover>
    </template>
    <select v-else-if="k === 'check'" class="input sm" :value="rule.value === true ? '1' : '0'" @change="emit('change', val($event) === '1')"><option value="1">{{ t('已勾选') }}</option><option value="0">{{ t('未勾选') }}</option></select>
    <div v-else-if="k === 'date' && rule.op === 'within'" class="row w"><select class="input sm" :value="within.dir" @change="emit('change', { ...within, dir: val($event) })"><option value="past">{{ t('过去') }}</option><option value="this">{{ t('本') }}</option><option value="next">{{ t('未来') }}</option></select><input v-if="within.dir !== 'this'" class="input sm n" inputmode="numeric" :value="within.n ?? 1" @change="emit('change', { ...within, n: Math.max(1, Number(val($event)) || 1) })"><select class="input sm" :value="within.unit" @change="emit('change', { ...within, unit: val($event) })"><option value="day">{{ t('天') }}</option><option value="week">{{ t('周') }}</option><option value="month">{{ t('月') }}</option><option value="year">{{ t('年') }}</option></select></div>
    <div v-else-if="k === 'date'" class="row w"><template v-for="i in rule.op === 'between' ? [0, 1] : [0]" :key="i"><span v-if="i" class="dimmer">–</span><button class="input sm pick" @click="relMenu($event, i)"><span class="ellipsis" :class="{ dimmer: !cur(i) }">{{ cur(i) ? dateRelLabel(cur(i)) : t('选择日期') }}</span><ChevronDown :size="13" class="dimmer" /></button></template></div>
    <input v-else class="input sm" :autofocus="autofocus" :value="rule.value ?? ''" :inputmode="k === 'number' ? 'decimal' : undefined" :placeholder="t('输入内容')" @input="typing(val($event))">
    <Popover v-if="dateAt" :anchor="dateAt.el" @close="dateAt = null"><DatePicker :model-value="/^\d/.test(cur(dateAt.i)) ? { start: cur(dateAt.i) } : null" :range="false" :remind="false" @update:model-value="setDate(dateAt!.i, $event?.start.slice(0, 10) ?? '')" @done="dateAt = null" /></Popover>
  </template>
</template>

<style scoped>
.opts { display: flex; flex-wrap: wrap; gap: 5px; max-height: 190px; overflow: auto; }
.ob { border-radius: var(--r-2); padding: 2px; border: 1.5px solid transparent; opacity: .72; }
.ob:hover { opacity: 1; }
.ob.on { border-color: var(--accent); opacity: 1; }
.grp { height: 24px; padding: 0 8px; border-radius: var(--r-2); font-size: 12.5px; background: var(--bg-hover); border: 1.5px solid transparent; }
.grp.on { border-color: var(--accent); }
.pick { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.w { gap: 6px; }
.n { width: 56px; flex: none; }
</style>
