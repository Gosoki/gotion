<script setup lang="ts">
import { Copy, Plus, Trash2, TriangleAlert, X, Zap } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { del, get, post, put } from '@/lib/api'
import { formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { copyText } from '@/lib/util'
import { toast, toastError } from '@/store/ui'
import Dialog from '@/ui/Dialog.vue'
import ActionsEditor from './ActionsEditor.vue'
import ConditionList from './ConditionList.vue'
import { useDb } from './ctx'
import { options } from './engine'

interface Auto { id: string; name: string; enabled: boolean; trigger: Record<string, any>; actions: any[]; last_run_at?: number | null; last_error?: string | null }
const db = useDb(), emit = defineEmits<{ close: [] }>()
const list = ref<Auto[]>([]), cur = ref(''), loaded = ref(false)
onMounted(async () => { try { list.value = await get(`/databases/${db.id}/automations`); cur.value = list.value[0]?.id ?? '' } catch (e) { toastError(e) } loaded.value = true })
const x = computed(() => list.value.find((a) => a.id === cur.value))
type Trig = Record<string, any>
const propOf = (g: Trig) => (g.prop_id ? db.d.props.get(g.prop_id) : undefined)
const byRow = (g?: Trig) => ['row_added', 'prop_changed'].includes(g?.type), source = computed(() => (byRow(x.value?.trigger) ? 'row' : x.value!.trigger.type) as 'row' | 'schedule' | 'webhook')
/** 第一个触发条件，加上「或者」的其余几个 */
const events = computed<Trig[]>(() => { const g = x.value?.trigger; return g && byRow(g) ? [g, ...(g.or ?? [])] : [] })
const setEvent = (i: number, e: Trig | null) => { const l = events.value.map(({ or: _o, where: _w, ...g }) => g), w = x.value!.trigger.where; if (e) l[i] = e; else l.splice(i, 1); void save({ trigger: { ...l[0], ...(l.length > 1 ? { or: l.slice(1) } : {}), ...(w?.length ? { where: w } : {}) } }) }
const hookUrl = computed(() => `${location.origin}/api/hooks/${x.value!.id}/${x.value!.trigger.secret}`)
const EX = '{{body.title}}'
const copyHook = async () => { await copyText(hookUrl.value); toast(t('链接已复制')) }
const EVENTS = (first: boolean): [string, string][] => [['row_added', t('新增条目时')], ['prop_changed', t('属性变化时')], ...(first ? [['schedule', t('按时间定期执行')], ['webhook', t('收到 Webhook 时')]] as [string, string][] : [])]
const pickType = (i: number, v: string) => (v === 'schedule' ? void save({ trigger: { type: v, every: 'day', at: '09:00' } }) : v === 'webhook' ? void save({ trigger: { type: v } }) : events.value.length ? setEvent(i, { type: v }) : void save({ trigger: { type: v } }))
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
        <div v-for="(g, i) in events.length ? events : [x.trigger]" :key="i" class="tr">
          <span v-if="i" class="or">{{ t('或') }}</span>
          <select class="input" :value="g.type" :aria-label="t('触发条件')" @change="pickType(i, val($event))"><option v-for="[k, n] in EVENTS(!i && events.length < 2)" :key="k" :value="k">{{ n }}</option></select>
          <template v-if="g.type === 'prop_changed'"><select class="input" :value="g.prop_id ?? ''" :aria-label="t('属性')" @change="setEvent(i, { type: g.type, prop_id: val($event) || undefined })"><option value="">{{ t('任意属性') }}</option><option v-for="p in watchable" :key="p.id" :value="p.id">{{ p.name }}</option></select><template v-if="['select', 'status', 'multi_select'].includes(propOf(g)?.type ?? '')"><span class="dim" style="white-space: nowrap">{{ t('变为') }}</span><select class="input" :value="g.to ?? ''" :aria-label="t('变为')" @change="setEvent(i, { type: g.type, prop_id: g.prop_id, to: val($event) || undefined })"><option value="">{{ t('任意值') }}</option><option v-for="o in options(propOf(g)!)" :key="o.id" :value="o.id">{{ o.name }}</option></select></template></template>
          <button v-if="events.length > 1" class="icon-btn sm" :aria-label="t('移除')" @click="setEvent(i, null)"><X :size="14" /></button>
        </div>
        <template v-if="source === 'row'">
          <button v-if="events.length < 10" class="btn sm ghost" style="align-self: start" @click="setEvent(events.length, { type: 'prop_changed' })"><Plus :size="13" />{{ t('或者在别的情况下触发') }}</button>
          <template v-if="x.trigger.where?.length"><h4>{{ t('并且满足') }}</h4></template>
          <ConditionList :model-value="x.trigger.where ?? []" :database-id="db.id" :add-label="t('只在满足条件时执行')" @update:model-value="trig({ where: $event.length ? $event : undefined })" />
        </template>
        <template v-if="source === 'webhook'"><div class="row"><input class="input sm" readonly :value="hookUrl" :aria-label="t('接收网址')" @focus="($event.target as HTMLInputElement).select()"><button class="btn sm" @click="copyHook"><Copy :size="14" />{{ t('复制') }}</button></div><p class="hint">{{ t('让别的服务用 POST 把 JSON 发到这个网址。下面的动作里用 {ex} 取出其中的值。拿到网址的人就能触发，请当作密码保管。', { ex: EX }) }}</p></template>
        <div v-if="x.trigger.type === 'schedule'" class="row"><select class="input sm" :value="x.trigger.every" @change="trig({ every: val($event) })"><option value="day">{{ t('每天') }}</option><option value="week">{{ t('每周') }}</option><option value="month">{{ t('每月') }}</option></select><select v-if="x.trigger.every === 'week'" class="input sm" :value="x.trigger.weekday ?? 0" @change="trig({ weekday: Number(val($event)) })"><option v-for="(d, i) in DAYS" :key="i" :value="i">{{ d }}</option></select><select v-if="x.trigger.every === 'month'" class="input sm" :value="x.trigger.day ?? 1" @change="trig({ day: Number(val($event)) })"><option v-for="n in 31" :key="n" :value="n">{{ t('{n} 号', { n }) }}</option></select><input type="time" class="input sm" :value="x.trigger.at" @change="trig({ at: val($event) })"></div>
        <h4>{{ t('就') }}</h4>
        <ActionsEditor :model-value="x.actions" :source="source" :database-id="db.id" @update:model-value="save({ actions: $event })" />
        <p v-if="x.last_error" class="err hint">{{ x.last_error === 'creator_no_access' ? t('创建它的人已经不能编辑这张表，所以停用了。重新打开后以你的身份运行') : t('上次执行出错：{e}', { e: x.last_error }) }}</p>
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
section :deep(.cd) { flex: none; } .tr { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; } .tr .input { min-width: 116px; flex: 1; } .or { color: var(--fg-3); font-size: 13px; }
h4 { font-size: 13px; color: var(--fg-2); margin-top: 6px; }
.err { color: var(--danger); }
.empty { grid-column: 2; }
@media (max-width: 760px) { .wrap { grid-template-columns: 1fr; grid-template-rows: auto 1fr; } aside { border-right: 0; border-bottom: 1px solid var(--line); max-height: 130px; } .empty { grid-column: 1; } }
</style>
