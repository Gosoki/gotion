<script setup lang="ts">
/** 选择页面 / 数据库：输入即搜，本地结果优先。 */
import { computed, ref, shallowRef, watch } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { debounce, fuzzy } from '@/lib/util'
import { ancestors, rec, ws } from '@/store/records'
import type { Anchor } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import PageIcon from './PageIcon.vue'
import Popover from './Popover.vue'

const p = defineProps<{ anchor: Anchor; kind?: 'database' | 'page'; exclude?: string[]; placeholder?: string }>()
const emit = defineEmits<{ close: []; pick: [id: string] }>()
const q = ref(''), at = ref(0), remote = shallowRef<any[]>([])
const find = debounce(async (s: string) => { try { const r = await get(`/workspaces/${ws.info!.id}/search?title_only=true&limit=20&q=${encodeURIComponent(s)}${p.kind ? `&kind=${p.kind}` : ''}`); if (q.value.trim() === s) remote.value = r.results } catch { /* 离线 */ } }, 150)
watch(q, (v) => { at.value = 0; remote.value = []; if (v.trim()) find(v.trim()) })
const list = computed(() => {
  const s = q.value.trim(), out = [...rec.values()].filter((x) => !x.trashed_at && !x.is_template && (!p.kind || x.kind === p.kind) && !p.exclude?.includes(x.id) && (p.kind || !x.db_id || s)).map((x) => ({ x, s: s ? fuzzy(s, pageTitle(x)) : x.updated_at / 1e15 })).filter((o) => o.s >= 0).sort((a, b) => b.s - a.s).slice(0, 40).map((o) => o.x)
  const seen = new Set(out.map((x) => x.id))
  return [...out, ...remote.value.filter((x) => !seen.has(x.id))]
})
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.value = Math.max(0, Math.min(list.value.length - 1, at.value + (e.key === 'ArrowDown' ? 1 : -1))) } else if (e.key === 'Enter') { e.preventDefault(); const x = list.value[at.value]; if (x) emit('pick', x.id) }
}
</script>

<template>
  <Popover :anchor="anchor" :width="320" @close="emit('close')">
    <div class="f"><input v-model="q" class="input sm" autofocus :placeholder="placeholder ?? (kind === 'database' ? t('搜索数据库…') : t('搜索页面…'))" @keydown="key"></div>
    <div class="l scroll"><button v-for="(x, i) in list" :key="x.id" :class="{ at: at === i }" @pointermove="at = i" @click="emit('pick', x.id)"><PageIcon :icon="x.icon" :kind="x.kind" :size="17" /><span class="ellipsis">{{ pageTitle(x) }}</span><small class="ellipsis dimmer">{{ ancestors(x.id).map(pageTitle).join(' / ') }}</small></button><div v-if="!list.length" class="n">{{ t('没有找到') }}</div></div>
  </Popover>
</template>

<style scoped>
.f { padding: 8px; }
.l { padding: 0 5px 5px; max-height: 320px; }
button { display: flex; align-items: center; gap: 8px; width: 100%; height: 32px; padding: 0 8px; border-radius: var(--r-2); }
.at { background: var(--bg-hover); }
small { margin-left: auto; max-width: 42%; font-size: 12px; }
.n { padding: 16px; text-align: center; color: var(--fg-3); }
</style>
