<script setup lang="ts">
import { ChevronRight, ListTree, MoreHorizontal } from '@lucide/vue'
import { computed, nextTick, ref, watchEffect } from 'vue'
import { t } from '@/lib/i18n'
import { mod } from '@/lib/util'
import { coverStyle } from '@/page/covers'
import { excerpt, needExcerpt } from '@/store/excerpts'
import { thumb } from '@/store/files'
import { rec } from '@/store/records'
import { commit } from '@/store/tx'
import { openMenu } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import Cell from './Cell.vue'
import { useDb } from './ctx'
import { isDone, safeValue } from './engine'
import { isEmpty } from './formula/run'
import { rowMenu } from './rowMenu'
import { setValue } from './values'

const p = defineProps<{ row: Page; cover?: boolean; picked?: boolean; comments?: number }>()
const emit = defineEmits<{ pick: [e: MouseEvent] }>()
const db = useDb(), renaming = ref(false), box = ref<HTMLElement | null>(null)
const shown = computed(() => db.shown.value.filter((x) => x.type !== 'title' && (x.type === 'checkbox' || x.type === 'button' || (x.type === 'status' && p.row.props?.[x.id]) || (x.type !== 'status' && !isEmpty(safeValue(p.row, x))))))
const tint = computed(() => db.tint(p.row)), bg = (c?: string) => (c ? { '--bg-raise': `var(--b-${c})` } : undefined)
const status = computed(() => db.props.value.find((x) => x.type === 'status')), done = computed(() => isDone(p.row, status.value))
/** 子项：卡片上写完成了几个，点开就地列出 */
const kids = computed(() => { const s = db.page.value?.settings?.subitems; return s && db.config.value.sub_show !== 'flat' ? ((p.row.props?.[s.child] ?? []) as string[]).map((i) => rec.get(i)).filter((r): r is Page => !!r && !r.trashed_at && !r.archived_at) : [] }), open = ref(false)
const image = computed<string | null>(() => {
  const c = db.config.value.card_cover
  if (!c || !p.cover || c === 'content') return null
  if (c === 'cover') return p.row.cover ?? null
  const f = ((p.row.props?.[c] ?? []) as { url: string; mime?: string }[]).find((x) => x.mime?.startsWith('image/') || /\.(png|jpe?g|gif|webp|avif|svg)(\?|$)/i.test(x.url))
  return f?.url ?? null
})
/** 卡片预览选了「页面内容」：显示正文开头，空白页不占地方 */
const body = computed(() => (p.cover && db.config.value.card_cover === 'content' ? excerpt(p.row.id) : ''))
watchEffect(() => { if (p.cover && db.config.value.card_cover === 'content') needExcerpt(p.row) })
function click(e: MouseEvent) { if (renaming.value) return; if ((e.shiftKey || (mod(e) && p.picked)) || p.picked) { emit('pick', e); return } db.open(p.row.id, e) }
function rename() { renaming.value = true; void nextTick(() => { const el = box.value?.querySelector<HTMLElement>('.ed'); if (el) { el.focus(); getSelection()?.selectAllChildren(el); getSelection()?.collapseToEnd() } }) }
function finish(e: Event) { if (!renaming.value) return; renaming.value = false; const s = (e.target as HTMLElement).innerText.replace(/\n/g, ' ').trim(); if (s !== p.row.title) void commit({ op: 'page.update', id: p.row.id, set: { title: s } }, { label: t('重命名') }) }
const menu = (e: MouseEvent) => openMenu(e, () => [...(db.writable.value ? [{ label: t('重命名'), run: rename }] : []), ...rowMenu(db, p.row).filter((x) => x.label !== t('重命名'))], { width: 236 })
defineExpose({ rename })
</script>

