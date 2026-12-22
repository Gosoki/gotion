<script setup lang="ts">
/** 选地点：输入后回车搜索；也可以直接粘贴坐标或地图网址，或者只留文字。 */
import { ExternalLink, LoaderCircle, MapPin, Search, Type, X } from '@lucide/vue'
import { computed, onBeforeUnmount, ref } from 'vue'
import { coordText, located, parseCoord, placeName, type Place } from '@/lib/geo'
import { t } from '@/lib/i18n'
import { mapLink, searchPlace } from '@/store/places'
import { session } from '@/store/session'
import { toastError } from '@/store/ui'

const p = defineProps<{ modelValue: Place | null | undefined; initial?: string }>()
const emit = defineEmits<{ 'update:modelValue': [v: Place | null]; done: [] }>()
const q = ref(p.initial ?? ''), hits = ref<Place[] | null>(null), busy = ref(false), at = ref(0)
let ctl: AbortController | undefined
onBeforeUnmount(() => ctl?.abort())
const coord = computed(() => parseCoord(q.value))
interface Row { icon: any; label: string; sub?: string; run: () => void }
const pick = (v: Place | null) => { emit('update:modelValue', v); emit('done') }
const rows = computed<Row[]>(() => {
  const s = q.value.trim(), out: Row[] = (hits.value ?? []).map((h) => ({ icon: MapPin, label: placeName(h), sub: h.address, run: () => pick(h) }))
  if (!s) return out
  if (coord.value) return [{ icon: MapPin, label: placeName(coord.value), sub: coordText(coord.value), run: () => pick(coord.value) }]
  if (session.map.search && !hits.value) out.push({ icon: Search, label: t('搜索「{q}」', { q: s }), run: search })
  out.push({ icon: Type, label: t('只记文字「{q}」', { q: s }), run: () => pick({ name: s }) })
  return out
})
async function search() {
  ctl?.abort()
  ctl = new AbortController()
  busy.value = true
  try { hits.value = await searchPlace(q.value.trim(), ctl.signal); at.value = 0 } catch (e) { if ((e as Error).name !== 'AbortError') toastError(e) } finally { busy.value = false }
}
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  const n = rows.value.length
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.value = n ? (at.value + (e.key === 'ArrowDown' ? 1 : -1) + n) % n : 0 } else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); if (busy.value) return; if (q.value.trim()) rows.value[at.value]?.run(); else emit('done') } else if (e.key === 'Tab') { e.preventDefault(); emit('done') }
}
</script>

<template>
  <div>
    <div v-if="modelValue" class="cur"><MapPin :size="16" /><div class="grow"><b class="ellipsis">{{ placeName(modelValue) }}</b><small>{{ located(modelValue) ? coordText(modelValue) : t('还没有坐标，搜索后选一个') }}</small></div><a v-if="located(modelValue)" class="icon-btn sm" :href="mapLink(modelValue)" target="_blank" rel="noopener noreferrer" :aria-label="t('在地图中打开')"><ExternalLink :size="14" /></a><button class="icon-btn sm" :aria-label="t('清除')" @click="pick(null)"><X :size="15" /></button></div>
    <div class="top"><LoaderCircle v-if="busy" :size="15" class="spin" /><Search v-else :size="15" class="dimmer" /><input v-model="q" autofocus :placeholder="session.map.search ? t('输入地名后回车，或粘贴坐标、地图网址') : t('粘贴坐标或地图网址')" @keydown="key" @input="hits = null; at = 0"></div>
    <div v-if="rows.length || hits" class="list scroll"><div v-if="hits && !hits.length" class="hint" style="padding: 6px 8px">{{ t('没有找到这个地方') }}</div><button v-for="(r, i) in rows" :key="i" class="o" :class="{ at: at === i }" @pointermove="at = i" @click="r.run()"><component :is="r.icon" :size="15" class="dimmer" /><span class="grow"><span class="ellipsis">{{ r.label }}</span><small v-if="r.sub">{{ r.sub }}</small></span></button></div>
  </div>
</template>

<style scoped>
.cur { display: flex; align-items: center; gap: 9px; padding: 9px 8px 9px 11px; border-bottom: 1px solid var(--line); } .cur > svg { color: var(--accent); flex: none; } .cur b { display: block; font-weight: 550; } .cur small { color: var(--fg-3); } .cur .grow { min-width: 0; }
.top { display: flex; align-items: center; gap: 8px; padding: 8px 11px; } .top input { flex: 1; min-width: 0; border: 0; background: none; height: 22px; outline: none; }
.list { padding: 5px; max-height: 300px; border-top: 1px solid var(--line); }
.o { display: flex; align-items: flex-start; gap: 9px; width: 100%; padding: 6px 8px; border-radius: var(--r-2); text-align: left; } .o > svg { margin-top: 3px; flex: none; } .o .grow { min-width: 0; } .o .ellipsis { display: block; } .o small { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; color: var(--fg-3); line-height: 1.4; }
.o.at { background: var(--bg-hover); }
.spin { animation: spin 1s linear infinite; }
</style>
