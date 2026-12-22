<script setup lang="ts">
/** 属性的显示、隐藏、排序与编辑。 */
import { ChevronRight, Eye, EyeOff, GripVertical, Plus, RotateCcw } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { commit } from '@/store/tx'
import { openMenu, type MenuItem } from '@/store/ui'
import type { PropType } from '@/types'
import { ADDABLE, propLabel, useDb } from './ctx'
import { PROP_ICONS } from './icons'

const db = useDb(), emit = defineEmits<{ edit: [id: string] }>()
const q = ref(''), drag = ref(''), over = ref('')
const order = computed(() => { const c = db.config.value.order, all = db.props.value; if (!c?.length) return all; const i = (id: string) => { const n = c.indexOf(id); return n < 0 ? 1e6 : n }; return [...all].sort((a, b) => i(a.id) - i(b.id)) })
const hit = (n: string) => !q.value || n.toLowerCase().includes(q.value.toLowerCase())
const on = computed(() => order.value.filter((p) => db.isShown(p.id) && hit(p.name))), off = computed(() => order.value.filter((p) => !db.isShown(p.id) && hit(p.name)))
const deleted = computed(() => [...db.d.props.values()].filter((p) => p.deleted_at && Date.now() - p.deleted_at < 30 * 864e5))
function drop() {
  const l = order.value.map((p) => p.id), i = l.indexOf(drag.value), j = l.indexOf(over.value)
  if (i >= 0 && j >= 0 && i !== j) { l.splice(i, 1); l.splice(j, 0, drag.value); db.set({ order: l }, t('调整属性顺序')) }
  drag.value = over.value = ''
}
const all = (show: boolean) => (db.type.value === 'table' ? db.set({ hidden: show ? [] : db.props.value.filter((p) => p.type !== 'title').map((p) => p.id) }) : db.set({ shown: show ? db.props.value.filter((p) => p.type !== 'title').map((p) => p.id) : [] }))
const add = (e: MouseEvent) => openMenu(e, ADDABLE.map((x): MenuItem => ({ icon: PROP_ICONS[x], label: propLabel(x), run: () => emit('edit', db.addProp(x as PropType)) })), { search: true, width: 220 })
</script>

<template>
  <div>
    <input v-if="db.props.value.length > 8" v-model="q" class="input sm" style="margin-bottom: 6px" :placeholder="t('查找属性…')">
    <template v-for="(list, k) in [on, off]" :key="k">
      <div v-if="list.length" class="sec"><span>{{ k ? t('已隐藏') : t('显示') }}</span><button class="lnk" @click="all(!!k)">{{ k ? t('全部显示') : t('全部隐藏') }}</button></div>
      <div v-for="p in list" :key="p.id" class="p" :class="{ over: over === p.id && drag }" :draggable="!q" @dragstart="drag = p.id" @dragover.prevent="over = p.id" @drop.prevent="drop" @dragend="drag = over = ''">
        <GripVertical :size="13" class="grip" /><button class="nm" @click="emit('edit', p.id)"><component :is="PROP_ICONS[p.type]" :size="15" class="dim" /><span class="ellipsis">{{ p.name }}</span></button>
        <button class="icon-btn sm" :disabled="p.type === 'title'" :aria-label="k ? t('显示') : t('隐藏')" @click="db.toggleProp(p.id)"><component :is="k ? EyeOff : Eye" :size="15" /></button><ChevronRight :size="14" class="dimmer" @click="emit('edit', p.id)" />
      </div>
    </template>
    <template v-if="db.structural.value">
      <div class="divider" />
      <button class="p act" @click="add"><Plus :size="15" />{{ t('新建属性') }}</button>
      <details v-if="deleted.length"><summary class="p act dimmer">{{ t('最近删除的属性 {n}', { n: deleted.length }) }}</summary><div v-for="p in deleted" :key="p.id" class="p"><component :is="PROP_ICONS[p.type]" :size="15" class="dim" /><span class="grow ellipsis">{{ p.name }}</span><button class="btn sm ghost" @click="commit({ op: 'prop.restore', database_id: db.id, id: p.id }, { label: t('恢复属性') })"><RotateCcw :size="13" />{{ t('恢复') }}</button></div></details>
    </template>
  </div>
</template>

<style scoped>
.sec { display: flex; justify-content: space-between; padding: 6px 8px 3px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.lnk { color: var(--accent-text); font-weight: 500; }
.p { display: flex; align-items: center; gap: 5px; width: 100%; height: 31px; padding: 0 6px 0 4px; border-radius: var(--r-2); }
.p:hover { background: var(--bg-hover); }
.over { box-shadow: 0 -2px 0 var(--accent); }
.nm { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; height: 100%; }
.grip { color: var(--fg-4); cursor: grab; }
.act { gap: 9px; padding-left: 9px; cursor: pointer; list-style: none; }
</style>
