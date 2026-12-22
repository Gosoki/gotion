<script setup lang="ts">
import { ChevronDown, ChevronRight, FileText, Plus } from '@lucide/vue'
import { computed, inject, nextTick, ref, type Ref } from 'vue'
import { t } from '@/lib/i18n'
import { dragPages, draggedPages, endDrag } from '@/layout/drag'
import { isMobile, openMenu } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import BatchBar from './BatchBar.vue'
import Cell from './Cell.vue'
import { useDb } from './ctx'
import { safeValue, type Group } from './engine'
import { isEmpty } from './formula/run'
import GroupLabel from './GroupLabel.vue'
import { placeRows } from './place'
import { rowMenu } from './rowMenu'
import { useRowPick } from './useRowPick'
import { setValue } from './values'
import { useVirtual } from './virtual'

const p = defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config, el = ref<HTMLElement | null>(null), scroller = inject<Ref<HTMLElement | null>>('scroller', ref(null))
const shut = computed(() => new Set((c.value.collapsed ?? []) as string[]))
interface Item { k: 'group' | 'row' | 'new'; key: string; g?: Group; row?: Page }
const items = computed<Item[]>(() => {
  const o: Item[] = [], w = db.writable.value
  if (db.groups.value) for (const g of db.groups.value) { o.push({ k: 'group', key: 'g' + g.key, g }); if (!shut.value.has(g.key)) { for (const row of g.rows) o.push({ k: 'row', key: g.key + row.id, row, g }); if (w) o.push({ k: 'new', key: 'n' + g.key, g }) } }
  else { for (const row of db.rows.value) o.push({ k: 'row', key: row.id, row }); if (w) o.push({ k: 'new', key: 'new' }) }
  return o
})
const v = useVirtual({ count: () => items.value.length, key: (i) => items.value[i]!.key, size: (i) => (items.value[i]!.k === 'group' ? 44 : 34), el, scroller: () => scroller.value })
const shown = computed(() => db.shown.value.filter((x) => x.type !== 'title').slice(0, isMobile.value ? 2 : 12))
const { picked, pick, clear } = useRowPick(() => items.value.filter((x) => x.row).map((x) => x.row!.id))
const toggle = (g: Group) => db.set({ collapsed: shut.value.has(g.key) ? [...shut.value].filter((x) => x !== g.key) : [...shut.value, g.key] }, t('折叠分组'))
function click(x: Item, e: MouseEvent) { if (e.shiftKey || picked.value.size) pick(x.row!.id, e); else db.open(x.row!.id, e) }
const over = ref<{ key: string; after: boolean } | null>(null)
function dragOver(e: DragEvent, x: Item) { if (!draggedPages.value.length || !db.writable.value) return; e.preventDefault(); const r = (e.currentTarget as Element).getBoundingClientRect(); over.value = { key: x.key, after: x.k !== 'row' || e.clientY > r.top + r.height / 2 } }
function drop(x: Item) { const ids = [...draggedPages.value], a = over.value; over.value = null; endDrag(); if (!ids.length || !a) return; const list = x.g?.rows ?? db.rows.value, i = x.row ? list.findIndex((r) => r.id === x.row!.id) : -1; placeRows(db, ids, { groups: [x.g], list, before: x.row ? (a.after ? list.slice(i + 1).find((r) => !ids.includes(r.id))?.id : x.row.id) : undefined }); clear() }
function insert(g?: Group) { db.create({ group: g, open: true }) }
function key(e: KeyboardEvent, x: Item) {
  if (e.key === 'Enter') db.open(x.row!.id, e)
  else if (e.key === ' ') { e.preventDefault(); db.open(x.row!.id, undefined, 'side') } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const i = items.value.indexOf(x), d = e.key === 'ArrowDown' ? 1 : -1; let j = i + d; while (items.value[j] && items.value[j]!.k !== 'row') j += d; if (items.value[j]) { v.reveal(j, 10, 10); void nextTick(() => el.value?.querySelector<HTMLElement>(`[data-key="${CSS.escape(items.value[j]!.key)}"]`)?.focus()) } }
}
defineExpose({ insertRow: () => insert() })
</script>

