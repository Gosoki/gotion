<script setup lang="ts">
/** 页面树：展开、拖拽（前 / 后 / 里面）、多选、键盘操作。拍平成一维列表渲染，几千页也不卡。 */
import { ChevronRight, MoreHorizontal, Plus } from '@lucide/vue'
import { computed, nextTick, ref } from 'vue'
import { t } from '@/lib/i18n'
import { posBetween, posSequence } from '@/lib/ids'
import { clickMode, currentPageId, openPage } from '@/store/nav'
import { archive, pageMenu, trash } from '@/store/pageMenu'
import { ancestors, dbs, dbViews, isInside, kids, rec } from '@/store/records'
import { commit } from '@/store/tx'
import { openMenu, panels, prefs, type MenuItem } from '@/store/ui'
import { can, createPage, loadDatabase, pageTitle } from '@/store/workspace'
import type { Page, View } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import { VIEW_ICONS } from '@/database/icons'
import { dragPages, draggedPages, endDrag } from './drag'

const p = defineProps<{ root: string; pages?: Page[]; section: string; readonly?: boolean; emptyText?: string }>()
interface Row { key: string; page?: Page; view?: View; depth: number; open: boolean; hint?: boolean }
const open = computed(() => new Set(prefs.expanded))
/** 同一页面可能同时出现在「收藏」和「私人」里：展开状态按分区分别记。 */
const k = (id: string) => (p.section === 'fav' ? `f:${id}` : id)
const rows = computed(() => {
  const out: Row[] = []
  const walk = (list: Page[], depth: number) => {
    for (const x of list) {
      const o = open.value.has(k(x.id))
      out.push({ key: x.id, page: x, depth, open: o })
      if (!o) continue
      if (x.kind === 'database') {
        const d = dbs.get(x.id)
        if (d) for (const v of dbViews(d)) out.push({ key: v.id, view: v, depth: depth + 1, open: false })
      }
      const c = kids(x.id)
      if (c.length) walk(c, depth + 1)
      else if (x.kind === 'page') out.push({ key: x.id + ':empty', depth: depth + 1, open: false, hint: true })
    }
  }
  walk(p.pages ?? kids(p.root), 0)
  return out
})
function toggle(id: string, to?: boolean) {
  const has = open.value.has(k(id)), want = to ?? !has
  if (want === has) return
  prefs.expanded = want ? [...prefs.expanded, k(id)].slice(-600) : prefs.expanded.filter((x) => x !== k(id))
  if (want && rec.get(id)?.kind === 'database') loadDatabase(id).catch(() => {})
}

// ── 选择 ─────────────────────────────────────────────────
const sel = ref(new Set<string>()), pivot = ref('')
function click(x: Row, e: MouseEvent) {
  const id = x.page!.id
  if (e.shiftKey) {
    const ids = rows.value.filter((r) => r.page).map((r) => r.key), a = ids.indexOf(pivot.value || currentPageId.value), b = ids.indexOf(id)
    sel.value = new Set(a < 0 ? [id] : ids.slice(Math.min(a, b), Math.max(a, b) + 1))
    return
  }
  sel.value = new Set()
  pivot.value = id
  panels.sidebarMobile = false
  openPage(id, clickMode(e))
}
function context(x: Row, e: MouseEvent | Event) {
  const id = x.page!.id
  if (sel.value.has(id) && sel.value.size > 1) {
    const ids = [...sel.value]
    openMenu(e, [
      { title: t('已选 {n} 个页面', { n: ids.length }) },
      { label: t('移动到…'), run: () => { panels.move = ids } },
      { label: t('归档'), run: () => { archive(ids); sel.value = new Set() } },
      { label: t('移到回收站'), danger: true, run: () => { trash(ids); sel.value = new Set() } },
    ] satisfies MenuItem[])
  } else openMenu(e, () => pageMenu(id, { rename: () => startRename(id) }))
}

// ── 重命名 ───────────────────────────────────────────────
const renaming = ref(''), draft = ref('')
async function startRename(id: string) {
  renaming.value = id
  draft.value = rec.get(id)?.title ?? ''
  await nextTick()
  const el = document.querySelector<HTMLInputElement>('.tree .rename')
  el?.focus()
  el?.select()
}
function endRename(save: boolean) {
  const id = renaming.value
  renaming.value = ''
  if (save && id && draft.value !== rec.get(id)?.title) void commit({ op: 'page.update', id, set: { title: draft.value } }, { label: t('重命名') })
}

