<script setup lang="ts">
/** 关联与自由链接：前者只在绑定的数据库里选，后者哪里都能选；没有就直接新建。 */
import { Minus, Plus } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { newId } from '@/lib/ids'
import { fuzzy } from '@/lib/util'
import { openPage } from '@/store/nav'
import { dbRows, dbState } from '@/store/records'
import { commit } from '@/store/tx'
import { can, page, pageTitle } from '@/store/workspace'
import type { Page, Prop } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import { display, ensureDb } from './engine'
import LinkList from './LinkList.vue'

const p = withDefaults(defineProps<{ prop: Prop; modelValue: string[]; self?: string; initial?: string }>(), { initial: '' })
const emit = defineEmits<{ 'update:modelValue': [v: string[]]; done: [] }>()
const q = ref(p.initial), at = ref(0), input = ref<HTMLInputElement | null>(null)
onMounted(() => input.value?.focus({ preventScroll: true }))
const any = computed(() => p.prop.type !== 'relation'), dbId = computed(() => p.prop.config.database_id as string | undefined)
const other = computed(() => ensureDb(dbId.value))
const extra = computed(() => (other.value ? [...other.value.props.values()].filter((x) => !x.deleted_at && ['select', 'status', 'date', 'person'].includes(x.type)).slice(0, 1) : []))
/** 在回收站里的不显示，也不用管：保存时会替它留着 */
const ids = computed(() => p.modelValue.filter((i) => !page(i)?.trashed_at))
const picked = computed(() => ids.value.map((id) => ({ id, p: page(id) })).filter((x) => x.p))
/** 这一列已经链接到哪些表：新建时优先放进同一张表 */
const linked = computed(() => (any.value ? dbRows(dbState(p.prop.database_id)).slice(0, 200).flatMap((r) => (r.props?.[p.prop.id] as string[] | undefined) ?? []) : []))
const free = ref<InstanceType<typeof LinkList> | null>(null)
const list = computed(() => {
  const s = q.value.trim(), src: Page[] = any.value ? [] : other.value ? dbRows(other.value).filter((r) => !r.is_template) : []
  return src.filter((r) => r.id !== p.self && !p.modelValue.includes(r.id)).map((r) => ({ r, s: s ? fuzzy(s, pageTitle(r)) : r.updated_at / 1e15 })).filter((x) => x.s >= 0).sort((a, b) => b.s - a.s).slice(0, 60).map((x) => x.r)
})
const canAdd = computed(() => !any.value && !!q.value.trim() && !!dbId.value && can(dbId.value, 'content'))
function add(id: string) { if (p.prop.config.limit === 1) { emit('update:modelValue', [id]); emit('done'); return } emit('update:modelValue', [...ids.value, id]); q.value = ''; at.value = 0; input.value?.focus() }
function create() {
  const id = newId()
  void commit({ op: 'page.create', id, db_id: dbId.value, title: q.value.trim() }, { label: t('新建条目') })
  add(id)
}
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  if (any.value && free.value?.key(e)) { e.preventDefault(); e.stopPropagation(); return }
  const n = list.value.length + (canAdd.value ? 1 : 0)
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.value = n ? (at.value + (e.key === 'ArrowDown' ? 1 : -1) + n) % n : 0 } else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); const r = list.value[at.value]; if (r) add(r.id); else if (canAdd.value) create() } else if (e.key === 'Backspace' && !q.value) emit('update:modelValue', ids.value.slice(0, -1)); else if (e.key === 'Tab') { e.preventDefault(); emit('done') }
}
</script>

<template>
  <div>
    <div class="f"><input ref="input" v-model="q" class="input sm" autofocus :placeholder="any ? t('链接到任何表的任何一条、任何页面…') : t('在「{name}」中搜索…', { name: pageTitle(page(dbId)) })" @keydown="key" @input="at = 0"></div>
    <div class="list scroll">
      <template v-if="picked.length"><div class="sec">{{ t('已关联 {n} 项', { n: picked.length }) }}</div><div v-for="x in picked" :key="x.id" class="o"><button class="grow row" @click="openPage(x.id, 'side'); emit('done')"><PageIcon :icon="x.p!.icon" :kind="x.p!.kind" :size="16" /><span class="ellipsis">{{ pageTitle(x.p) }}</span></button><button class="icon-btn sm" :aria-label="t('取消关联')" @click="emit('update:modelValue', ids.filter((i) => i !== x.id))"><Minus :size="14" /></button></div><div class="sec">{{ t('选择更多') }}</div></template>
      <LinkList v-if="any" ref="free" :q="q" :self="self" :exclude="modelValue" :linked="linked" class="fl" @pick="add" />
      <template v-else>
        <button v-for="(r, i) in list" :key="r.id" class="o" :class="{ at: at === i }" @pointermove="at = i" @click="add(r.id)"><PageIcon :icon="r.icon" :kind="r.kind" :size="16" /><span class="ellipsis grow">{{ pageTitle(r) }}</span><small v-for="x in extra" :key="x.id" class="dimmer ellipsis" style="max-width: 40%">{{ display(r, x) }}</small></button>
        <button v-if="canAdd" class="o" :class="{ at: at === list.length }" @pointermove="at = list.length" @click="create"><Plus :size="15" />{{ t('新建「{q}」', { q: q.trim() }) }}</button>
        <div v-if="other?.state.status === 'loading'" class="hint" style="padding: 10px">{{ t('加载中…') }}</div>
        <div v-else-if="!list.length && !canAdd" class="hint" style="padding: 10px">{{ t('没有更多条目') }}</div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.f { padding: 8px; }
.list { padding: 0 5px 5px; max-height: 320px; }
.fl { padding: 0; max-height: none; overflow: visible; }
.sec { padding: 6px 8px 3px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.o { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 31px; padding: 0 8px; border-radius: var(--r-2); }
.o.at, .o:hover { background: var(--bg-hover); }
</style>
