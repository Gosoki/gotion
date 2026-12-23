<script setup lang="ts">
import { Archive, ArchiveRestore, FileQuestion, Image, LayoutTemplate, MessageSquarePlus, MoveVertical, RotateCcw, Smile, Trash2 } from '@lucide/vue'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, provide, ref, watch, watchEffect } from 'vue'
import { useRouter } from 'vue-router'
import { post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { holdKeys, releaseKeys } from '@/lib/typeahead'
import { debounce } from '@/lib/util'
import { detailOf, loadDetail } from '@/store/details'
import { thumb } from '@/store/files'
import { closePeek, type OpenMode } from '@/store/nav'
import { outlines } from '@/store/presence'
import { archive } from '@/store/pageMenu'
import { rec } from '@/store/records'
import { commit } from '@/store/tx'
import { confirmBox, isMobile, prefs, toastError, type Anchor } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import Topbar from '@/layout/Topbar.vue'
import IconPicker from '@/ui/IconPicker.vue'
import PageIcon from '@/ui/PageIcon.vue'
import { coverStyle } from './covers'
import CoverPicker from './CoverPicker.vue'
import Backlinks from './Backlinks.vue'
import Starter from './Starter.vue'
import TitleInput from './TitleInput.vue'

import type { Discussion } from '@/types'
const Editor = defineAsyncComponent(() => import('@/editor/Editor.vue'))
const DatabaseView = defineAsyncComponent(() => import('@/database/DatabaseView.vue'))
const RowProps = defineAsyncComponent(() => import('@/database/RowProps.vue'))
const CommentsPanel = defineAsyncComponent(() => import('./CommentsPanel.vue'))
const PageDiscussions = defineAsyncComponent(() => import('./PageDiscussions.vue'))

const p = defineProps<{ id: string; peek?: 'side' | 'center' }>()
const router = useRouter()
const page = computed(() => rec.get(p.id)), detail = computed(() => detailOf(p.id))
watch(() => p.id, (id) => void loadDetail(id), { immediate: true })
// 打不开时申请访问。不管页面在不在，看到的回应都一样
const asked = ref(''), askNote = ref(''), asking = ref(false)
async function ask() {
  const id = p.id
  asking.value = true
  try { await post(`/pages/${id}/request-access`, { message: askNote.value }); asked.value = id; askNote.value = '' } catch (e) { toastError(e) } finally { asking.value = false }
}
const trashed = computed(() => !!page.value?.trashed_at || !!detail.value?.trashed)
const locked = computed(() => !!page.value?.settings?.locked)
const editable = computed(() => can(p.id, 'content') && !trashed.value && !locked.value)
const structural = computed(() => can(p.id, 'edit') && !trashed.value && !locked.value)
const isDb = computed(() => page.value?.kind === 'database')
const cls = computed(() => ({ serif: page.value?.settings?.font === 'serif', mono: page.value?.settings?.font === 'mono', small: page.value?.settings?.small, full: page.value?.settings?.full_width || isDb.value, db: isDb.value }))
const scroller = ref<HTMLElement | null>(null), editor = ref<any>(null), database = ref<any>(null), title = ref<InstanceType<typeof TitleInput> | null>(null)
provide('scroller', scroller)
provide('pageId', p.id)
/** 从本页点开别的页面：预览里仍留在预览里 */
provide('openMode', computed<OpenMode>(() => p.peek ?? 'full'))
watchEffect(() => { if (!p.peek) document.title = page.value ? `${page.value.icon && !/[:/]/.test(page.value.icon) ? page.value.icon + ' ' : ''}${pageTitle(page.value)}` : 'Gotion' })

// ── 标题 ─────────────────────────────────────────────────
const fresh = !!page.value && !page.value.title && Date.now() - page.value.created_at < 8000
const saveTitle = debounce((v: string) => { if (v !== rec.get(p.id)?.title) void commit({ op: 'page.update', id: p.id, set: { title: v } }, { label: t('编辑标题') }) }, 220)
// 离开标题时立刻提交：晚于后面的操作提交的话，按撤销会先撤掉标题
onBeforeUnmount(() => saveTitle.flush())
/** 正文还没加载好时先记下来，挂载后马上执行 */
let queued: ((e: any) => void) | null = null
const withEditor = (f: (e: any) => void) => { if (editor.value) f(editor.value); else queued = f }
watch(editor, (e) => { if (e && queued) { queued(e); queued = null } }, { flush: 'post' })
/** 编辑器可能还在加载：先接住后面敲的字，就位后由 prepend 补上 */
const enter = (rest: string, typed = '') => {
  // 数据库起好名字按回车：空表直接开始写第一条，别的情况离开标题，免得接着打的字都接到标题后面
  if (isDb.value) { holdKeys(typed); if (!database.value?.write()) releaseKeys(); return }
  holdKeys(typed); withEditor((e) => e.prepend(rest))
}
const down = () => isDb.value ? database.value?.enter() : withEditor((e) => e.focus('start'))

// ── 图标与封面 ───────────────────────────────────────────
const iconAt = ref<Anchor | null>(null), coverAt = ref<Anchor | null>(null)
const set = (s: Record<string, unknown>, label: string) => void commit({ op: 'page.update', id: p.id, set: s }, { label })
const EMOJI = ['📄', '🌿', '📚', '✏️', '🧭', '🪴', '☕️', '🎯', '🗺️', '🧩', '🌙', '🍵', '🔖', '🪶', '🏔️', '🎧']
const quickIcon = () => set({ icon: EMOJI[Math.floor(Math.random() * EMOJI.length)] }, t('更改图标'))
const quickCover = () => set({ cover: ['g:moss', 'g:dawn', 'g:lake', 'g:sand', 'g:sakura'][Math.floor(Math.random() * 5)] }, t('更改封面'))
const dragPos = ref<number | null>(null)
const coverPos = computed(() => dragPos.value ?? page.value?.settings?.cover_pos ?? 50)
const coverImg = computed(() => page.value?.cover && !/^[gp]:/.test(page.value.cover))
function reposition(e: PointerEvent) {
  if (!coverImg.value || !structural.value) return
  const y0 = e.clientY, p0 = coverPos.value
  const move = (m: PointerEvent) => { dragPos.value = Math.min(100, Math.max(0, p0 - (m.clientY - y0) / 2.4)) }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); if (dragPos.value !== null) set({ settings: { cover_pos: Math.round(dragPos.value) } }, t('调整封面位置')); dragPos.value = null }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}

