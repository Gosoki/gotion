<script setup lang="ts">
import { ChevronDown, ChevronRight, Plus } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { dragPages, draggedPages, endDrag } from '@/layout/drag'
import BatchBar from './BatchBar.vue'
import Card from './Card.vue'
import { useDb } from './ctx'
import type { Group } from './engine'
import GroupLabel from './GroupLabel.vue'
import { placeRows } from './place'
import { useRowPick } from './useRowPick'

defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config, more = ref<HTMLElement | null>(null), limit = ref(60)
const min = computed(() => ({ small: 172, medium: 236, large: 330 })[c.value.card_size ?? 'medium'])
const sections = computed<{ g?: Group; rows: typeof db.rows.value }[]>(() => (db.groups.value ? db.groups.value.map((g) => ({ g, rows: g.rows })) : [{ rows: db.rows.value }]))
const shut = computed(() => new Set((c.value.collapsed ?? []) as string[]))
const { picked, pick, clear } = useRowPick(() => sections.value.flatMap((s) => s.rows.map((r) => r.id)))
let io: IntersectionObserver
onMounted(() => { io = new IntersectionObserver((l) => { if (l.some((x) => x.isIntersecting) && limit.value < db.rows.value.length) limit.value += 60 }, { rootMargin: '600px' }); io.observe(more.value!) })
onBeforeUnmount(() => io.disconnect())
const at = ref('')
function drop(g: Group | undefined, rows: typeof db.rows.value, before?: string) { const ids = [...draggedPages.value]; at.value = ''; endDrag(); if (ids.length) { placeRows(db, ids, { groups: [g], list: rows, before }); clear() } }
const toggle = (g: Group) => db.set({ collapsed: shut.value.has(g.key) ? [...shut.value].filter((x) => x !== g.key) : [...shut.value, g.key] }, t('折叠分组'))
defineExpose({ insertRow: () => db.create({ open: true }) })
</script>

<template>
  <div class="gv" :class="{ inline: !db.full }">
    <section v-for="s in sections" :key="s.g?.key ?? ''">
      <div v-if="s.g" class="g"><button class="icon-btn sm" :aria-label="t('折叠')" @click="toggle(s.g)"><component :is="shut.has(s.g.key) ? ChevronRight : ChevronDown" :size="16" /></button><GroupLabel :group="s.g" /><span class="dimmer num">{{ s.rows.length }}</span></div>
      <div v-if="!s.g || !shut.has(s.g.key)" class="grid" :style="{ gridTemplateColumns: `repeat(auto-fill, minmax(min(${min}px, 100%), 1fr))` }">
        <Card v-for="r in s.rows.slice(0, limit)" :key="r.id" :row="r" cover :picked="picked.has(r.id)" :comments="comments[r.id]" :class="{ over: at === r.id, ghost: draggedPages.includes(r.id) }" :draggable="db.writable.value" @dragstart="dragPages(picked.has(r.id) ? [...picked] : [r.id], $event)" @dragover="draggedPages.length && ($event.preventDefault(), at = r.id)" @dragleave="at = ''" @drop.prevent="drop(s.g, s.rows, r.id)" @pick="pick(r.id, $event)" />
        <button v-if="db.writable.value" class="new" @click="db.create({ group: s.g, open: true })" @dragover="draggedPages.length && $event.preventDefault()" @drop.prevent="drop(s.g, s.rows)"><Plus :size="18" />{{ t('新建') }}</button>
      </div>
    </section>
    <div ref="more" />
    <BatchBar v-if="picked.size" :ids="[...picked]" @clear="clear" />
  </div>
</template>

<style scoped>
.gv { font: 14px/1.5 var(--font); padding: 8px 56px 60px; position: sticky; left: 0; width: 100cqi; }
.gv.inline { padding: 8px 2px 12px; position: static; width: auto; }
.g { display: flex; align-items: center; gap: 7px; height: 44px; }
.grid { display: grid; gap: 14px; align-items: stretch; }
.new { min-height: 92px; display: flex; align-items: center; justify-content: center; gap: 6px; border-radius: var(--r-3); border: 1.5px dashed var(--line-2); color: var(--fg-3); } .new:hover { background: var(--bg-hover); }
.over { box-shadow: -4px 0 0 -1px var(--accent) !important; } .ghost { opacity: .35; }
@media (max-width: 760px) { .gv { padding-inline: 16px; } .grid { gap: 10px; } }
</style>
