<script setup lang="ts">
/** 动作列表：按钮属性与自动化共用。 */
import { Bell, CopyPlus, PencilLine, Plus, Trash2, Webhook, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { dbs, liveProps, rec } from '@/store/records'
import { openMenu } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Prop } from '@/types'
import PagePicker from '@/ui/PagePicker.vue'
import { ensureDb } from './engine'
import { PROP_ICONS } from './icons'
import PersonPicker from './PersonPicker.vue'
import Popover from '@/ui/Popover.vue'
import PropInput from './PropInput.vue'
import { isEditable } from './values'

const p = defineProps<{ modelValue: any[]; databaseId: string }>()
const emit = defineEmits<{ 'update:modelValue': [v: any[]] }>()
const picking = ref<{ i: number; el: Element } | null>(null), who = ref<{ i: number; el: Element } | null>(null)
const here = computed(() => dbs.get(p.databaseId))
const targetOf = (a: any) => (a.type === 'create_row' ? ensureDb(a.database_id ?? p.databaseId) : here.value)
const propsOf = (a: any) => { const d = targetOf(a); return d ? liveProps(d).filter((x) => isEditable(x) && x.type !== 'title') : [] }
const keyOf = (a: any) => (a.type === 'create_row' ? 'props' : 'set')
const filled = (a: any) => { const d = targetOf(a); return Object.keys(a[keyOf(a)] ?? {}).map((id) => d?.props.get(id)).filter((x): x is Prop => !!x) }
const people = computed(() => (here.value ? liveProps(here.value).filter((x) => x.type === 'person') : []))
const LABEL: Record<string, string> = { set_props: t('编辑属性'), create_row: t('新建条目'), notify: t('发送通知'), webhook: t('调用 Webhook') }
const ICON: Record<string, any> = { set_props: PencilLine, create_row: CopyPlus, notify: Bell, webhook: Webhook }
const upd = (i: number, x: Record<string, any>) => emit('update:modelValue', p.modelValue.map((a, j) => (j === i ? { ...a, ...x } : a)))
const setVal = (i: number, a: any, id: string, v: any) => upd(i, { [keyOf(a)]: { ...a[keyOf(a)], [id]: v } })
const unset = (i: number, a: any, id: string) => { const { [id]: _, ...r } = a[keyOf(a)]; upd(i, { [keyOf(a)]: r }) }
const addProp = (e: MouseEvent, i: number, a: any) => openMenu(e, propsOf(a).filter((x) => !(x.id in (a[keyOf(a)] ?? {}))).map((x) => ({ icon: PROP_ICONS[x.type], label: x.name, run: () => setVal(i, a, x.id, x.type === 'checkbox' ? true : null) })), { search: true })
const add = (e: MouseEvent) => openMenu(e, Object.keys(LABEL).map((k) => ({ icon: ICON[k], label: LABEL[k], run: () => emit('update:modelValue', [...p.modelValue, { type: k, ...(k === 'set_props' ? { set: {} } : k === 'create_row' ? { props: {}, title: '' } : k === 'notify' ? { user_ids: [], message: '' } : { url: '' }) }]) })))
</script>

<template>
  <div class="col">
    <div v-for="(a, i) in modelValue" :key="i" class="act">
      <div class="row"><component :is="ICON[a.type]" :size="15" class="dim" /><b class="grow">{{ LABEL[a.type] ?? a.type }}</b><button class="icon-btn sm" :aria-label="t('删除动作')" @click="emit('update:modelValue', modelValue.filter((_, j) => j !== i))"><Trash2 :size="14" /></button></div>
      <template v-if="a.type === 'set_props' || a.type === 'create_row'">
        <template v-if="a.type === 'create_row'"><button class="btn sm" @click="picking = { i, el: $event.currentTarget as Element }">{{ t('在：{name}', { name: a.database_id && a.database_id !== databaseId ? pageTitle(rec.get(a.database_id)) : t('当前数据库') }) }}</button><input class="input sm" :value="a.title" :placeholder="t('标题，可用 {{title}} 引用触发条目')" @change="upd(i, { title: ($event.target as HTMLInputElement).value })"></template>
        <div v-for="x in filled(a)" :key="x.id" class="kv"><span class="ellipsis dim">{{ x.name }}</span><PropInput :prop="x" :model-value="a[keyOf(a)][x.id]" dynamic @update:model-value="setVal(i, a, x.id, $event)" /><button class="icon-btn sm" :aria-label="t('移除')" @click="unset(i, a, x.id)"><X :size="13" /></button></div>
        <button class="btn sm ghost" @click="addProp($event, i, a)"><Plus :size="13" />{{ t('设置一个属性') }}</button>
      </template>
      <template v-else-if="a.type === 'notify'">
        <button class="btn sm" @click="who = { i, el: $event.currentTarget as Element }">{{ a.user_ids?.length ? t('通知 {n} 位成员', { n: a.user_ids.length }) : t('选择成员') }}</button>
        <select v-if="people.length" class="input sm" :value="a.prop_id ?? ''" @change="upd(i, { prop_id: ($event.target as HTMLSelectElement).value || undefined })"><option value="">{{ t('（可选）再通知某个人员属性里的人') }}</option><option v-for="x in people" :key="x.id" :value="x.id">{{ x.name }}</option></select>
        <input class="input sm" :value="a.message" :placeholder="t('消息，可用 {{title}}')" @change="upd(i, { message: ($event.target as HTMLInputElement).value })">
      </template>
      <template v-else-if="a.type === 'webhook'"><input class="input sm" :value="a.url" placeholder="https://" @change="upd(i, { url: ($event.target as HTMLInputElement).value.trim() })"><span class="hint">{{ t('以 POST JSON 发送条目内容。需要管理员在系统设置中开启。') }}</span></template>
    </div>
    <button class="btn sm" style="align-self: start" @click="add"><Plus :size="14" />{{ t('添加动作') }}</button>
    <PagePicker v-if="picking" :anchor="picking.el" kind="database" @close="picking = null" @pick="upd(picking!.i, { database_id: $event, props: {} }); picking = null" />
    <Popover v-if="who" :anchor="who.el" :width="260" @close="who = null"><PersonPicker :model-value="modelValue[who.i].user_ids ?? []" @update:model-value="upd(who!.i, { user_ids: $event })" @done="who = null" /></Popover>
  </div>
</template>

<style scoped>
.act { display: grid; gap: 7px; padding: 10px; border-radius: var(--r-2); background: var(--bg-soft); justify-items: start; }
.act > .row, .act > .input, .kv { width: 100%; }
.act b { font-weight: 550; font-size: 13px; }
.kv { display: grid; grid-template-columns: 88px minmax(0, 1fr) 22px; align-items: center; gap: 6px; font-size: 13px; }
</style>
