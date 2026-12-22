<script setup lang="ts">
/** 日期面板：区间、时刻、提醒、自然语言输入。改动即时生效，关闭即保存。 */
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { addDays, addMonths, fmt, formatPoint, hasTime, hm, parseDate, parseNatural, REMIND, remindLabel, startOfWeek, today, ymd, type DateValue } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { prefs } from '@/store/ui'

const p = withDefaults(defineProps<{ modelValue?: DateValue | null; range?: boolean; remind?: boolean; clearable?: boolean; initial?: string }>(), { range: true, remind: true, clearable: true })
const emit = defineEmits<{ 'update:modelValue': [v: DateValue | null]; done: [] }>()
const v = computed(() => p.modelValue ?? null)
const cursor = ref(v.value ? parseDate(v.value.start) : new Date())
const ranged = ref(!!v.value?.end), timed = ref(hasTime(v.value?.start)), typing = ref(p.initial ?? ''), hover = ref(''), picking = ref(false)
watch(v, (x) => { ranged.value = !!x?.end || (ranged.value && picking.value); timed.value = x ? hasTime(x.start) : timed.value })
const weeks = computed(() => {
  const s = startOfWeek(new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1), prefs.weekStart)
  return Array.from({ length: 42 }, (_, i) => addDays(s, i))
})
const names = computed(() => Array.from({ length: 7 }, (_, i) => fmt(addDays(startOfWeek(new Date(), prefs.weekStart), i), { weekday: 'narrow' })))
const a = computed(() => (v.value ? ymd(parseDate(v.value.start)) : ''))
const b = computed(() => (picking.value && hover.value ? hover.value : v.value?.end ? ymd(parseDate(v.value.end)) : a.value))
const lo = computed(() => (a.value < b.value ? a.value : b.value)), hi = computed(() => (a.value < b.value ? b.value : a.value))
const time = (s?: string, d = '09:00') => (s && hasTime(s) ? hm(parseDate(s)) : d)
const make = (day: string, tm: string) => (timed.value ? new Date(`${day}T${tm}:00`).toISOString() : day)
const set = (x: DateValue | null) => emit('update:modelValue', x)

function pick(d: Date) {
  const s = ymd(d), keep = v.value?.remind ? { remind: v.value.remind } : {}
  if (!ranged.value) { set({ start: make(s, time(v.value?.start)), ...keep }); return }
  if (!picking.value || !v.value) { picking.value = true; set({ start: make(s, time(v.value?.start)), ...keep }) }
  else {
    picking.value = false
    const [x, y] = s < a.value ? [s, a.value] : [a.value, s]
    set({ start: make(x, time(v.value.start)), ...(x === y && !timed.value ? {} : { end: make(y, time(v.value.end, '18:00')) }), ...keep })
  }
  hover.value = ''
}
function toggleTime() { timed.value = !timed.value; if (v.value) set({ ...v.value, start: make(a.value, time(v.value.start)), ...(v.value.end ? { end: make(ymd(parseDate(v.value.end)), time(v.value.end, '18:00')) } : {}) }) }
function toggleRange() {
  ranged.value = !ranged.value
  picking.value = false
  if (!v.value) return
  if (ranged.value) set({ ...v.value, end: make(ymd(addDays(parseDate(v.value.start), 1)), time(undefined, '18:00')) })
  else { const { end: _, ...r } = v.value; set(r) }
}
const setTime = (k: 'start' | 'end', tm: string) => { if (v.value && tm) set({ ...v.value, [k]: make(ymd(parseDate((v.value[k] ?? v.value.start)!)), tm) }) }
function typed() {
  const d = parseNatural(typing.value)
  if (d) { timed.value = hasTime(d.start); cursor.value = parseDate(d.start); set({ ...(v.value?.remind ? { remind: v.value.remind } : {}), ...d }); typing.value = ''; emit('done') }
}
const setRemind = (r: string) => { if (v.value) { const { remind: _, ...x } = v.value; set(r ? { ...x, remind: r } : x) } }
const go = (n: number) => { cursor.value = addMonths(new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1), n) }
</script>

<template>
  <div class="dp">
    <input v-model="typing" class="input sm" autofocus :placeholder="v ? formatPoint(v.start) : t('输入日期，如「明天 9:00」「下周五」')" @keydown.enter.prevent="typed">
    <div class="head"><b>{{ fmt(cursor, { year: 'numeric', month: 'long' }) }}</b><span class="grow" /><button class="btn ghost sm" @click="cursor = new Date(); pick(new Date())">{{ t('今天') }}</button><button class="icon-btn sm" :aria-label="t('上个月')" @click="go(-1)"><ChevronLeft :size="16" /></button><button class="icon-btn sm" :aria-label="t('下个月')" @click="go(1)"><ChevronRight :size="16" /></button></div>
    <div class="grid names"><span v-for="(n, i) in names" :key="i">{{ n }}</span></div>
    <div class="grid" @pointerleave="hover = ''">
      <button v-for="d in weeks" :key="ymd(d)" :class="{ out: d.getMonth() !== cursor.getMonth(), today: ymd(d) === today(), edge: ymd(d) === lo || ymd(d) === hi, in: a && ymd(d) > lo && ymd(d) < hi }" @click="pick(d)" @pointerenter="picking && (hover = ymd(d))">{{ d.getDate() }}</button>
    </div>
    <div v-if="timed && v" class="times"><input type="time" class="input sm" :value="time(v.start)" @change="setTime('start', ($event.target as HTMLInputElement).value)"><template v-if="v.end"><span class="dimmer">→</span><input type="time" class="input sm" :value="time(v.end, '18:00')" @change="setTime('end', ($event.target as HTMLInputElement).value)"></template></div>
    <div class="divider" />
    <button v-if="range" class="opt" @click="toggleRange"><span class="grow">{{ t('结束日期') }}</span><span class="switch" :class="{ on: ranged }" /></button>
    <button class="opt" @click="toggleTime"><span class="grow">{{ t('包含时间') }}</span><span class="switch" :class="{ on: timed }" /></button>
    <label v-if="remind" class="opt"><span class="grow">{{ t('提醒') }}</span><select class="input sm" :disabled="!v" :value="v?.remind ?? ''" @change="setRemind(($event.target as HTMLSelectElement).value)"><option value="">{{ t('不提醒') }}</option><option v-for="r in REMIND" :key="r" :value="r">{{ remindLabel(r) }}</option></select></label>
    <button v-if="clearable && v" class="opt dim" @click="set(null); emit('done')">{{ t('清除') }}</button>
  </div>
</template>

<style scoped>
.dp { padding: 10px; width: 272px; }
.head { display: flex; align-items: center; gap: 2px; padding: 10px 2px 6px 6px; }
.grid { display: grid; grid-template-columns: repeat(7, 1fr); row-gap: 2px; }
.names span { text-align: center; font-size: 12px; color: var(--fg-3); padding-bottom: 3px; }
.grid button { height: 31px; text-align: center; border-radius: var(--r-2); font-variant-numeric: tabular-nums; }
.grid button:hover { background: var(--bg-hover); }
.out { color: var(--fg-4); }
.today { color: var(--danger); font-weight: 650; }
.grid .in { background: var(--accent-soft); border-radius: 0; }
.grid .edge { background: var(--accent); color: var(--accent-fg); }
.times { display: flex; align-items: center; gap: 6px; padding-top: 8px; }
.opt { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 30px; padding: 2px 6px; border-radius: var(--r-2); }
button.opt:hover { background: var(--bg-hover); }
.opt select { width: 128px; }
</style>
