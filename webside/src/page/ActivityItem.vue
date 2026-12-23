<script setup lang="ts">
/** 一条动态。属性改动列出新旧值，能改的可以单独改回去；删掉的条目可以就地恢复。 */
import { Archive, ArchiveRestore, Clock, FilePlus2, Import, Merge, PencilLine, RotateCcw, SlidersHorizontal, Trash2, Type, Undo2 } from '@lucide/vue'
import { computed } from 'vue'
import { isEditable, setValue } from '@/database/values'
import { propLabelOf } from '@/lib/activity'
import { formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { dbState, liveProps, member, rec } from '@/store/records'
import { commit } from '@/store/tx'
import { can } from '@/store/workspace'
import type { Prop } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'

export interface Act { id: string; type: string; user_id: string | null; data: Record<string, any>; created_at: number; page_id?: string; title?: string; icon?: string; trashed?: boolean }
/** pageId 是动态所属的页面；named 时同时写出是哪个条目 */
const p = defineProps<{ act: Act; pageId: string; named?: boolean }>()
const emit = defineEmits<{ open: [e: MouseEvent]; restored: [] }>()
const ICON: Record<string, any> = { created: FilePlus2, title: Type, props: SlidersHorizontal, content: PencilLine, trashed: Trash2, archived: Archive, unarchived: ArchiveRestore, restored: RotateCcw, version_restored: Clock, merged: Merge, imported: Import }
const row = computed(() => rec.get(p.pageId)), db = computed(() => (row.value?.db_id ? dbState(row.value.db_id) : null))
const text = computed(() => { const a = p.act; return ({ created: p.named && row.value?.kind !== 'database' ? t('新建了条目') : t('创建了页面'), imported: t('导入了 {n} 条', { n: a.data.count }), content: t('编辑了正文'), trashed: t('移到了回收站'), restored: t('恢复了页面'), merged: a.data.title ? t('并入了「{name}」', { name: a.data.title }) : t('并入了另一条'), archived: t('归档了页面'), unarchived: t('取消了归档'), title: t('把标题改为「{name}」', { name: a.data.title?.[1] || t('无标题') }), version_restored: t('还原到 {time} 的版本', { time: a.data.at ? formatStamp(a.data.at) : '' }), props: t('修改了属性') } as Record<string, string>)[a.type] ?? a.type })
const changes = computed(() => (p.act.type !== 'props' ? [] : Object.entries(p.act.data as Record<string, [any, any]>).map(([id, [old, now]]) => { const q = db.value?.props.get(id); return { id, q, name: q?.name ?? t('已删除的属性'), old, a: propLabelOf(q, old), b: propLabelOf(q, now) } })))
const title = computed<Prop | undefined>(() => db.value ? liveProps(db.value).find((x) => x.type === 'title') : undefined)
const same = (a: any, b: any) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
function revertible(q: Prop | undefined, old: any, label: string) {
  const r = row.value
  if (!q || q.deleted_at || !r || r.trashed_at || !isEditable(q) || !can(r.id, 'content') || label.includes('?')) return false
  return !same(q.type === 'title' ? r.title : r.props?.[q.id], old)
}
const undo = (q: Prop, old: any) => setValue(p.pageId, q, old)
function restore() { void commit({ op: 'page.restore', id: p.pageId }, { label: t('恢复页面') }); emit('restored') }
</script>

<template>
  <div class="a">
    <component :is="ICON[act.type] ?? PencilLine" :size="15" class="ic" />
    <div class="body">
      <button v-if="named" class="who" @click="emit('open', $event)"><PageIcon v-if="act.icon" :icon="act.icon" :size="15" /><b class="ellipsis" :class="{ gone: act.trashed }">{{ act.title || t('无标题') }}</b></button>
      <p><b>{{ member(act.user_id)?.name ?? t('自动化') }}</b> {{ text }}
        <button v-if="act.type === 'title' && title && revertible(title, act.data.title?.[0], '')" class="back" @click="undo(title, act.data.title[0])"><Undo2 :size="12" />{{ t('改回') }}</button>
        <button v-if="act.type === 'trashed' && act.trashed" class="back" @click="restore"><RotateCcw :size="12" />{{ t('恢复') }}</button>
      </p>
      <div v-for="x in changes" :key="x.id" class="ch"><em>{{ x.name }}</em> <s v-if="x.a">{{ x.a }}</s> <span>{{ x.b || t('空') }}</span>
        <button v-if="revertible(x.q, x.old, x.a)" class="back" :title="x.a ? t('改回「{name}」', { name: x.a }) : t('改回空白')" @click="undo(x.q!, x.old)"><Undo2 :size="12" />{{ t('改回') }}</button></div>
      <small>{{ formatStamp(act.created_at) }}</small>
    </div>
  </div>
</template>

<style scoped>
.a { display: flex; gap: 10px; padding: 9px 10px; color: var(--fg-2); font-size: 14px; } .ic { margin-top: 3px; color: var(--fg-3); flex: none; }
.body { flex: 1; min-width: 0; } p { margin: 0; } p b { color: var(--fg); font-weight: 550; }
.who { display: flex; align-items: center; gap: 6px; max-width: 100%; color: var(--fg); font-size: 15px; } .who b { font-weight: 600; } .who:hover b { text-decoration: underline; text-underline-offset: 3px; } .gone { text-decoration: line-through; color: var(--fg-3); }
.ch { margin-top: 3px; overflow-wrap: anywhere; } .ch em { font-style: normal; color: var(--fg-3); } .ch s { color: var(--fg-3); } .ch span { color: var(--fg); }
.back { display: inline-flex; align-items: center; gap: 3px; height: 22px; padding: 0 6px; margin-left: 2px; border-radius: var(--r-1); color: var(--accent-text); font-size: 13px; vertical-align: middle; } .back:hover { background: var(--accent-soft); }
small { display: block; margin-top: 2px; color: var(--fg-3); font-size: 12px; }
</style>
