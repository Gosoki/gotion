<script setup lang="ts">
/** 页面内容速览：搜索结果与链接悬停共用。只取一次快照，不建立实时连接。 */
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { get } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { coverStyle } from '@/page/covers'
import { thumb } from '@/store/files'
import { ancestors, member } from '@/store/records'
import { page, pageTitle } from '@/store/workspace'
import PageIcon from './PageIcon.vue'

const Editor = defineAsyncComponent(() => import('@/editor/Editor.vue'))
const p = defineProps<{ id: string }>()
const rec = computed(() => page(p.id)), state = ref<Uint8Array | null>(null), rows = ref<any[] | null>(null)
watch(() => p.id, async (id) => {
  state.value = null; rows.value = null
  try {
    if (page(id)?.kind === 'database') { const r = await get(`/databases/${id}`); if (p.id === id) rows.value = r.rows.slice(0, 7) }
    else { const s = await get<Uint8Array>(`/docs/${id}`, { raw: true }); if (p.id === id) state.value = s }
  } catch { /* 离线或刚被删除：只显示标题 */ }
}, { immediate: true })
</script>

<template>
  <div v-if="rec" class="pv">
    <div v-if="rec.cover" class="cv" :style="coverStyle(/^[gp]:/.test(rec.cover) ? rec.cover : thumb(rec.cover, 420), rec.settings?.cover_pos)" />
    <div class="in">
      <small class="ellipsis">{{ ancestors(id).map(pageTitle).join(' / ') }}</small>
      <h4><PageIcon v-if="rec.icon" :icon="rec.icon" :size="19" />{{ pageTitle(rec) }}</h4>
      <small>{{ t('{name} 编辑于 {time}', { name: member(rec.updated_by)?.name ?? '—', time: ago(rec.updated_at) }) }}</small>
      <div v-if="rows" class="rows"><span v-for="r in rows" :key="r.id" class="ellipsis"><PageIcon :icon="r.icon" :size="15" />{{ pageTitle(r) }}</span></div>
      <div v-else-if="state" class="doc-in"><Editor :id="id" :key="id" :state="state" :editable="false" nested placeholder="" /></div>
    </div>
  </div>
  <div v-else-if="rec === null" class="empty">{{ t('内容不存在或没有访问权限') }}</div>
</template>

<style scoped>
.pv { overflow: hidden; } .cv { height: 84px; } .in { padding: 14px 18px; display: grid; gap: 3px; }
h4 { font-size: 17px; font-weight: 650; line-height: 1.35; display: flex; align-items: center; gap: 7px; } small { color: var(--fg-3); font-size: 12px; }
.doc-in { font-size: 13.5px; pointer-events: none; margin-top: 8px; } .rows { display: grid; gap: 5px; margin-top: 10px; } .rows span { display: flex; align-items: center; gap: 7px; }
</style>
