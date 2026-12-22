<script setup lang="ts">
/** 看板：拖动卡片改状态与顺序、拖动列头换位、泳道、连续录入。 */
import { ChevronDown, ChevronRight, EyeOff, MoreHorizontal, Plus } from '@lucide/vue'
import { computed, nextTick, ref } from 'vue'
import { t } from '@/lib/i18n'
import { dragPages, draggedPages, endDrag } from '@/layout/drag'
import { trash } from '@/store/pageMenu'
import { isMobile, openMenu, type MenuItem } from '@/store/ui'
import BatchBar from './BatchBar.vue'
import Card from './Card.vue'
import { useDb } from './ctx'
import { calc, calcLabel, calcOptions, groupRows, showCalc, type Group } from './engine'
import GroupLabel from './GroupLabel.vue'
import { PROP_ICONS } from './icons'
import { placeRows } from './place'
import { useRowPick } from './useRowPick'

defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config
const W = computed(() => (isMobile.value ? 270 : { small: 222, medium: 268, large: 330 }[c.value.card_size ?? 'medium']))
const cols = computed(() => db.groups.value ?? [])
const lanes = computed<{ g?: Group; cols: Group[] }[]>(() => {
  const s = c.value.subgroup, p = s && db.d.props.get(s.prop)
  if (!p || p.deleted_at) return [{ cols: cols.value }]
  return groupRows(db.rows.value, p, s).filter((g) => g.rows.length).map((g) => { const have = new Set(g.rows.map((r) => r.id)); return { g, cols: cols.value.map((x) => ({ ...x, rows: x.rows.filter((r) => have.has(r.id)) })) } })
})
const limit = ref<Record<string, number>>({}), PAGE = 50
const order = computed(() => lanes.value.flatMap((l) => l.cols.flatMap((g) => g.rows.map((r) => r.id))))
const { picked, pick, clear } = useRowPick(() => order.value)

