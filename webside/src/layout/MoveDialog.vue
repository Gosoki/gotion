<script setup lang="ts">
/** 移动到…：可移到任意页面、数据库、团队空间或私人区；支持批量。 */
import { Lock, Search, Users } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { posBetween } from '@/lib/ids'
import { fuzzy } from '@/lib/util'
import { ancestors, dbRows, dbState, isInside, kids, rec, ws } from '@/store/records'
import { commit, undo } from '@/store/tx'
import { toast } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'

const p = defineProps<{ ids: string[] }>()
const emit = defineEmits<{ close: [] }>()
const q = ref(''), at = ref(0)
interface Target { key: string; name: string; sub: string; icon?: string; kind?: string; place: Record<string, string | null | undefined> }
const list = computed<Target[]>(() => {
  const s = q.value.trim(), score = (n: string) => (s ? fuzzy(s, n) : 1)
  const roots = [...ws.teamspaces.filter((x) => x.joined).map((x) => ({ key: 'ts:' + x.id, name: x.name, sub: t('团队空间'), icon: x.icon ?? undefined, kind: 'ts', place: { parent_id: null, teamspace_id: x.id } })), { key: 'me', name: t('私人'), sub: t('只有你能看到'), kind: 'me', place: { parent_id: null, teamspace_id: null } }]
  const pages = [...rec.values()].filter((x) => !x.trashed_at && !x.db_id && !x.is_template && can(x.id, 'edit') && !p.ids.some((i) => isInside(x.id, i)))
    .sort((a, b) => b.updated_at - a.updated_at).map((x) => ({ key: x.id, name: pageTitle(x), sub: ancestors(x.id).map(pageTitle).join(' / '), icon: x.icon, kind: x.kind as string, place: x.kind === 'database' ? { db_id: x.id } : { parent_id: x.id } }))
  return [...roots, ...pages].map((x) => ({ x, s: score(x.name) })).filter((o) => o.s >= (s ? 0 : 1)).sort((a, b) => (s ? b.s - a.s : 0)).slice(0, 60).map((o) => o.x)
})
function go(x?: Target) {
  if (!x) return
  let last = 'db_id' in x.place ? dbRows(dbState(x.key)).map((r) => r.position).sort().at(-1) : kids(x.key).at(-1)?.position
  void commit(p.ids.map((id) => ({ op: 'page.move', id, ...x.place, position: (last = posBetween(last, null)) })), { label: t('移动') })
  toast(t('已移动到「{name}」', { name: x.name }), { action: { label: t('撤销'), run: undo } })
  emit('close')
}
function key(e: KeyboardEvent) { if (e.isComposing) return; const n = list.value.length; if (e.key === 'ArrowDown') at.value = (at.value + 1) % n; else if (e.key === 'ArrowUp') at.value = (at.value - 1 + n) % n; else if (e.key === 'Enter') go(list.value[at.value]); else return; e.preventDefault() }
</script>

<template>
  <Dialog bare :width="520" :title="t('移动到…')" @close="emit('close')">
    <label class="f"><Search :size="17" /><input v-model="q" autofocus :placeholder="ids.length > 1 ? t('把 {n} 个页面移动到…', { n: ids.length }) : t('把「{name}」移动到…', { name: pageTitle(rec.get(ids[0]!)) })" @keydown="key" @input="at = 0"></label>
    <div class="ls scroll"><button v-for="(x, i) in list" :key="x.key" :class="{ on: at === i }" @pointermove="at = i" @click="go(x)"><Users v-if="x.kind === 'ts' && !x.icon" :size="17" class="dimmer" /><Lock v-else-if="x.kind === 'me'" :size="17" class="dimmer" /><PageIcon v-else :icon="x.icon" :kind="x.kind as any" :size="18" /><span class="ellipsis">{{ x.name }}</span><small class="ellipsis">{{ x.sub }}</small></button><div v-if="!list.length" class="empty">{{ t('没有找到') }}</div></div>
  </Dialog>
</template>

<style scoped>
.f { display: flex; align-items: center; gap: 11px; height: 52px; padding: 0 18px; border-bottom: 1px solid var(--line); color: var(--fg-3); } .f input { flex: 1; min-width: 0; border: 0; background: none; font-size: 16px; color: var(--fg); }
.ls { padding: 6px 8px 10px; height: 400px; } button { display: flex; align-items: center; gap: 10px; width: 100%; height: 36px; padding: 0 10px; border-radius: var(--r-2); } .on { background: var(--bg-hover); } small { margin-left: auto; color: var(--fg-3); max-width: 45%; }
</style>
