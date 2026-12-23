<script setup lang="ts">
/** 单选 / 多选 / 状态：输入即搜即建，拖动排序，就地改名改色。敲 @ 或 [[ 则改为找页面，链接记到链接列。 */
import { Check, GripVertical, MoreHorizontal, Plus, Trash2, X } from '@lucide/vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { COLORS, colorName } from '@/lib/colors'
import { t } from '@/lib/i18n'
import { fuzzy } from '@/lib/util'
import { commit } from '@/store/tx'
import { toast } from '@/store/ui'
import { can } from '@/store/workspace'
import type { Option, Prop } from '@/types'
import Popover from '@/ui/Popover.vue'
import { options, STATUS, statusGroup } from './engine'
import OptionTag from './OptionTag.vue'
import LinkList from './LinkList.vue'
import { linkColumn, linkRow, newOption, optionsOp } from './values'

const p = withDefaults(defineProps<{ prop: Prop; modelValue: string[]; multi?: boolean; initial?: string; groups?: boolean; rowId?: string }>(), { initial: '' })
const emit = defineEmits<{ 'update:modelValue': [v: string[]]; done: [] }>()
const q = ref(p.initial), at = ref(0), input = ref<HTMLInputElement | null>(null), editing = ref<{ o: Option; el: Element } | null>(null)
onMounted(() => { input.value?.focus({ preventScroll: true }); if (p.initial) input.value?.setSelectionRange(99, 99) })
const all = computed(() => { const l = options(p.prop); return p.prop.type === 'status' ? [...l].sort((a, b) => STATUS.indexOf(a.group ?? 'todo') - STATUS.indexOf(b.group ?? 'todo')) : l })
const hits = computed(() => { const s = q.value.trim(); return s ? all.value.map((o) => ({ o, s: fuzzy(s, o.name) })).filter((x) => x.s >= 0).sort((a, b) => b.s - a.s).map((x) => x.o) : all.value })
const editable = computed(() => can(p.prop.database_id, 'edit'))
const canAdd = computed(() => editable.value && !!q.value.trim() && !all.value.some((o) => o.name.toLowerCase() === q.value.trim().toLowerCase()))
const chosen = computed(() => p.modelValue.map((i) => all.value.find((o) => o.id === i)).filter((o): o is Option => !!o))
function pick(id: string) {
  if (!p.multi) { emit('update:modelValue', p.modelValue[0] === id && p.prop.type !== 'status' ? [] : [id]); emit('done'); return }
  emit('update:modelValue', p.modelValue.includes(id) ? p.modelValue.filter((x) => x !== id) : [...p.modelValue, id])
  q.value = ''
  input.value?.focus()
}
function add() {
  const o = newOption(p.prop, q.value)
  void commit(optionsOp(p.prop, [...options(p.prop), o]), { label: t('新建选项') })
  q.value = ''
  if (!p.multi) { emit('update:modelValue', [o.id]); emit('done') } else emit('update:modelValue', [...p.modelValue, o.id])
}
// ── 标签里放不了链接：找到的页面记到同一行的链接列 ─────────
const links = ref<InstanceType<typeof LinkList> | null>(null)
const lq = computed(() => (p.rowId && linkColumn(p.prop.database_id) ? /^\s*(\[\[|【【|[@＠])([^\]】]*)/.exec(q.value) : null))
function link(id: string, title: string) { const name = linkRow(p.rowId!, p.prop.database_id, id); if (name) toast(t('「{title}」已记到「{name}」列', { title, name })); else toast(t('没有权限执行此操作'), { kind: 'error' }); emit('done') }
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  if (lq.value && !hits.value.length && links.value?.key(e)) { e.preventDefault(); e.stopPropagation(); return }
  const n = hits.value.length + (canAdd.value ? 1 : 0)
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.value = n ? (at.value + (e.key === 'ArrowDown' ? 1 : -1) + n) % n : 0; void nextTick(() => document.querySelector('.oe .o.at')?.scrollIntoView({ block: 'nearest' })) }
  else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); const o = hits.value[at.value]; if (o) pick(o.id); else if (canAdd.value) add(); else emit('done') }
  else if (e.key === 'Backspace' && !q.value && p.modelValue.length) emit('update:modelValue', p.multi ? p.modelValue.slice(0, -1) : [])
  else if (e.key === 'Tab') { e.preventDefault(); emit('done') }
}
// ── 选项管理 ─────────────────────────────────────────────
const patch = (id: string, x: Partial<Option>) => { void commit(optionsOp(p.prop, options(p.prop).map((o) => (o.id === id ? { ...o, ...x } : o))), { label: t('编辑选项') }); if (editing.value?.o.id === id) editing.value = { ...editing.value, o: { ...editing.value.o, ...x } } }
function remove(id: string) { editing.value = null; void commit(optionsOp(p.prop, options(p.prop).filter((o) => o.id !== id)), { label: t('删除选项') }) }
const drag = ref(''), over = ref('')
function drop() {
  const l = [...all.value], i = l.findIndex((o) => o.id === drag.value), j = l.findIndex((o) => o.id === over.value)
  if (i >= 0 && j >= 0 && i !== j) { const [x] = l.splice(i, 1); const tgt = all.value[j]!; l.splice(j, 0, p.prop.type === 'status' ? { ...x!, group: tgt.group ?? 'todo' } : x!); void commit(optionsOp(p.prop, l), { label: t('调整选项顺序') }) }
  drag.value = over.value = ''
}
const head = (i: number) => p.prop.type === 'status' && !q.value && (i === 0 || (hits.value[i]!.group ?? 'todo') !== (hits.value[i - 1]!.group ?? 'todo'))
</script>

