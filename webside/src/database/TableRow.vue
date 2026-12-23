<script setup lang="ts">
/** 表格里的一行。选区只传给受影响的行，滚动和选择时其他行不重渲染。 */
import { Check, ChevronRight, GripVertical, MessageSquareText, PanelRight } from '@lucide/vue'
import { t } from '@/lib/i18n'
import type { Page, Prop } from '@/types'
import Cell from './Cell.vue'

export interface Col { p: Prop; w: number; left: number | null; last: boolean; wrap?: boolean }
defineProps<{ row: Page; k: string; n: number; cols: Col[]; gutter: number; depth: number; kids: number; open: boolean; sel?: [number, number] | null; act: number; corner: number; picked: boolean; wrap?: boolean; h: number; writable: boolean; drop: string; comments?: number; tree: boolean; tint?: { row?: string; cells: Record<string, string> } }>()
const bg = (c?: string) => (c ? { '--bg': `var(--b-${c})` } : undefined)
const emit = defineEmits<{ toggle: [p: Prop]; open: [e: MouseEvent]; expand: []; pick: [e: MouseEvent]; dragstart: [e: DragEvent] }>()
</script>

<template>
  <div class="tr" :class="{ picked, wrap, tinted: tint, ['d-' + drop]: drop }" :data-k="k" :data-n="n" :style="wrap ? { minHeight: h + 'px' } : { height: h + 'px' }" role="row">
    <div class="gut" :style="{ width: gutter + 'px' }"><span v-if="writable" class="grip" draggable="true" :title="t('拖动排序，点击打开菜单')" data-grip @dragstart="emit('dragstart', $event)"><GripVertical :size="14" /></span><button class="check" :class="{ on: picked }" role="checkbox" :aria-checked="picked" :aria-label="t('选择这一行')" @click.stop="emit('pick', $event)"><Check v-if="picked" :size="11" :stroke-width="3.2" /></button></div>
    <div v-for="(c, i) in cols" :key="c.p.id" class="td" role="gridcell" :data-c="c.p.id" :data-i="i" :class="{ gh: c.p.id === '+', fz: c.left !== null, last: c.last, in: sel && i >= sel[0] && i <= sel[1], act: act === i, ti: c.p.type === 'title', multi: h > 40 }" :style="[{ width: c.w + 'px', left: c.left === null ? undefined : c.left + 'px' }, bg(c.p.id === '+' ? undefined : tint?.cells[c.p.id] ?? tint?.row)]">
      <template v-if="c.p.type === 'title'">
        <span v-if="tree" class="tree" :style="{ paddingLeft: depth * 20 + 'px' }"><button class="tw" :class="{ open, off: !kids }" :aria-label="t('展开子项')" @click.stop="emit('expand')"><ChevronRight :size="14" /></button></span>
        <Cell :row="row" :prop="c.p" :wrap="c.wrap || h > 40" class="grow" /><span v-if="comments" class="cm"><MessageSquareText :size="13" />{{ comments }}</span>
        <button class="op" tabindex="-1" :aria-label="t('打开')" @click.stop="emit('open', $event)" @pointerdown.stop><PanelRight :size="13" /><span>{{ t('打开') }}</span></button>
      </template>
      <Cell v-else-if="c.p.id !== '+'" :row="row" :prop="c.p" :wrap="c.wrap || h > 40" :writable="writable" links @toggle="emit('toggle', c.p)" />
      <i v-if="corner === i && writable" class="fill" data-fill />
    </div>
  </div>
</template>

<style scoped>
.tr { display: flex; width: max-content; min-width: 100%; position: relative; }
.gut { position: sticky; left: 0; z-index: 3; flex: none; display: flex; align-items: center; justify-content: flex-end; gap: 3px; padding-right: 7px; background: var(--bg); }
.gut > * { opacity: 0; }
.tr:hover .gut > *, .picked .gut > .check { opacity: 1; }
.grip { display: grid; place-items: center; width: 18px; height: 22px; color: var(--fg-3); cursor: grab; border-radius: 4px; }
.grip:hover { background: var(--bg-hover); }
.gut .check { width: 15px; height: 15px; border-color: var(--fg-4); }
.td { flex: none; position: relative; display: flex; align-items: center; min-width: 0; padding: 0 9px; border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); overflow: hidden; cursor: default; font-size: 14px; }
.tr.wrap .td, .td.multi { align-items: flex-start; padding-block: 6px; }
.td > :deep(.c) { width: 100%; }
.td.fz { position: sticky; z-index: 2; background: var(--bg); }
.tinted .td { background: var(--bg); }
.td.last { border-right-color: var(--line-2); }
.td.ti { font-weight: 500; }
.td.in { background: linear-gradient(var(--select), var(--select)), var(--bg); }
.td.gh { border-color: transparent; background: none; } .td.gh:not(.act):hover::after { content: "+"; color: var(--fg-4); }
.td.act { box-shadow: inset 0 0 0 2px var(--accent); }
.picked .td, .picked .gut { background: linear-gradient(var(--accent-soft), var(--accent-soft)), var(--bg); }
.fill { position: absolute; right: -1px; bottom: -1px; width: 8px; height: 8px; background: var(--accent); border: 1.5px solid var(--bg); cursor: crosshair; touch-action: none; }
.op { position: absolute; right: 6px; top: 50%; translate: 0 -50%; display: flex; align-items: center; gap: 4px; height: 24px; padding: 0 7px; border-radius: var(--r-1); background: var(--bg-raise); box-shadow: var(--shadow-2); font-size: 12px; color: var(--fg-2); opacity: 0; pointer-events: none; }
.tr:hover .op { opacity: 1; pointer-events: auto; }
.op:hover { color: var(--fg); }
.tr.wrap .op, .multi .op { top: 17px; }
.cm { display: inline-flex; align-items: center; gap: 3px; margin-left: 6px; font-size: 12px; font-weight: 400; color: var(--fg-3); }
.tree { flex: none; display: flex; align-items: center; }
.tw { width: 20px; height: 20px; display: grid; place-items: center; border-radius: 4px; color: var(--fg-3); margin-left: -4px; }
.tw:hover { background: var(--bg-hover); } .tw.off { opacity: 0; } .tw svg { transition: rotate .12s; } .tw.open svg { rotate: 90deg; }
.tr:hover .tw.off { opacity: .45; }
.d-before::before, .d-after::after { content: ""; position: absolute; left: 0; right: 0; height: 3px; background: var(--accent); z-index: 5; border-radius: 2px; }
.d-before::before { top: -2px; } .d-after::after { bottom: -1px; }
.d-inside .td { background: var(--accent-soft); }
/* 触屏没有悬停：打开按钮常驻，只留图标 */
@media (hover: none) { .op, .tr.wrap .op, .multi .op { position: static; translate: none; flex: none; justify-content: center; width: 34px; height: 34px; margin: -6px -7px -6px 2px; padding: 0; background: none; box-shadow: none; color: var(--fg-3); opacity: 1; pointer-events: auto; } .op span { display: none; } .op svg { width: 16px; height: 16px; } .tw.off { opacity: .45; } .tw { position: relative; } .tw::after { content: ""; position: absolute; inset: -9px -7px; } }
@media (max-width: 760px) { .grip { display: none; } .gut > .check { opacity: .6; } }
@media print { .gut { visibility: hidden; } }
</style>
