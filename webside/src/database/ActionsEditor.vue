<script setup lang="ts">
/** 动作列表：按钮属性与自动化共用。 */
import { MessageSquareShare, Archive, Bell, CopyPlus, Ellipsis, ListChecks, PartyPopper, PencilLine, Plus, Trash2, Webhook, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { dbRows, dbs, liveProps, rec } from '@/store/records'
import { openMenu, type MenuItem } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Prop } from '@/types'
import PagePicker from '@/ui/PagePicker.vue'
import ConditionList from './ConditionList.vue'
import { ensureDb } from './engine'
import { PROP_ICONS } from './icons'
import PersonPicker from './PersonPicker.vue'
import Popover from '@/ui/Popover.vue'
import PropInput from './PropInput.vue'
import { isEditable, parseNumber } from './values'
import VarInput from './VarInput.vue'

/** source：由什么触发。定时和 Webhook 没有「这一条」，只能新建或按条件改别的条目 */
const p = withDefaults(defineProps<{ modelValue: any[]; databaseId: string; button?: boolean; source?: 'row' | 'schedule' | 'webhook' }>(), { source: 'row' })
const emit = defineEmits<{ 'update:modelValue': [v: any[]] }>()
const picking = ref<{ i: number; el: Element } | null>(null), who = ref<{ i: number; el: Element } | null>(null)
const here = computed(() => dbs.get(p.databaseId))
const targetOf = (a: any) => (a.type !== 'set_props' ? ensureDb(a.database_id ?? p.databaseId) : here.value)
const propsOf = (a: any) => { const d = targetOf(a); return d ? liveProps(d).filter((x) => isEditable(x) && (x.type !== 'title' || a.type !== 'create_row')) : [] }
const tplsOf = (a: any) => { const d = targetOf(a); return d ? dbRows(d).filter((r) => r.is_template) : [] }
const keyOf = (a: any) => (a.type === 'create_row' ? 'props' : 'set')
const filled = (a: any) => { const d = targetOf(a); return Object.keys(a[keyOf(a)] ?? {}).map((id) => d?.props.get(id)).filter((x): x is Prop => !!x) }
const people = computed(() => (here.value ? liveProps(here.value).filter((x) => x.type === 'person') : []))
const LABEL: Record<string, string> = { set_props: t('修改这一条'), create_row: t('新建条目'), edit_rows: t('批量修改条目'), archive: t('归档这一条'), trash: t('把这一条移到回收站'), notify: t('发送通知'), message: t('发到 Slack、Discord 等'), webhook: t('调用 Webhook'), confetti: t('撒彩带') }
const ICON: Record<string, any> = { set_props: PencilLine, create_row: CopyPlus, edit_rows: ListChecks, archive: Archive, trash: Trash2, notify: Bell, message: MessageSquareShare, webhook: Webhook, confetti: PartyPopper }
const upd = (i: number, x: Record<string, any>) => emit('update:modelValue', p.modelValue.map((a, j) => (j === i ? { ...a, ...x } : a)))
const setVal = (i: number, a: any, id: string, v: any) => upd(i, { [keyOf(a)]: { ...a[keyOf(a)], [id]: v } })
const unset = (i: number, a: any, id: string) => { const { [id]: _, ...r } = a[keyOf(a)]; upd(i, { [keyOf(a)]: r }) }
const addProp = (e: MouseEvent, i: number, a: any) => openMenu(e, propsOf(a).filter((x) => !(x.id in (a[keyOf(a)] ?? {}))).map((x) => ({ icon: PROP_ICONS[x.type], label: x.name, run: () => setVal(i, a, x.id, x.type === 'checkbox' ? true : null) })), { search: true })
const kinds = computed(() => Object.keys(LABEL).filter((k) => (k !== 'confetti' || p.button) && (p.source === 'row' || !['set_props', 'archive', 'trash'].includes(k))))
const add = (e: MouseEvent) => openMenu(e, kinds.value.map((k) => ({ icon: ICON[k], label: LABEL[k], run: () => emit('update:modelValue', [...p.modelValue, { type: k, ...(k === 'set_props' || k === 'archive' || k === 'trash' ? (k === 'set_props' ? { set: {} } : {}) : k === 'edit_rows' ? { where: [], set: {} } : k === 'create_row' ? { props: {}, title: '' } : k === 'notify' ? { user_ids: [], message: '' } : k === 'message' ? { url: '', message: '' } : k === 'confetti' ? {} : { url: '' }) }]) })))
/** 变量：触发条目的标题和各属性；Webhook 则是收到的 JSON */
const vars = computed(() => (p.source === 'webhook' ? ['body', 'body.title', 'body.text'] : p.source === 'schedule' ? [] : ['title', ...(here.value ? liveProps(here.value).filter((x) => !['title', 'formula', 'rollup', 'button', 'backlinks', 'files'].includes(x.type)).map((x) => x.name) : [])]))
const TEXTY = ['title', 'text', 'url', 'email', 'phone']
const has = (v: any, k: string) => !!v && typeof v === 'object' && k in v
const textOf = (v: any): string => (has(v, '$text') ? v.$text : typeof v === 'string' ? v : '')
/** 同一个属性可以填固定值，也可以由文字和变量拼出来、在原值上加减，或从触发当天往后推 */
function modes(e: MouseEvent, i: number, a: any, x: Prop) {
  const v = a[keyOf(a)][x.id], set = (n: any) => () => setVal(i, a, x.id, n), auto = has(v, '$text') || has(v, '$add') || has(v, '$days') || v === '$this'
  openMenu(e, [
    ...(TEXTY.includes(x.type) ? [] : [{ label: t('固定的值'), checked: !auto, run: set(x.type === 'checkbox' ? true : null) }, ...(vars.value.length ? [{ label: t('文字加变量'), checked: has(v, '$text'), run: set({ $text: '' }) }] : [])]),
    ...(x.type === 'number' && a.type !== 'create_row' ? [{ label: t('在原来的数上加减'), checked: has(v, '$add'), run: set({ $add: 1 }) }] : []),
    ...(x.type === 'date' ? [{ label: t('触发之后第几天'), checked: has(v, '$days'), run: set({ $days: 1 }) }] : []),
    ...(['relation', 'page_ref'].includes(x.type) && p.source === 'row' ? [{ label: t('链接到触发的条目'), checked: v === '$this', run: set('$this') }] : []),
    { divider: true }, { icon: X, label: t('移除'), run: () => unset(i, a, x.id) },
  ] as MenuItem[], { placement: 'bottom-end' })
}
const num = (e: Event) => parseNumber((e.target as HTMLInputElement).value) ?? 0
</script>