<template>
  <div class="oe">
    <div class="top" @click="input?.focus()"><span v-for="o in chosen" :key="o.id" class="tag" :style="{ background: `var(--t-${o.color ?? 'gray'})` }"><span>{{ o.name }}</span><button v-if="multi || prop.type !== 'status'" :aria-label="t('移除')" @click.stop="emit('update:modelValue', modelValue.filter((x) => x !== o.id))"><X :size="12" /></button></span><input ref="input" v-model="q" autofocus :placeholder="chosen.length ? '' : rowId ? t('搜索或新建，@ 链接到页面') : t('搜索或新建选项')" @keydown="key" @input="at = 0"></div>
    <div class="list scroll">
      <div v-if="!q && !all.length" class="hint" style="padding: 8px 10px">{{ t('输入名称后按回车即可新建选项') }}</div>
      <template v-for="(o, i) in hits" :key="o.id">
        <div v-if="head(i)" class="sec">{{ statusGroup(o.group ?? 'todo') }}</div>
        <div class="o" :class="{ at: at === i, over: over === o.id && drag }" :draggable="editable && !q" role="option" :aria-selected="modelValue.includes(o.id)" @pointermove="at = i" @click="pick(o.id)" @dragstart.stop="drag = o.id" @dragover.prevent="over = o.id" @drop.prevent="drop" @dragend="drag = over = ''">
          <GripVertical v-if="editable && !q" :size="13" class="grip" /><OptionTag :name="o.name" :color="o.color" :dot="prop.type === 'status'" /><span class="grow" /><Check v-if="modelValue.includes(o.id)" :size="14" class="ck" /><button v-if="editable" class="icon-btn sm more" :aria-label="t('编辑选项')" @click.stop="editing = { o, el: $event.currentTarget as Element }"><MoreHorizontal :size="15" /></button>
        </div>
      </template>
      <template v-if="lq"><div class="sec">{{ t('链接到') }}</div><LinkList ref="links" :q="lq[2]!" :self="rowId" :soft="lq[1]!.length === 1" class="fl" @pick="link" /></template>
      <div v-if="canAdd && (!lq || lq[1]!.length === 1)" class="o" :class="{ at: at === hits.length && !links?.armed }" @pointermove="at = hits.length" @click="add"><Plus :size="14" class="dimmer" />{{ lq ? t('新建选项') : t('新建') }} <OptionTag :name="q.trim()" :color="newOption(prop, q).color" /></div>
    </div>
    <Popover v-if="editing" :anchor="editing.el" :width="210" placement="right-start" @close="editing = null">
      <div class="ed">
        <input class="input sm" :value="editing.o.name" autofocus @change="patch(editing!.o.id, { name: ($event.target as HTMLInputElement).value.trim() || editing!.o.name })" @keydown.enter="($event.target as HTMLInputElement).blur(); editing = null">
        <button class="b" @click="remove(editing!.o.id)"><Trash2 :size="15" />{{ t('删除') }}</button>
        <template v-if="prop.type === 'status'"><div class="sec">{{ t('分组') }}</div><button v-for="g in STATUS" :key="g" class="b" @click="patch(editing!.o.id, { group: g })"><span class="grow">{{ statusGroup(g) }}</span><Check v-if="(editing.o.group ?? 'todo') === g" :size="14" class="ck" /></button></template>
        <div class="sec">{{ t('颜色') }}</div>
        <button v-for="c in COLORS" :key="c" class="b" @click="patch(editing!.o.id, { color: c })"><i class="sw" :style="{ background: `var(--t-${c})` }" /><span class="grow">{{ colorName(c) }}</span><Check v-if="(editing.o.color ?? 'gray') === c" :size="14" class="ck" /></button>
      </div>
    </Popover>
  </div>
</template>

<style scoped>
.top { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; padding: 8px 10px; background: var(--bg-soft); border-bottom: 1px solid var(--line); cursor: text; max-height: 130px; overflow: auto; }
.top input { flex: 1; min-width: 90px; border: 0; background: none; height: 22px; }
.top .tag button { display: grid; margin-right: -3px; opacity: .6; } .top .tag button:hover { opacity: 1; }
.list { padding: 5px; max-height: 300px; }
.fl { padding: 0; max-height: none; overflow: visible; }
.sec { padding: 6px 8px 3px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.o { display: flex; align-items: center; gap: 6px; min-height: 30px; padding: 2px 4px 2px 6px; border-radius: var(--r-2); cursor: pointer; }
.o.at { background: var(--bg-hover); }
.o.over { box-shadow: 0 -2px 0 var(--accent); }
.grip { color: var(--fg-4); cursor: grab; }
.more { opacity: 0; } .o:hover .more { opacity: 1; }
.ck { color: var(--accent-text); }
.ed { padding: 8px 5px 5px; } .ed .input { width: calc(100% - 6px); margin: 0 3px 5px; }
.b { display: flex; align-items: center; gap: 8px; width: 100%; height: 28px; padding: 0 8px; border-radius: var(--r-2); } .b:hover { background: var(--bg-hover); }
.sw { width: 16px; height: 16px; border-radius: 4px; }
@media (max-width: 760px) { .more { opacity: 1; } .o { min-height: 38px; } }
</style>