// ── 键盘 ─────────────────────────────────────────────────
function key(e: KeyboardEvent, i: number) {
  const x = rows.value[i]!, id = x.page?.id
  const go = (j: number) => { e.preventDefault(); (root.value?.querySelectorAll<HTMLElement>('.node')[j])?.focus() }
  if (e.key === 'ArrowDown') go(i + 1)
  else if (e.key === 'ArrowUp') { if (i) go(i - 1) }
  else if (!id) return
  else if (e.key === 'ArrowRight') { e.preventDefault(); if (x.open) go(i + 1); else toggle(id, true) }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); if (x.open) toggle(id, false); else { let j = i - 1; while (j >= 0 && rows.value[j]!.depth >= x.depth) j--; if (j >= 0) go(j) } }
  else if (e.key === 'Enter') { e.preventDefault(); openPage(id, e.altKey ? 'side' : 'full') }
  else if (e.key === 'F2') { e.preventDefault(); void startRename(id) }
  else if ((e.key === 'Delete' || e.key === 'Backspace') && can(id, 'edit')) { e.preventDefault(); trash(sel.value.size > 1 ? [...sel.value] : [id]) }
}
const root = ref<HTMLElement | null>(null)

// ── 拖拽 ─────────────────────────────────────────────────
const over = ref<{ id: string; at: 'before' | 'after' | 'in' } | null>(null)
let hover: ReturnType<typeof setTimeout> | undefined
function start(x: Row, e: DragEvent) { dragPages(sel.value.has(x.key) ? [...sel.value] : [x.key], e) }
function dragover(x: Row, e: DragEvent) {
  const ids = draggedPages.value
  if (!ids.length || !x.page || p.readonly) return
  if (ids.some((i) => isInside(x.page!.id, i))) { over.value = null; return }
  e.preventDefault()
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect(), y = (e.clientY - r.top) / r.height
  const nest = x.page.kind === 'page' || ids.every((i) => rec.get(i)?.kind === 'page')
  const at = p.pages || (nest && y > .28 && y < .72) ? 'in' : y < .5 ? 'before' : 'after'
  if (over.value?.id !== x.key || over.value.at !== at) {
    clearTimeout(hover)
    if (at === 'in' && !x.open) hover = setTimeout(() => toggle(x.page!.id, true), 700)
  }
  over.value = { id: x.key, at }
}
function drop(x: Row, e: DragEvent) {
  const ids = draggedPages.value.filter((i) => !draggedPages.value.some((o) => o !== i && isInside(i, o))), o = over.value
  over.value = null
  clearTimeout(hover)
  if (!ids.length || !o || !x.page) return
  e.preventDefault()
  endDrag()
  const q = x.page
  if (o.at === 'in' || (o.at === 'after' && x.open && kids(q.id).length)) {
    if (q.kind === 'database') { void commit(ids.map((id) => ({ op: 'page.move', id, db_id: q.id })), { label: t('移动') }); return }
    const c = kids(q.id), top = o.at === 'after'
    const pos = top ? posSequence(ids.length, null, c[0]?.position) : posSequence(ids.length, c.at(-1)?.position, null)
    void commit(ids.map((id, i) => ({ op: 'page.move', id, parent_id: q.id, position: pos[i] })), { label: t('移动') })
    toggle(q.id, true)
    return
  }
  const sib = kids(q.parent_id ?? p.root).filter((s) => !ids.includes(s.id)), i = sib.findIndex((s) => s.id === q.id)
  const [a, b] = o.at === 'before' ? [sib[i - 1], q] : [q, sib[i + 1]]
  const pos = posSequence(ids.length, a?.position, b?.position)
  void commit(ids.map((id, n) => ({ op: 'page.move', id, parent_id: q.parent_id, teamspace_id: q.parent_id ? undefined : q.teamspace_id, position: pos[n] })), { label: t('移动') })
}
function addChild(id: string, e: MouseEvent) {
  const q = rec.get(id)!
  toggle(id, true)
  if (q.kind === 'database') { const n = createPage({ db_id: id, parent_id: undefined }); openPage(n, 'side'); return }
  openPage(createPage({ parent_id: id, position: posBetween(null, kids(id)[0]?.position) }), clickMode(e))
}
const openView = (v: View) => { panels.sidebarMobile = false; void import('@/router').then(({ router }) => router.push({ path: `/p/${v.database_id}`, query: { v: v.id } })) }
defineExpose({ reveal: (id: string) => { for (const a of ancestors(id)) toggle(a.id, true) } })
</script>