<template>
  <div class="col">
    <div v-for="(a, i) in modelValue" :key="i" class="act">
      <div class="row"><component :is="ICON[a.type]" :size="15" class="dim" /><b class="grow">{{ LABEL[a.type] ?? a.type }}</b><button class="icon-btn sm" :aria-label="t('删除动作')" @click="emit('update:modelValue', modelValue.filter((_, j) => j !== i))"><Trash2 :size="14" /></button></div>
      <template v-if="['set_props', 'create_row', 'edit_rows'].includes(a.type)">
        <button v-if="a.type !== 'set_props'" class="btn sm" @click="picking = { i, el: $event.currentTarget as Element }">{{ t('在：{name}', { name: a.database_id && a.database_id !== databaseId ? pageTitle(rec.get(a.database_id)) : t('当前数据库') }) }}</button>
        <select v-if="a.type === 'create_row' && (tplsOf(a).length || a.template_id)" class="input sm" :aria-label="t('模板')" :value="a.template_id ?? ''" @change="upd(i, { template_id: ($event.target as HTMLSelectElement).value || undefined })"><option value="">{{ t('空白页面') }}</option><option v-for="x in tplsOf(a)" :key="x.id" :value="x.id">{{ t('用模板「{name}」', { name: pageTitle(x) }) }}</option></select>
        <VarInput v-if="a.type === 'create_row'" :model-value="a.title" :vars="vars" :placeholder="t('标题')" @update:model-value="upd(i, { title: $event })" />
        <template v-if="a.type === 'edit_rows'"><span class="cap">{{ a.where?.length ? t('满足全部条件的条目') : a.all ? t('全部条目') : t('改哪些条目？先加一个条件，或选择全部') }}</span><ConditionList :key="a.database_id" :model-value="a.where ?? []" :database-id="a.database_id ?? databaseId" :linkable="source === 'row'" :add-label="t('添加条件')" @update:model-value="upd(i, { where: $event, all: undefined })" /><button v-if="!a.where?.length" class="btn sm ghost" @click="upd(i, { all: a.all ? undefined : true })">{{ a.all ? t('改为按条件') : t('改全部条目') }}</button><span class="cap">{{ t('改成') }}</span></template>
        <div v-for="x in filled(a)" :key="x.id" class="kv"><span class="ellipsis dim">{{ x.name }}</span><VarInput v-if="TEXTY.includes(x.type) || has(a[keyOf(a)][x.id], '$text')" :model-value="textOf(a[keyOf(a)][x.id])" :vars="vars" :placeholder="t('留空')" @update:model-value="setVal(i, a, x.id, TEXTY.includes(x.type) ? $event : { $text: $event })" /><label v-else-if="has(a[keyOf(a)][x.id], '$add')" class="nm">＋<input class="input sm" inputmode="decimal" :value="a[keyOf(a)][x.id].$add" @change="setVal(i, a, x.id, { $add: num($event) })"></label><label v-else-if="has(a[keyOf(a)][x.id], '$days')" class="nm"><input class="input sm" inputmode="numeric" :value="a[keyOf(a)][x.id].$days" @change="setVal(i, a, x.id, { $days: Math.round(num($event)) })">{{ t('天后') }}</label><span v-else-if="a[keyOf(a)][x.id] === '$this'" class="dim">{{ t('触发的这一条') }}</span><PropInput v-else :prop="x" :model-value="a[keyOf(a)][x.id]" dynamic @update:model-value="setVal(i, a, x.id, $event)" /><button class="icon-btn sm" :aria-label="t('更多')" @click="modes($event, i, a, x)"><Ellipsis :size="14" /></button></div>
        <button class="btn sm ghost" @click="addProp($event, i, a)"><Plus :size="13" />{{ t('设置一个属性') }}</button>
      </template>
      <template v-else-if="a.type === 'notify'">
        <button class="btn sm" @click="who = { i, el: $event.currentTarget as Element }">{{ a.user_ids?.length ? t('通知 {n} 位成员', { n: a.user_ids.length }) : t('选择成员') }}</button>
        <select v-if="people.length && source === 'row'" class="input sm" :value="a.prop_id ?? ''" @change="upd(i, { prop_id: ($event.target as HTMLSelectElement).value || undefined })"><option value="">{{ t('（可选）再通知某个人员属性里的人') }}</option><option v-for="x in people" :key="x.id" :value="x.id">{{ x.name }}</option></select>
        <VarInput :model-value="a.message" :vars="vars" :placeholder="t('消息')" @update:model-value="upd(i, { message: $event })" />
      </template>
      <template v-else-if="a.type === 'message'"><input class="input sm" :value="a.url" placeholder="https://hooks.slack.com/services/…" :aria-label="t('收信网址')" @change="upd(i, { url: ($event.target as HTMLInputElement).value.trim() })"><VarInput :model-value="a.message" :vars="vars" :placeholder="t('消息')" @update:model-value="upd(i, { message: $event })" /><span class="hint">{{ t('在聊天软件里建一个「传入 Webhook」，把网址贴在这里。支持 Slack、Discord、飞书、钉钉、企业微信、Google Chat、Mattermost。') }}</span></template>
      <template v-else-if="a.type === 'webhook'"><input class="input sm" :value="a.url" placeholder="https://" @change="upd(i, { url: ($event.target as HTMLInputElement).value.trim() })"><span class="hint">{{ t('以 POST JSON 发送条目内容。需要管理员在系统设置中开启。') }}</span></template>
    </div>
    <button class="btn sm" style="align-self: start" @click="add"><Plus :size="14" />{{ t('添加动作') }}</button>
    <PagePicker v-if="picking" :anchor="picking.el" kind="database" @close="picking = null" @pick="upd(picking!.i, { database_id: $event, ...(modelValue[picking!.i].type === 'edit_rows' ? { set: {}, where: [] } : { props: {}, template_id: undefined }) }); picking = null" />
    <Popover v-if="who" :anchor="who.el" :width="260" @close="who = null"><PersonPicker :model-value="modelValue[who.i].user_ids ?? []" @update:model-value="upd(who!.i, { user_ids: $event })" @done="who = null" /></Popover>
  </div>
</template>

<style scoped>
.act { display: grid; gap: 7px; padding: 10px; border-radius: var(--r-2); background: var(--bg-soft); justify-items: start; }
.act > .row, .act > .input, .kv { width: 100%; }
.cap { font-size: 12.5px; color: var(--fg-3); } .nm { display: flex; align-items: center; gap: 6px; color: var(--fg-3); white-space: nowrap; } .nm .input { width: 80px; }
.act b { font-weight: 550; font-size: 13px; }
.kv { display: grid; grid-template-columns: 88px minmax(0, 1fr) 22px; align-items: center; gap: 6px; font-size: 13px; }
</style>