<template>
  <div ref="box" class="card" :class="{ picked }" :style="bg(tint?.row)" :data-row="row.id" tabindex="0" @click="click" @keydown.enter.self="db.open(row.id)" @keydown.space.self.prevent="db.open(row.id, undefined, 'side')" @keydown.f2.self="rename" @contextmenu="menu">
    <div v-if="body" class="cb">{{ body }}</div>
    <div v-else-if="cover && db.config.value.card_cover && db.config.value.card_cover !== 'content'" class="cv" :class="{ none: !image }" :style="image ? { ...coverStyle(/^[gp]:/.test(image) ? image : thumb(image, 420), row.settings?.cover_pos), ...(db.config.value.cover_fit === 'contain' ? { backgroundSize: 'contain', backgroundRepeat: 'no-repeat' } : {}) } : undefined"><PageIcon v-if="!image && row.icon" :icon="row.icon" :size="34" /></div>
    <div class="in">
      <div class="tt" :class="{ done }"><PageIcon v-if="row.icon" :icon="row.icon" :size="17" /><span v-if="renaming" class="ed" contenteditable="plaintext-only" @blur="finish" @keydown.enter.prevent="($event.target as HTMLElement).blur()" @keydown.esc.stop="renaming = false" @click.stop>{{ row.title }}</span><span v-else>{{ pageTitle(row) }}</span></div>
      <div v-for="x in shown" :key="x.id" class="pr" :class="{ tn: tint?.cells[x.id] }" :style="tint?.cells[x.id] ? { background: `var(--b-${tint.cells[x.id]})` } : undefined"><Cell :row="row" :prop="x" wrap links :writable="db.writable.value" @toggle="setValue(row.id, x, !row.props?.[x.id])" /><span v-if="x.type === 'checkbox'" class="dim">{{ x.name }}</span></div>
      <button v-if="kids.length" class="sb num" :class="{ open }" :aria-expanded="open" :aria-label="t('展开子项')" @click.stop="open = !open"><ListTree :size="14" />{{ status ? `${kids.filter((k) => isDone(k, status)).length}/${kids.length}` : kids.length }}<ChevronRight :size="13" /></button>
      <div v-if="open && kids.length" class="ks"><button v-for="k in kids" :key="k.id" class="ellipsis" :class="{ done: isDone(k, status) }" @click.stop="db.open(k.id, $event)">{{ pageTitle(k) }}</button></div>
      <span v-if="comments" class="cm">💬 {{ comments }}</span>
    </div>
    <button class="icon-btn sm mo" :aria-label="t('更多')" tabindex="-1" @click.stop="menu"><MoreHorizontal :size="15" /></button>
  </div>
</template>

<style scoped>
.card { position: relative; border-radius: var(--r-3); background: var(--bg-raise); box-shadow: 0 0 0 1px var(--line), var(--shadow-1); cursor: pointer; overflow: hidden; transition: box-shadow .12s, background .12s; user-select: none; }
.card:hover { box-shadow: 0 0 0 1px var(--line-2), 0 3px 10px rgba(40, 34, 20, .07); }
.picked { box-shadow: 0 0 0 2px var(--accent) !important; background: linear-gradient(var(--accent-soft), var(--accent-soft)), var(--bg-raise); }
.cv { height: 124px; background-color: var(--bg-soft); background-position: center; display: grid; place-items: center; border-bottom: 1px solid var(--line); }
.cb { height: 124px; padding: 11px 12px 0; overflow: hidden; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12.5px; line-height: 1.55; color: var(--fg-2); background: var(--bg-soft); border-bottom: 1px solid var(--line); -webkit-mask-image: linear-gradient(#000 72%, transparent); mask-image: linear-gradient(#000 72%, transparent); }
.in { padding: 9px 11px 10px; display: grid; gap: 6px; font-size: 13px; }
.tt { display: flex; align-items: flex-start; gap: 6px; font-size: 14px; font-weight: 550; line-height: 1.42; overflow-wrap: anywhere; padding-right: 14px; }
.tt > :first-child:not(:last-child) { margin-top: 1px; }
.done { color: var(--fg-3); }
.ed { flex: 1; outline: none; user-select: text; cursor: text; }
.tn { border-radius: 4px; padding: 1px 6px; margin-inline: -6px; }
.pr { display: flex; align-items: center; gap: 6px; min-width: 0; }
.cm { font-size: 12px; color: var(--fg-3); }
.sb { justify-self: start; display: flex; align-items: center; gap: 5px; height: 24px; margin: -2px 0 -2px -5px; padding: 0 5px; border-radius: 4px; color: var(--fg-2); } .sb:hover, .ks button:hover { background: var(--bg-hover); } .sb svg:last-child { transition: rotate .12s; } .sb.open svg:last-child { rotate: 90deg; }
.ks { display: grid; margin: -2px -5px 0; } .ks button { display: block; width: 100%; height: 26px; padding: 0 5px 0 24px; border-radius: 4px; font-size: 14px; } .ks .done { text-decoration: line-through; }
.mo { position: absolute; top: 6px; right: 6px; opacity: 0; background: var(--bg-raise); }
.card:hover .mo { opacity: 1; }
@media (hover: none) { .sb { height: 32px; } .ks button { height: 36px; } .mo { top: 3px; right: 3px; opacity: 1; background: none; color: var(--fg-3); } .cv ~ .mo { background: var(--bg-raise); } .tt { padding-right: 22px; } }
</style>