<template>
  <div class="lv" :class="{ inline: !db.full }">
    <div ref="el" :style="{ height: v.total.value + 'px' }">
      <div :style="{ height: v.offsets.value[v.range.value[0]] + 'px' }" />
      <template v-for="x in items.slice(v.range.value[0], v.range.value[1])" :key="x.key">
        <div v-if="x.k === 'group'" class="g" @dragover="dragOver($event, x)" @drop.prevent="drop(x)"><button class="icon-btn sm" :aria-label="t('折叠')" @click="toggle(x.g!)"><component :is="shut.has(x.g!.key) ? ChevronRight : ChevronDown" :size="16" /></button><GroupLabel :group="x.g!" /><span class="dimmer num">{{ x.g!.rows.length }}</span></div>
        <button v-else-if="x.k === 'new'" class="r new" @click="insert(x.g)" @dragover="dragOver($event, x)" @drop.prevent="drop(x)"><Plus :size="15" />{{ t('新建') }}</button>
        <div v-else class="r" :class="{ picked: picked.has(x.row!.id), before: over?.key === x.key && !over.after, after: over?.key === x.key && over.after }" :style="db.tint(x.row!)?.row ? { background: `var(--b-${db.tint(x.row!)!.row})` } : undefined" :data-key="x.key" tabindex="0" :draggable="db.writable.value" @click="click(x, $event)" @keydown.self="key($event, x)" @contextmenu="openMenu($event, () => rowMenu(db, x.row!, { group: x.g }), { width: 236 })" @dragstart="dragPages(picked.has(x.row!.id) ? [...picked] : [x.row!.id], $event)" @dragover="dragOver($event, x)" @dragleave="over = null" @drop.prevent="drop(x)">
          <PageIcon v-if="x.row!.icon" :icon="x.row!.icon" :size="17" /><FileText v-else :size="16" class="dimmer" /><span class="tt ellipsis">{{ pageTitle(x.row) }}</span><small v-if="p.comments[x.row!.id]" class="dimmer">💬 {{ p.comments[x.row!.id] }}</small><span class="grow" />
          <template v-for="q in shown" :key="q.id"><span v-if="q.type === 'checkbox' || !isEmpty(safeValue(x.row!, q))" class="pr"><Cell :row="x.row!" :prop="q" :writable="db.writable.value" links @toggle="setValue(x.row!.id, q, !x.row!.props?.[q.id])" /></span></template>
        </div>
      </template>
    </div>
    <BatchBar v-if="picked.size" :ids="[...picked]" @clear="clear" />
  </div>
</template>

<style scoped>
.lv { font: 14px/1.5 var(--font); padding: 4px 48px 40px; position: sticky; left: 0; width: 100cqi; }
.lv.inline { padding: 4px 0 8px; position: static; width: auto; }
.g { display: flex; align-items: center; gap: 7px; height: 44px; padding-top: 8px; }
.r { display: flex; align-items: center; gap: 9px; width: 100%; height: 34px; padding: 0 9px; border-radius: var(--r-2); cursor: pointer; position: relative; user-select: none; }
.r:hover { background: var(--bg-hover); }
.r:focus-visible { outline-offset: -2px; }
.tt { font-weight: 500; }
.new { color: var(--fg-3); }
.pr { max-width: 190px; font-size: 13px; color: var(--fg-2); flex: none; }
.picked { background: var(--accent-soft); }
.before::before, .after::before { content: ""; position: absolute; left: 0; right: 0; height: 3px; border-radius: 2px; background: var(--accent); top: -2px; } .after::before { top: auto; bottom: -1px; }
@media (max-width: 760px) { .lv { padding-inline: 10px; } .r { height: 40px; } }
</style>
