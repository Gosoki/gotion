<script setup lang="ts">
/** 选中多行后的批量操作条。 */
import { Archive, Copy, CornerUpRight, Link2, Merge, PencilLine, Trash2, X } from '@lucide/vue'
import { ref } from 'vue'
import { t } from '@/lib/i18n'
import { newId } from '@/lib/ids'
import { copyText } from '@/lib/util'
import { pageUrl } from '@/store/nav'
import { archive, trash } from '@/store/pageMenu'
import { rec } from '@/store/records'
import { commit } from '@/store/tx'
import { openMenu, panels, toast } from '@/store/ui'
import type { Prop } from '@/types'
import Popover from '@/ui/Popover.vue'
import { useDb } from './ctx'
import { PROP_ICONS } from './icons'
import PropInput from './PropInput.vue'
import { isEditable, rawOf, setValue } from './values'

const p = defineProps<{ ids: string[] }>(), emit = defineEmits<{ clear: [] }>()
const db = useDb(), editing = ref<{ prop: Prop; el: Element; v: any } | null>(null)
const pick = (e: MouseEvent) => { const el = e.currentTarget as Element; openMenu(e, db.props.value.filter((x) => isEditable(x) && x.type !== 'title').map((x) => ({ icon: PROP_ICONS[x.type], label: x.name, run: () => { const vals = p.ids.map((i) => JSON.stringify((rec.has(i) ? rawOf(rec.get(i)!, x) : null) ?? null)); editing.value = { prop: x, el, v: vals.every((v) => v === vals[0]) ? JSON.parse(vals[0]!) : null } } })), { search: true, placement: 'top-start' }) }
function apply(v: any) { editing.value!.v = v; setValue(p.ids, editing.value!.prop, v) }
function duplicate() { void commit(p.ids.map((id) => ({ op: 'page.duplicate', id, new_id: newId() })), { label: t('复制 {n} 项', { n: p.ids.length }) }); emit('clear') }
async function links() { await copyText(p.ids.map((i) => pageUrl(i)).join('\n')); toast(t('链接已复制')) }
function stow() { const on = !p.ids.every((i) => rec.get(i)?.archived_at); archive([...p.ids], on); emit('clear') }
function remove() { trash([...p.ids]); emit('clear') }
</script>

<template>
  <Teleport to="body">
    <div class="bb" role="toolbar" :aria-label="t('批量操作')">
      <span class="n">{{ t('已选 {n} 项', { n: ids.length }) }}</span>
      <template v-if="db.writable.value"><button @click="pick"><PencilLine :size="15" />{{ t('编辑属性') }}</button><button @click="duplicate"><Copy :size="15" />{{ t('复制') }}</button><button @click="panels.move = [...ids]"><CornerUpRight :size="15" />{{ t('移动') }}</button><button v-if="ids.length > 1" @click="panels.merge = { db: db.d.id, ids: [...ids] }; emit('clear')"><Merge :size="15" />{{ t('合并') }}</button></template>
      <button @click="links"><Link2 :size="15" />{{ t('链接') }}</button>
      <button v-if="db.writable.value" @click="stow"><Archive :size="15" />{{ ids.every((i) => rec.get(i)?.archived_at) ? t('取消归档') : t('归档') }}</button>
      <button v-if="db.writable.value" class="del" @click="remove"><Trash2 :size="15" />{{ t('删除') }}</button>
      <button :aria-label="t('取消选择')" @click="emit('clear')"><X :size="15" /></button>
      <Popover v-if="editing" :anchor="editing.el" placement="top-start" :width="280" pad @close="editing = null"><div class="col"><b>{{ editing.prop.name }}</b><PropInput :prop="editing.prop" :model-value="editing.v" @update:model-value="apply" /></div></Popover>
    </div>
  </Teleport>
</template>

<style scoped>
.bb { position: fixed; bottom: 22px; left: 50%; translate: -50% 0; z-index: 40; display: flex; align-items: center; gap: 2px; padding: 5px; border-radius: var(--r-3); background: #2a2925; color: #f1efe6; box-shadow: var(--shadow-3); animation: up .18s var(--ease); max-width: calc(100vw - 16px); overflow-x: auto; }
@keyframes up { from { transform: translateY(16px); opacity: 0; } }
.bb > button { display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 10px; border-radius: var(--r-2); white-space: nowrap; font-size: 13px; }
.bb > button:hover { background: rgba(255, 255, 255, .12); }
.n { padding: 0 10px; font-size: 13px; font-weight: 600; white-space: nowrap; }
.del { color: #f2a496; }
</style>
