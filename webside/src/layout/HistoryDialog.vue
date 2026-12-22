<script setup lang="ts">
/** 历史版本与页面动态。 */
import { Archive, ArchiveRestore, Clock, FilePlus2, PencilLine, RotateCcw, SlidersHorizontal, Trash2, Type } from '@lucide/vue'
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { get, post } from '@/lib/api'
import { formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { propLabelOf } from '@/lib/activity'
import { dbState, member, rec } from '@/store/records'
import { toast, toastError } from '@/store/ui'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'

const Editor = defineAsyncComponent(() => import('@/editor/Editor.vue'))
const p = defineProps<{ id: string }>()
const emit = defineEmits<{ close: [] }>()
interface Version { id: string; title: string; icon?: string; created_by: string; created_at: number }
const tab = ref<'versions' | 'activity'>('versions'), list = ref<Version[] | null>(null), acts = ref<any[] | null>(null), cur = ref<Version | null>(null), state = ref<Uint8Array | null>(null), busy = ref(false)
/** 这个版本相对上一个更早的版本改了什么；最早的版本没有可比的 */
const marks = ref(localStorage.getItem('gotion:diff') !== '0'), base = ref<Uint8Array | null>(null), delta = ref<{ added: number; removed: number } | null>(null), older = computed(() => (cur.value && list.value ? list.value[list.value.indexOf(cur.value) + 1] : undefined))
watch(marks, (v) => localStorage.setItem('gotion:diff', v ? '1' : '0'))
const load = (v: Version) => get<Uint8Array>(`/pages/${p.id}/versions/${v.id}`, { raw: true })
onMounted(async () => { try { list.value = await get(`/pages/${p.id}/versions`); cur.value = list.value![0] ?? null } catch (e) { toastError(e) } })
watch(tab, async (v) => { if (v === 'activity' && !acts.value) acts.value = await get(`/pages/${p.id}/activity`).catch(() => []) })
watch([cur, marks], async ([v, m]) => {
  state.value = base.value = delta.value = null
  if (!v) return
  const o = m ? older.value : undefined
  try { const [s, b] = await Promise.all([load(v), o ? load(o) : null]); if (cur.value?.id === v.id && marks.value === m) { base.value = b; state.value = s } } catch (e) { toastError(e) }
})
async function restore() { busy.value = true; try { await post(`/pages/${p.id}/versions/${cur.value!.id}/restore`); toast(t('已还原到 {time} 的版本', { time: formatStamp(cur.value!.created_at) }), { kind: 'success' }); emit('close') } catch (e) { toastError(e) } finally { busy.value = false } }
const ICON: Record<string, any> = { created: FilePlus2, title: Type, props: SlidersHorizontal, content: PencilLine, trashed: Trash2, archived: Archive, unarchived: ArchiveRestore, restored: RotateCcw, version_restored: RotateCcw }
const db = computed(() => (rec.get(p.id)?.db_id ? dbState(rec.get(p.id)!.db_id!) : null))
const text = (a: any) => ({ created: t('创建了页面'), content: t('编辑了正文'), trashed: t('移到了回收站'), restored: t('恢复了页面'), archived: t('归档了页面'), unarchived: t('取消了归档'), title: t('把标题改为「{name}」', { name: a.data.title?.[1] || t('无标题') }), version_restored: t('还原到 {time} 的版本', { time: a.data.at ? formatStamp(a.data.at) : '' }), props: t('修改了属性') } as Record<string, string>)[a.type] ?? a.type
</script>

<template>
  <Dialog bare :title="t('历史版本')" width="min(1120px, 94vw)" height="88vh" @close="emit('close')">
    <div class="h">
      <div class="doc-side scroll"><template v-if="cur"><div class="ttl"><PageIcon v-if="cur.icon" :icon="cur.icon" :size="52" /><h1>{{ cur.title || t('无标题') }}</h1></div><Editor v-if="state" :id="id" :key="cur.id + (base ? '+' : '')" :state="state" :base="base ?? undefined" :editable="false" nested placeholder="" @diff="delta = $event" /><div v-else class="col"><div v-for="w in [90, 80, 60]" :key="w" class="skeleton" :style="{ width: w + '%', height: '15px' }" /></div></template><div v-else-if="list" class="empty" style="height: 100%"><Clock :size="34" :stroke-width="1.3" /><span>{{ t('还没有历史版本。编辑一段时间后会自动保存。') }}</span></div></div>
      <aside>
        <div class="tabs"><button :class="{ on: tab === 'versions' }" @click="tab = 'versions'">{{ t('历史版本') }}</button><button :class="{ on: tab === 'activity' }" @click="tab = 'activity'">{{ t('动态') }}</button></div>
        <div class="ls scroll">
          <template v-if="tab === 'versions'"><button v-for="(v, i) in list" :key="v.id" class="v" :class="{ on: cur?.id === v.id }" @click="cur = v"><b>{{ formatStamp(v.created_at) }}</b><small>{{ i === 0 ? t('最近保存') + ' · ' : '' }}{{ member(v.created_by)?.name ?? '—' }}</small></button></template>
          <template v-else><div v-for="a in acts" :key="a.id" class="a"><component :is="ICON[a.type] ?? PencilLine" :size="15" /><span class="grow"><b>{{ member(a.user_id)?.name ?? t('自动化') }}</b> {{ text(a) }}<span v-if="a.type === 'props' && db" class="ch"><span v-for="[k, x] in Object.entries(a.data as Record<string, any[]>)" :key="k"><em>{{ db.props.get(k)?.name ?? t('已删除的属性') }}</em> <s v-if="propLabelOf(db.props.get(k), x[0])">{{ propLabelOf(db.props.get(k), x[0]) }}</s> {{ propLabelOf(db.props.get(k), x[1]) || t('空') }}</span></span><small>{{ formatStamp(a.created_at) }}</small></span></div><div v-if="acts && !acts.length" class="empty">{{ t('还没有动态') }}</div></template>
        </div>
        <div v-if="tab === 'versions' && list?.length" class="df"><button role="switch" :aria-checked="marks" @click="marks = !marks"><i class="switch" :class="{ on: marks }" />{{ t('标出改动') }}</button><small v-if="marks">{{ !older ? t('这是最早的版本') : !delta ? '' : delta.added || delta.removed ? t('比上一版多 {a} 字、少 {b} 字', { a: delta.added, b: delta.removed }) : t('文字与上一版相同') }}</small></div>
        <footer><button class="btn" @click="emit('close')">{{ t('关闭') }}</button><button v-if="tab === 'versions'" class="btn primary grow" :disabled="!cur || busy" @click="restore">{{ t('还原这个版本') }}</button></footer>
      </aside>
    </div>
  </Dialog>
</template>

<style scoped>
.h { display: flex; height: 100%; min-height: 0; } .doc-side { flex: 1; min-width: 0; padding: 44px 60px; font-size: 16px; } .ttl { margin-bottom: 16px; } h1 { font-size: 34px; font-weight: 700; line-height: 1.25; letter-spacing: -.02em; margin-top: 6px; }
aside { width: 290px; flex: none; border-left: 1px solid var(--line); background: var(--bg-side); display: flex; flex-direction: column; } .tabs { display: flex; gap: 4px; padding: 12px 12px 8px; } .tabs button { height: 28px; padding: 0 10px; border-radius: var(--r-2); color: var(--fg-3); font-weight: 550; } .tabs .on { background: var(--bg-hover); color: var(--fg); }
.ls { flex: 1; min-height: 0; padding: 0 8px; } .v { display: block; width: 100%; padding: 8px 12px; border-radius: var(--r-2); } .v b { display: block; font-weight: 500; } small { display: block; color: var(--fg-3); font-size: 12px; } .v:hover { background: var(--bg-hover); } .v.on { background: var(--accent-soft); } .v.on b { color: var(--accent-text); }
.a { display: flex; gap: 10px; padding: 9px 10px; color: var(--fg-2); font-size: 13px; } .a b { color: var(--fg); font-weight: 550; } .a svg { margin-top: 2px; color: var(--fg-3); } .ch { display: grid; gap: 2px; margin: 4px 0; } .ch em { font-style: normal; color: var(--fg-3); } .ch s { color: var(--fg-3); }
.df { padding: 10px 14px 0; border-top: 1px solid var(--line); min-height: 58px; } .df button { display: flex; align-items: center; gap: 8px; } .df small { margin: 3px 0 0; } .df + footer { border-top: 0; }
footer { display: flex; gap: 8px; padding: 12px; border-top: 1px solid var(--line); }
@media (max-width: 760px) { .h { flex-direction: column; } aside { width: auto; height: 46%; border: 0; border-top: 1px solid var(--line); } .doc-side { padding: 22px 20px; } }
</style>
