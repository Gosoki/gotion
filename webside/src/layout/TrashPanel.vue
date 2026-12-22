<script setup lang="ts">
import { Archive, ArchiveRestore, RotateCcw, Search, Trash2 } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { get } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { debounce } from '@/lib/util'
import { openPage } from '@/store/nav'
import { ancestors, member, putPage, rec, ws } from '@/store/records'
import { archive } from '@/store/pageMenu'
import { commit } from '@/store/tx'
import { confirmBox, isMobile, panels, toastError } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import SidePanel from './SidePanel.vue'

const emit = defineEmits<{ close: [] }>()
const q = ref(''), list = ref<Page[] | null>(null), tab = computed({ get: () => (panels.trash === 'archive' ? 'archive' : 'trash'), set: (v) => { panels.trash = v === 'archive' ? v : true } })
const load = async () => { try { list.value = await get(`/workspaces/${ws.info!.id}/${tab.value}?q=${encodeURIComponent(q.value)}`) } catch (e) { toastError(e) } }
onMounted(load)
watch(q, debounce(load, 180))
watch(tab, () => { list.value = null; void load() })
const drop = (ids: string[]) => { list.value = list.value!.filter((x) => !ids.includes(x.id)) }
const restore = async (p: Page) => { if (!rec.has(p.id)) putPage(p); drop([p.id]); await commit({ op: 'page.restore', id: p.id }, { label: t('恢复页面') }); openPage(p.id) }
const unarchive = (p: Page) => { if (!rec.has(p.id)) putPage(p); drop([p.id]); archive([p.id], false) }
async function purge(l: Page[]) {
  if (!(await confirmBox({ title: l.length > 1 ? t('永久删除这 {n} 个页面？', { n: l.length }) : t('永久删除「{name}」？', { name: pageTitle(l[0]) }), text: t('页面和其中的子页面将无法恢复。'), ok: t('永久删除'), danger: true }))) return
  drop(l.map((x) => x.id))
  await commit(l.map((x) => ({ op: 'page.purge', id: x.id })), { undo: false })
}
const where = (p: Page) => (p.db_id ? pageTitle(rec.get(p.db_id)) : ancestors(p.id).map(pageTitle).join(' / '))
</script>

<template>
  <SidePanel name="trash" :title="tab === 'trash' ? t('回收站') : t('归档')" @close="emit('close')">
    <template #tools><button v-if="tab === 'trash' && list?.length" class="btn sm ghost danger" @click="purge(list.filter((x) => can(x.id, 'full')))">{{ q ? t('删除搜到的') : t('清空') }}</button></template>
    <div class="tabs" role="tablist"><button v-for="x in (['trash', 'archive'] as const)" :key="x" role="tab" :aria-selected="tab === x" :class="{ on: tab === x }" @click="tab = x">{{ x === 'trash' ? t('回收站') : t('归档') }}</button></div>
    <label class="f"><Search :size="15" /><input v-model="q" :placeholder="tab === 'trash' ? t('搜索已删除的页面') : t('搜索已归档的页面')" autofocus></label>
    <div class="ls scroll">
      <div v-for="p in list" :key="p.id" class="i"><button class="grow m" @click="openPage(p.id); isMobile && emit('close')"><PageIcon :icon="p.icon" :kind="p.kind" :size="19" /><span class="grow"><b class="ellipsis">{{ pageTitle(p) }}</b><small class="ellipsis">{{ [where(p), tab === 'archive' ? t('归档于 {time}', { time: ago(p.archived_at!) }) : t('{name} 删除于 {time}', { name: member(p.trashed_by)?.name ?? '—', time: ago(p.trashed_at!) })].filter(Boolean).join(' · ') }}</small></span></button><button v-if="tab === 'archive'" v-tip="t('取消归档')" class="icon-btn" @click="unarchive(p)"><ArchiveRestore :size="16" /></button><template v-else><button v-tip="t('恢复')" class="icon-btn" @click="restore(p)"><RotateCcw :size="16" /></button><button v-tip="t('永久删除')" class="icon-btn" @click="purge([p])"><Trash2 :size="16" /></button></template></div>
      <div v-if="list && !list.length" class="empty" style="padding-top: 90px"><component :is="tab === 'trash' ? Trash2 : Archive" :size="34" :stroke-width="1.3" /><span>{{ q ? t('没有找到') : tab === 'trash' ? t('回收站是空的') : t('还没有归档的页面') }}</span></div>
    </div>
  </SidePanel>
</template>

<style scoped>
.tabs { display: flex; gap: 2px; margin: 0 14px 10px; padding: 3px; border-radius: var(--r-2); background: var(--bg-hover); } .tabs button { flex: 1; text-align: center; height: 26px; border-radius: var(--r-1); color: var(--fg-2); font-weight: 500; } .tabs .on { background: var(--bg); color: var(--fg); box-shadow: var(--shadow-1); }
.f { display: flex; align-items: center; gap: 8px; margin: 2px 14px 8px; height: 34px; padding: 0 11px; background: var(--bg-hover); border-radius: var(--r-2); color: var(--fg-3); } .f input { flex: 1; border: 0; background: none; color: var(--fg); min-width: 0; }
.ls { flex: 1; min-height: 0; padding: 0 8px 20px; } .i { display: flex; align-items: center; border-radius: var(--r-2); padding-right: 6px; } .i:hover { background: var(--bg-hover); } .m { display: flex; align-items: center; gap: 11px; padding: 7px 10px; } b { display: block; font-weight: 500; } small { display: block; color: var(--fg-3); font-size: 12px; }
.i .icon-btn { opacity: 0; } .i:hover .icon-btn, .icon-btn:focus-visible { opacity: 1; } @media (max-width: 760px) { .i .icon-btn { opacity: 1; } }
</style>