<template>
  <div ref="root" class="tree" role="tree" @dragleave="over = null" @dragend="endDrag(); over = null">
    <template v-for="(x, i) in rows" :key="x.key">
      <div v-if="x.page" class="node" role="treeitem" :aria-expanded="x.open" :tabindex="i ? -1 : 0" :data-page="x.key" :class="{ on: currentPageId === x.key, sel: sel.has(x.key), 'd-in': over?.id === x.key && over.at === 'in', 'd-before': over?.id === x.key && over.at === 'before', 'd-after': over?.id === x.key && over.at === 'after' }"
        :style="{ paddingLeft: 6 + x.depth * 14 + 'px' }" :draggable="renaming !== x.key" @click="click(x, $event)" @auxclick.middle="openPage(x.key, 'tab')" @contextmenu="context(x, $event)" @keydown.self="key($event, i)" @dragstart="start(x, $event)" @dragover="dragover(x, $event)" @drop="drop(x, $event)">
        <button class="tw" tabindex="-1" :aria-label="x.open ? t('收起') : t('展开')" @click.stop="toggle(x.key)"><ChevronRight :size="14" :class="{ open: x.open }" /></button>
        <PageIcon :icon="x.page.icon" :kind="x.page.kind" :size="17" />
        <input v-if="renaming === x.key" v-model="draft" class="rename" @click.stop @blur="endRename(true)" @keydown.enter.stop="endRename(true)" @keydown.esc.stop="endRename(false)">
        <span v-else class="ellipsis grow" :class="{ dimmer: !x.page.title }">{{ pageTitle(x.page) }}</span>
        <span v-if="renaming !== x.key" class="acts">
          <button v-tip="t('更多')" tabindex="-1" @click.stop="context(x, $event)"><MoreHorizontal :size="15" /></button>
          <button v-if="!readonly || can(x.key, 'edit')" v-tip="x.page.kind === 'database' ? t('新建一行') : t('添加子页面')" tabindex="-1" @click.stop="addChild(x.key, $event)"><Plus :size="15" /></button>
        </span>
      </div>
      <div v-else-if="x.view" class="node view" :tabindex="-1" role="treeitem" :style="{ paddingLeft: 28 + x.depth * 14 + 'px' }" @click="openView(x.view)" @keydown="key($event, i)" @keydown.enter="openView(x.view)"><component :is="VIEW_ICONS[x.view.type]" :size="14" :stroke-width="1.8" /><span class="ellipsis">{{ x.view.name }}</span></div>
      <div v-else class="none node" :tabindex="-1" :style="{ paddingLeft: 28 + x.depth * 14 + 'px' }" @keydown="key($event, i)">{{ t('没有子页面') }}</div>
    </template>
    <div v-if="!rows.length && emptyText" class="none">{{ emptyText }}</div>
  </div>
</template>

<style scoped>
.node { display: flex; align-items: center; gap: 6px; height: 29px; padding-right: 5px; border-radius: var(--r-2); cursor: pointer; position: relative; color: var(--fg-2); font-weight: 500; user-select: none; }
.node:focus-visible { outline-offset: -2px; }
.node:hover { background: var(--bg-hover); }
.node { scroll-margin: 8px 0 28px; content-visibility: auto; contain-intrinsic-size: auto 30px; }
.node.on { background: var(--bg-active); color: var(--fg); }
.node.sel { background: var(--accent-soft); }
.tw { width: 18px; height: 20px; display: grid; place-items: center; border-radius: var(--r-1); color: var(--fg-3); }
.tw:hover { background: var(--bg-active); }
.tw svg { transition: transform .13s var(--ease); }
.tw .open { transform: rotate(90deg); }
.acts { display: none; gap: 1px; }
.node:hover .acts, .node:focus-within .acts { display: flex; }
.acts button { width: 21px; height: 21px; display: grid; place-items: center; border-radius: var(--r-1); color: var(--fg-3); }
.acts button:hover { background: var(--bg-active); color: var(--fg); }
.rename { flex: 1; min-width: 0; height: 23px; border: 0; border-radius: var(--r-1); background: var(--bg); box-shadow: 0 0 0 2px var(--accent); padding: 0 5px; }
.none { color: var(--fg-4); font-weight: 400; font-size: 13px; padding: 4px 10px; cursor: default; }
.none:hover { background: none; }
.view { font-weight: 400; }
.d-in { background: var(--accent-soft) !important; box-shadow: inset 0 0 0 1.5px var(--accent); }
.d-before::before, .d-after::after { content: ""; position: absolute; left: 6px; right: 4px; height: 2px; border-radius: 1px; background: var(--accent); }
.d-before::before { top: -1px; }
.d-after::after { bottom: -1px; }
@media (max-width: 760px) { .node { height: 38px; } .acts { display: flex; } .acts button { width: 32px; height: 32px; } }
</style>