// ── 评论 ─────────────────────────────────────────────────
const showComments = ref(false), composing = ref(false), empty = ref(false), referenced = ref<Set<string> | null>(null), focusThread = ref('')
const locate = (d: Discussion) => (d.anchor?.prop ? scroller.value?.querySelector(`[data-p="${d.anchor.prop}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }) : editor.value?.locate(d))
function openThread(id: string) { focusThread.value = id; showComments.value = true }
watch(() => router.currentRoute.value.hash, async (h) => {
  if (h.startsWith('#d-')) openThread(h.slice(3))
  else if (h.length > 6) { await nextTick(); editor.value?.scrollToBlock(h.slice(1)) }
}, { immediate: true })

const toc = computed(() => (isDb.value || isMobile.value || p.peek === 'center' || page.value?.settings?.toc === false ? [] : (outlines.get(p.id) ?? [])))
const active = ref('')
function onScroll() {
  if (!toc.value.length || !scroller.value) return
  const top = scroller.value.getBoundingClientRect().top + 90
  let cur = toc.value[0]!.id
  for (const h of toc.value) { const el = scroller.value.querySelector(`[data-id="${h.id}"]`); if (el && el.getBoundingClientRect().top <= top) cur = h.id; else if (el) break }
  active.value = cur
}
async function purge() {
  if (!(await confirmBox({ title: t('永久删除？'), text: t('页面和其中的子页面将无法恢复。'), ok: t('永久删除'), danger: true }))) return
  void commit({ op: 'page.purge', id: p.id }, { undo: false })
  if (p.peek) closePeek()
  else void router.push('/')
}
const templateOf = computed(() => (page.value?.is_template && page.value.db_id ? rec.get(page.value.db_id) : undefined))
/** 正文下方的任何空白处点一下，就从末尾接着写 */
const clickBlank = (e: MouseEvent) => { const x = e.target as HTMLElement; if (editable.value && !isDb.value && x.matches('.content, .wrap, .tail') && e.clientY > (scroller.value?.querySelector('.tail')?.getBoundingClientRect().top ?? Infinity)) editor.value?.focusEnd() }
</script>

<template>
  <div class="page" :class="cls" :data-page="id">
    <template v-if="page">
      <Topbar :id="id" :peek="peek" :comments-open="showComments" @comments="showComments = !showComments" />
      <div v-if="trashed" class="banner bad"><Trash2 :size="15" />{{ t('这个页面在回收站里。') }}<button class="btn sm" @click="commit({ op: 'page.restore', id }, { label: t('恢复页面') }).then(() => loadDetail(id))"><RotateCcw :size="14" />{{ t('恢复') }}</button><button class="btn sm danger" @click="purge">{{ t('永久删除') }}</button></div>
      <div v-else-if="page.archived_at" class="banner"><Archive :size="15" />{{ t('这个页面已归档，不会出现在侧边栏、搜索和表格里。') }}<button v-if="can(id, page.db_id ? 'content' : 'edit')" class="btn sm" @click="archive([id], false)"><ArchiveRestore :size="14" />{{ t('取消归档') }}</button></div>
      <div v-else-if="page.is_template" class="banner"><LayoutTemplate :size="15" />{{ templateOf ? t('正在编辑「{name}」的模板', { name: pageTitle(templateOf) }) : t('正在编辑模板') }}</div>
      <div class="body">
        <div ref="scroller" class="content scroll scroll-root" @scroll.passive="onScroll" @click="clickBlank">
          <div v-if="page.cover" class="cover" :class="{ grab: coverImg && structural }" :style="coverStyle(coverImg ? thumb(page.cover, 1600) : page.cover, coverPos)" @pointerdown.self="reposition">
            <div v-if="structural" class="cover-acts"><span v-if="coverImg" class="tipx"><MoveVertical :size="13" />{{ t('拖动调整位置') }}</span><button class="btn sm" @click="coverAt = ($event.currentTarget as Element)">{{ t('更换封面') }}</button></div>
          </div>
          <div class="wrap">
            <div class="top" :class="{ lift: page.cover && page.icon }">
              <div class="ib" :class="{ on: page.icon }">
                <button v-if="page.icon" class="icon" :disabled="!structural" :aria-label="t('更改图标')" @click="iconAt = ($event.currentTarget as Element)"><PageIcon :icon="page.icon" :size="peek === 'side' ? 58 : 70" /></button>
                <div v-if="structural" class="adds">
                  <button v-if="!page.icon" @click="quickIcon"><Smile :size="15" />{{ t('添加图标') }}</button>
                  <button v-if="!page.cover" @click="quickCover"><Image :size="15" />{{ t('添加封面') }}</button>
                  <button v-if="can(id, 'comment')" @click="composing = true"><MessageSquarePlus :size="15" />{{ t('添加评论') }}</button>
                </div>
              </div>
              <TitleInput ref="title" :model-value="page.title" :placeholder="isDb ? t('未命名数据库') : t('无标题')" :editable="editable && (structural || !!page.db_id)" :autofocus="fresh" @update:model-value="saveTitle" @focusout="saveTitle.flush()" @enter="enter" @down="down" @pasted="(s: string) => editor?.prependMarkdown(s)" />
              <RowProps v-if="page.db_id" :id="id" :editable="editable" />
              <PageDiscussions v-if="composing || detail?.openComments" :id="id" :composing="composing" @done="composing = false" @open="openThread" />
              <hr v-if="page.db_id" class="divider">
            </div>
            <DatabaseView v-if="isDb" ref="database" :id="id" full :editable="!trashed" />
            <template v-else>
              <Editor ref="editor" :id="id" :key="id" :editable="editable" :spellcheck="prefs.spellcheck" @empty="empty = $event" @refs="referenced = $event" @thread="openThread" @title="title?.focus(true)" @compose="showComments = true" />
              <Starter v-if="empty && structural && !page.db_id" :id="id" @focus="editor?.focus('start')" />
              <Backlinks :id="id" :referenced="referenced" :count="detail?.backlinks ?? 0" />
              <div class="tail" />
            </template>
          </div>
        </div>
        <nav v-if="toc.length > 1" class="toc no-print" :aria-label="t('目录')">
          <div class="ticks"><i v-for="h in toc" :key="h.id" :class="{ on: active === h.id }" :style="{ width: 20 - h.level * 4 + 'px' }" /></div>
          <div class="full"><button v-for="h in toc" :key="h.id" :class="{ on: active === h.id }" :style="{ paddingLeft: 10 + (h.level - 1) * 12 + 'px' }" @click="editor?.scrollToBlock(h.id)">{{ h.text }}</button></div>
        </nav>
        <CommentsPanel v-if="showComments" :id="id" :focus="focusThread" @close="showComments = false; focusThread = ''" @locate="locate" />
      </div>
      <IconPicker v-if="iconAt" :anchor="iconAt" :current="page.icon" :page-id="id" @close="iconAt = null" @pick="set({ icon: $event }, t('更改图标'))" />
      <CoverPicker v-if="coverAt" :anchor="coverAt" :page-id="id" :current="page.cover" @close="coverAt = null" @pick="set({ cover: $event, settings: { cover_pos: null } }, t('更改封面'))" />
    </template>
    <div v-else-if="detail?.status === 'missing'" class="empty" style="height: 100%">
      <FileQuestion :size="40" :stroke-width="1.4" /><b style="color: var(--fg)">{{ t('页面不存在，或你没有访问权限') }}</b><template v-if="asked === id"><span>{{ t('申请已发出。如果这一页存在，能管理它的人会收到通知；对方同意后，这里会自动打开。') }}</span></template>
      <form v-else class="ask" @submit.prevent="ask"><input v-model="askNote" class="input" maxlength="1000" :placeholder="t('留句话，说说为什么要看（可不填）')" :aria-label="t('附言')"><button class="btn primary" :disabled="asking">{{ t('申请访问') }}</button></form>
      <button class="btn" @click="peek ? closePeek() : router.push('/')">{{ t('回到首页') }}</button>
    </div>
    <div v-else class="wrap sk"><div class="skeleton" style="width: 46%; height: 40px; margin: 120px 0 28px" /><div v-for="w in [92, 85, 60]" :key="w" class="skeleton" :style="{ width: w + '%', height: '16px', marginBottom: '13px' }" /></div>
  </div>
</template>

<style scoped>
.page { height: 100%; display: flex; flex-direction: column; background: var(--bg); container-type: inline-size; }
.ask { display: flex; gap: 8px; width: min(440px, 88%); margin: 4px 0; } .ask .input { flex: 1; min-width: 0; } .ask .btn { height: auto; }
.banner { display: flex; align-items: center; justify-content: center; gap: 10px; padding: 7px 12px; background: var(--accent-soft); color: var(--accent-text); font-weight: 500; }
.banner.bad { background: var(--danger-soft); color: var(--danger); }
.body { flex: 1; min-height: 0; display: flex; position: relative; }
.content { flex: 1; min-width: 0; position: relative; scroll-padding-top: 60px; }
.cover { height: clamp(150px, 26vh, 280px); position: relative; }
.grab { cursor: grab; }
.grab:active { cursor: grabbing; }
.cover-acts { position: absolute; right: 16px; bottom: 12px; display: flex; gap: 8px; align-items: center; opacity: 0; transition: opacity .15s; }
.cover:hover .cover-acts { opacity: 1; }
@media (hover: none) { .cover-acts { opacity: 1; } }
.tipx { display: flex; align-items: center; gap: 4px; font-size: 12px; background: rgba(0, 0, 0, .45); color: #fff; padding: 4px 9px; border-radius: var(--r-2); pointer-events: none; }
.wrap { max-width: 860px; margin: 0 auto; padding: 0 70px; font-size: 16px; }
.full .wrap { max-width: none; padding-inline: 70px; }
.serif .wrap { font-family: var(--serif); }
.mono .wrap { font-family: var(--mono); font-size: 15px; }
.small .wrap { font-size: 14px; }
.top { padding: 66px 0 6px; }
.cover + .wrap .top { padding-top: 26px; }
.top.lift { padding-top: 0 !important; margin-top: -40px; position: relative; }
.ib.on { display: flex; align-items: flex-end; gap: 6px; margin-bottom: 10px; }
.ib.on .adds { margin: 0; }
.icon { display: block; margin-left: -4px; border-radius: var(--r-2); }
.icon:hover:not(:disabled) { background: var(--bg-hover); }
.adds { display: flex; gap: 2px; height: 28px; margin: 6px 0 4px -7px; opacity: 0; transition: opacity .12s; }
.top:hover .adds, .adds:focus-within { opacity: 1; }
@media (hover: none) { .adds { opacity: 1; } }
.adds button { display: flex; align-items: center; gap: 6px; padding: 0 7px; border-radius: var(--r-2); color: var(--fg-3); font: 13.5px var(--font); }
.adds button:hover { background: var(--bg-hover); color: var(--fg-2); }
.top :deep(.divider) { margin: 12px 0 10px; }
.tail { min-height: 30vh; cursor: text; }
.db .content { overflow: auto; }
.db .wrap { padding: 0; width: max-content; min-width: 100%; }
.db .top { position: sticky; left: 0; width: 100cqi; padding-inline: 56px; }
.toc { position: absolute; right: 0; top: 50%; translate: 0 -50%; z-index: 4; }
.ticks { display: grid; justify-items: end; gap: 11px; padding: 14px 14px; }
.ticks i { height: 2px; border-radius: 1px; background: var(--fg-4); opacity: .75; }
.ticks .on { background: var(--fg); opacity: 1; }
.toc .full { position: absolute; right: 10px; top: 50%; translate: 0 -50%; width: 240px; max-height: 60vh; overflow: auto; padding: 6px; background: var(--bg-raise); border-radius: var(--r-3); box-shadow: var(--shadow-2); opacity: 0; pointer-events: none; transition: opacity .15s; }
.toc:hover .full, .toc:focus-within .full { opacity: 1; pointer-events: auto; }
.toc button { display: block; width: 100%; padding: 4px 10px; border-radius: var(--r-1); color: var(--fg-2); font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.toc button:hover { background: var(--bg-hover); }
.toc .on { color: var(--accent-text); font-weight: 500; }
.sk { width: 100%; }
@container (max-width: 820px) { .wrap, .full .wrap { padding-inline: 48px; } .db .wrap { padding: 0; } .db .top { padding-inline: 32px; } .toc { display: none; } }
@media (max-width: 760px) { .wrap, .full .wrap { padding-inline: 20px; } .db .wrap { padding: 0; } .db .top { padding-inline: 16px; } .top { padding-top: 22px; } .adds { opacity: 1; } }
@media print { .page, .body, .content { height: auto; overflow: visible; display: block; } .tail { display: none; } }
</style>
