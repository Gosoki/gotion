<script setup lang="ts">
import { Plus, Trash2, TriangleAlert, Zap } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { del, get, post, put } from '@/lib/api'
import { formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { toastError } from '@/store/ui'
import Dialog from '@/ui/Dialog.vue'
import ActionsEditor from './ActionsEditor.vue'
import { useDb } from './ctx'
import { options } from './engine'

interface Auto { id: string; name: string; enabled: boolean; trigger: Record<string, any>; actions: any[]; last_run_at?: number | null; last_error?: string | null }
const db = useDb(), emit = defineEmits<{ close: [] }>()
const list = ref<Auto[]>([]), cur = ref(''), loaded = ref(false)
onMounted(async () => { try { list.value = await get(`/databases/${db.id}/automations`); cur.value = list.value[0]?.id ?? '' } catch (e) { toastError(e) } loaded.value = true })
const x = computed(() => list.value.find((a) => a.id === cur.value))
const prop = computed(() => (x.value?.trigger.prop_id ? db.d.props.get(x.value.trigger.prop_id) : undefined))
async function add() { try { const a = await post(`/databases/${db.id}/automations`, { name: t('新自动化'), enabled: true, trigger: { type: 'row_added' }, actions: [] }); list.value.push(a); cur.value = a.id } catch (e) { toastError(e) } }
async function save(p: Partial<Auto>) {
  const a = x.value!
  Object.assign(a, p)
  try { Object.assign(a, await put(`/automations/${a.id}`, { name: a.name, enabled: a.enabled, trigger: a.trigger, actions: a.actions })) } catch (e) { toastError(e) }
}
async function remove() { const id = cur.value; try { await del(`/automations/${id}`); list.value = list.value.filter((a) => a.id !== id); cur.value = list.value[0]?.id ?? '' } catch (e) { toastError(e) } }
const val = (e: Event) => (e.target as HTMLInputElement).value
const trig = (p: Record<string, any>) => save({ trigger: { ...x.value!.trigger, ...p } })
const DAYS = computed(() => [t('周一'), t('周二'), t('周三'), t('周四'), t('周五'), t('周六'), t('周日')])
const watchable = computed(() => db.props.value.filter((p) => !['formula', 'rollup', 'button', 'unique_id', 'created_time', 'created_by', 'updated_time', 'updated_by', 'title', 'backlinks'].includes(p.type)))
</script>

<template>
  <Dialog :title="t('自动化')" :width="760" height="min(620px, 88vh)" @close="emit('close')">
    <div class="wrap">
      <aside class="scroll"><button v-for="a in list" :key="a.id" class="a" :class="{ on: a.id === cur, off: !a.enabled }" @click="cur = a.id"><Zap :size="15" /><span class="ellipsis grow">{{ a.name }}</span><TriangleAlert v-if="a.last_error" :size="14" class="err" /></button><button class="a dim" @click="add"><Plus :size="15" />{{ t('新建自动化') }}</button></aside>
      <section v-if="x" :key="x.id" class="scroll col">
        <div class="row"><input class="input" :value="x.name" :aria-label="t('名称')" @change="save({ name: val($event) })"><button class="switch" role="switch" :aria-checked="x.enabled" :aria-label="t('启用')" :class="{ on: x.enabled }" @click="save({ enabled: !x!.enabled })" /><button class="icon-btn" :aria-label="t('删除')" @click="remove"><Trash2 :size="16" /></button></div>
        <h4>{{ t('当') }}</h4>
        <select class="input" :value="x.trigger.type" @change="save({ trigger: { type: val($event), ...(val($event) === 'schedule' ? { every: 'day', at: '09:00' } : {}) } })"><option value="row_added">{{ t('新增条目时') }}</option><option value="prop_changed">{{ t('属性变化时') }}</option><option value="schedule">{{ t('按时间定期执行') }}</option></select>
        <div v-if="x.trigger.type === 'prop_changed'" class="row"><select class="input sm" :value="x.trigger.prop_id ?? ''" @change="trig({ prop_id: val($event) || undefined, to: undefined })"><option value="">{{ t('任意属性') }}</option><option v-for="p in watchable" :key="p.id" :value="p.id">{{ p.name }}</option></select><template v-if="prop && ['select', 'status', 'multi_select'].includes(prop.type)"><span class="dim" style="white-space: nowrap">{{ t('变为') }}</span><select class="input sm" :value="x.trigger.to ?? ''" @change="trig({ to: val($event) || undefined })"><option value="">{{ t('任意值') }}</option><option v-for="o in options(prop)" :key="o.id" :value="o.id">{{ o.name }}</option></select></template></div>
        <div v-if="x.trigger.type === 'schedule'" class="row"><select class="input sm" :value="x.trigger.every" @change="trig({ every: val($event) })"><option value="day">{{ t('每天') }}</option><option value="week">{{ t('每周') }}</option><option value="month">{{ t('每月') }}</option></select><select v-if="x.trigger.every === 'week'" class="input sm" :value="x.trigger.weekday ?? 0" @change="trig({ weekday: Number(val($event)) })"><option v-for="(d, i) in DAYS" :key="i" :value="i">{{ d }}</option></select><select v-if="x.trigger.every === 'month'" class="input sm" :value="x.trigger.day ?? 1" @change="trig({ day: Number(val($event)) })"><option v-for="n in 31" :key="n" :value="n">{{ t('{n} 号', { n }) }}</option></select><input type="time" class="input sm" :value="x.trigger.at" @change="trig({ at: val($event) })"></div>
        <h4>{{ t('就') }}</h4>
        <ActionsEditor :model-value="x.actions" :database-id="db.id" @update:model-value="save({ actions: $event })" />
        <p v-if="x.last_error" class="err hint">{{ t('上次执行出错：{e}', { e: x.last_error }) }}</p>
        <p v-else-if="x.last_run_at" class="hint">{{ t('上次执行：{time}', { time: formatStamp(x.last_run_at) }) }}</p>
      </section>
      <div v-else-if="loaded" class="empty"><Zap :size="34" :stroke-width="1.4" /><b>{{ t('让重复的事自动发生') }}</b><span>{{ t('比如：状态变为「已完成」时，自动填上完成日期并通知负责人。') }}</span><button class="btn primary" @click="add">{{ t('新建自动化') }}</button></div>
    </div>
  </Dialog>
</template>

<style scoped>
.wrap { flex: 1; min-height: 0; display: grid; grid-template-columns: 210px 1fr; border-top: 1px solid var(--line); }
aside { border-right: 1px solid var(--line); padding: 8px; }
section { padding: 16px 20px; gap: 10px; }
.a { display: flex; align-items: center; gap: 8px; width: 100%; height: 32px; padding: 0 9px; border-radius: var(--r-2); }
.a:hover { background: var(--bg-hover); } .a.on { background: var(--bg-active); } .off { opacity: .5; }
h4 { font-size: 13px; color: var(--fg-2); margin-top: 6px; }
.err { color: var(--danger); }
.empty { grid-column: 2; }
@media (max-width: 760px) { .wrap { grid-template-columns: 1fr; grid-template-rows: auto 1fr; } aside { border-right: 0; border-bottom: 1px solid var(--line); max-height: 130px; } .empty { grid-column: 1; } }
</style>