// ── 拖放 ─────────────────────────────────────────────────
const at = ref<{ lane: string; col: string; before?: string } | null>(null), fromCol = ref(''), colDrag = ref(''), colOver = ref('')
function start(id: string, g: Group, e: DragEvent) { fromCol.value = g.key; dragPages(picked.value.has(id) ? order.value.filter((x) => picked.value.has(x)) : [id], e) }
function over(e: DragEvent, lane: string, g: Group) {
  if (!draggedPages.value.length || !db.writable.value) return
  e.preventDefault()
  const cards = [...(e.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('[data-row]')].filter((x) => !draggedPages.value.includes(x.dataset.row!))
  const hit = cards.find((x) => { const r = x.getBoundingClientRect(); return e.clientY < r.top + r.height / 2 })
  at.value = { lane, col: g.key, before: hit?.dataset.row }
}
function drop(lane: Group | undefined, g: Group) { const ids = [...draggedPages.value], a = at.value; at.value = null; endDrag(); if (ids.length && a) { placeRows(db, ids, { groups: [g, lane], list: g.rows, before: a.before, from: fromCol.value }); clear() } }
function dropCol() { const l = cols.value.map((g) => g.key), i = l.indexOf(colDrag.value), j = l.indexOf(colOver.value); if (i >= 0 && j >= 0 && i !== j) { l.splice(i, 1); l.splice(j, 0, colDrag.value); db.set({ group: { ...c.value.group!, order: l } }, t('调整列顺序')) } colDrag.value = colOver.value = '' }

// ── 新建 ─────────────────────────────────────────────────
const composing = ref('')
function compose(k: string) { composing.value = k; void nextTick(() => document.querySelector<HTMLTextAreaElement>('.compose textarea')?.focus()) }
function submit(e: KeyboardEvent, lane: Group | undefined, g: Group, open = false) {
  if (e.isComposing) return
  e.preventDefault()
  const el = e.target as HTMLTextAreaElement, s = el.value.trim()
  if (!s && !open) { composing.value = ''; return }
  db.create({ title: s, group: g, subgroup: lane, open })
  el.value = ''
  if (open) composing.value = ''
}
function blur(e: FocusEvent, lane: Group | undefined, g: Group) { const s = (e.target as HTMLTextAreaElement).value.trim(); if (s) db.create({ title: s, group: g, subgroup: lane }); composing.value = '' }

const sumFn = computed(() => c.value.board_calc as { prop: string; fn: string } | undefined)
const sumOf = (g: Group) => { const s = sumFn.value, p = s && db.d.props.get(s.prop); return p ? showCalc(s.fn, calc(s.fn, g.rows, p), p) : String(g.rows.length) }
const colMenu = (e: MouseEvent, g: Group) => openMenu(e, [
  { title: t('列统计') }, { label: t('条目数'), checked: !sumFn.value, run: () => db.set({ board_calc: undefined }) },
  ...db.props.value.filter((p) => ['number', 'formula', 'rollup', 'checkbox', 'date'].includes(p.type)).map((p): MenuItem => ({ icon: PROP_ICONS[p.type], label: p.name, checked: sumFn.value?.prop === p.id, children: calcOptions(p).map((f) => ({ label: calcLabel(f), checked: sumFn.value?.prop === p.id && sumFn.value.fn === f, run: () => db.set({ board_calc: { prop: p.id, fn: f } }) })) })),
  { divider: true }, { icon: EyeOff, label: t('隐藏此列'), run: () => db.set({ group: { ...c.value.group!, hidden: [...(c.value.group!.hidden ?? []), g.key] } }) },
  ...(db.writable.value && g.rows.length ? [{ label: t('删除此列的 {n} 个条目', { n: g.rows.length }), danger: true, run: () => trash(g.rows.map((r) => r.id)) }] : []),
])
const hidden = computed(() => { const h = c.value.group?.hidden ?? [], p = c.value.group && db.d.props.get(c.value.group.prop); return p && h.length ? groupRows(db.rows.value, p, { ...c.value.group!, hidden: undefined }).filter((g) => h.includes(g.key)) : [] })
const unhide = (k: string) => db.set({ group: { ...c.value.group!, hidden: c.value.group!.hidden!.filter((x) => x !== k) } })
const shut = computed(() => new Set((c.value.lanes_shut ?? []) as string[])), toggle = (k: string) => db.set({ lanes_shut: shut.value.has(k) ? [...shut.value].filter((x) => x !== k) : [...shut.value, k] })
const tint = (g: Group) => (c.value.color_columns !== false && g.color ? `color-mix(in srgb, var(--b-${g.color}) 55%, transparent)` : 'var(--bg-soft)')
defineExpose({ insertRow: () => { const g = cols.value[0]; if (g) compose((lanes.value[0]?.g?.key ?? '') + '|' + g.key) } })
</script>

<template>
  <div class="bd" :class="{ inline: !db.full }">
    <div v-if="!cols.length" class="empty"><span>{{ t('在视图设置里选择一个分组属性，即可显示看板。') }}</span></div>
    <template v-else>
      <div class="heads"><div v-for="g in cols" :key="g.key" class="h" :class="{ over: colOver === g.key }" :style="{ width: W + 'px', background: tint(g) }" :draggable="db.structural.value" @dragstart="colDrag = g.key" @dragover="colDrag && (colOver = g.key, $event.preventDefault())" @drop.prevent="colDrag && dropCol()" @dragend="colDrag = colOver = ''"><GroupLabel :group="g" /><span class="n num">{{ sumOf(g) }}</span><span class="grow" /><button class="icon-btn sm" :aria-label="t('更多')" @click="colMenu($event, g)"><MoreHorizontal :size="15" /></button><button v-if="db.writable.value" class="icon-btn sm" :aria-label="t('新建')" @click="compose((lanes[0]?.g?.key ?? '') + '|' + g.key)"><Plus :size="16" /></button></div>
        <div v-if="hidden.length" class="hid"><button v-for="g in hidden" :key="g.key" class="btn sm ghost" :title="t('重新显示')" @click="unhide(g.key)"><GroupLabel :group="g" /><span class="dimmer num">{{ g.rows.length }}</span></button></div>
      </div>
      <section v-for="l in lanes" :key="l.g?.key ?? ''">
        <button v-if="l.g" class="lane" @click="toggle(l.g.key)"><component :is="shut.has(l.g.key) ? ChevronRight : ChevronDown" :size="16" class="dimmer" /><GroupLabel :group="l.g" /><span class="dimmer num">{{ l.g.rows.length }}</span></button>
        <div v-if="!l.g || !shut.has(l.g.key)" class="cols">
          <div v-for="g in l.cols" :key="g.key" class="c" :class="{ on: at?.lane === (l.g?.key ?? '') && at.col === g.key }" :style="{ width: W + 'px', background: tint(g) }" @dragover="over($event, l.g?.key ?? '', g)" @dragleave.self="at = null" @drop.prevent="drop(l.g, g)">
            <template v-for="r in g.rows.slice(0, limit[g.key] ?? PAGE)" :key="r.id"><i v-if="at?.before === r.id && at.col === g.key && at.lane === (l.g?.key ?? '')" class="line" /><Card :row="r" cover :picked="picked.has(r.id)" :comments="comments[r.id]" :class="{ lifted: draggedPages.includes(r.id) }" :draggable="db.writable.value" @dragstart.stop="start(r.id, g, $event)" @pick="pick(r.id, $event)" /></template>
            <i v-if="at?.col === g.key && at.lane === (l.g?.key ?? '') && !at.before" class="line" />
            <button v-if="g.rows.length > (limit[g.key] ?? PAGE)" class="more" @click="limit[g.key] = (limit[g.key] ?? PAGE) + 100">{{ t('还有 {n} 项，继续加载', { n: g.rows.length - (limit[g.key] ?? PAGE) }) }}</button>
            <div v-if="composing === (l.g?.key ?? '') + '|' + g.key" class="compose"><textarea rows="2" :placeholder="t('输入标题，回车连续新建')" @keydown.enter.exact="submit($event, l.g, g)" @keydown.meta.enter="submit($event, l.g, g, true)" @keydown.ctrl.enter="submit($event, l.g, g, true)" @keydown.esc.stop="($event.target as HTMLTextAreaElement).value = ''; composing = ''" @blur="blur($event, l.g, g)" /></div>
            <button v-else-if="db.writable.value" class="new" @click="compose((l.g?.key ?? '') + '|' + g.key)"><Plus :size="15" />{{ t('新建') }}</button>
          </div>
        </div>
      </section>
    </template>
    <BatchBar v-if="picked.size" :ids="[...picked]" @clear="clear" />
  </div>
</template>

<style scoped>
.bd { font: 14px/1.5 var(--font); padding: 6px 56px 60px; width: max-content; min-width: 100%; }
.bd.inline { padding: 6px 2px 14px; width: auto; min-width: 0; overflow-x: auto; }
.heads, .cols { display: flex; gap: 12px; align-items: flex-start; }
.heads { position: sticky; top: 0; z-index: 5; background: var(--bg); padding-bottom: 0; }
.inline .heads { position: static; width: max-content; }
.h { display: flex; align-items: center; gap: 7px; height: 40px; padding: 4px 6px 0 11px; border-radius: var(--r-3) var(--r-3) 0 0; flex: none; }
.h[draggable=true] { cursor: grab; }
.h .icon-btn { opacity: 0; } .h:hover .icon-btn { opacity: 1; }
.n { color: var(--fg-3); font-size: 13px; white-space: nowrap; }
.over { box-shadow: inset 3px 0 0 var(--accent); }
.hid { display: flex; flex-direction: column; align-items: flex-start; padding-top: 6px; opacity: .75; }
.c { flex: none; display: flex; flex-direction: column; gap: 8px; padding: 4px 8px 8px; border-radius: 0 0 var(--r-3) var(--r-3); min-height: 90px; transition: box-shadow .12s; }
section + section .c { border-radius: var(--r-3); padding-top: 8px; }
.c.on { box-shadow: inset 0 0 0 1.5px var(--accent-soft); }
.line { height: 3px; border-radius: 2px; background: var(--accent); margin: -3px 0; }
.lifted { opacity: .35; }
.lane { position: sticky; left: 56px; display: flex; align-items: center; gap: 7px; height: 38px; margin-top: 8px; }
.inline .lane { left: 0; }
.new, .more { display: flex; align-items: center; gap: 6px; height: 32px; padding: 0 8px; border-radius: var(--r-2); color: var(--fg-3); }
.new:hover, .more:hover { background: var(--bg-hover); color: var(--fg-2); }
.compose { background: var(--bg-raise); border-radius: var(--r-3); box-shadow: 0 0 0 2px var(--accent); padding: 8px 10px; }
.compose textarea { width: 100%; border: 0; background: none; resize: none; outline: none; font-weight: 550; display: block; }
@media (max-width: 760px) { .bd { padding-inline: 16px; } .lane { left: 16px; } .h .icon-btn { opacity: 1; } }
</style>
