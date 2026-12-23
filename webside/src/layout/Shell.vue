<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '@/lib/api'
import { source } from '@/lib/clip'
import { t } from '@/lib/i18n'
import { isInput, mod } from '@/lib/util'
import { activePageId, currentPageId, openPage, peek, peekStep, stepPeek } from '@/store/nav'
import { ancestors, rec, ws } from '@/store/records'
import { session } from '@/store/session'
import { redo, undo } from '@/store/tx'
import { asking, dark, isMobile, menu, panels, prefs, toastError } from '@/store/ui'
import { can, createPage, openWorkspace } from '@/store/workspace'
import { toggleSuggesting } from '@/store/suggesting'
import '@/store/notices'
import { copyLink } from '@/store/pageMenu'
import Sidebar from './Sidebar.vue'

const PeekPanel = defineAsyncComponent(() => import('./PeekPanel.vue'))
const CommandPalette = defineAsyncComponent(() => import('./CommandPalette.vue'))
const InboxPanel = defineAsyncComponent(() => import('./InboxPanel.vue'))
const TrashPanel = defineAsyncComponent(() => import('./TrashPanel.vue'))
const MoveDialog = defineAsyncComponent(() => import('./MoveDialog.vue'))
const SettingsDialog = defineAsyncComponent(() => import('./SettingsDialog.vue'))
const AskDialog = defineAsyncComponent(() => import('@/ai/AskDialog.vue'))
const TemplatesDialog = defineAsyncComponent(() => import('./TemplatesDialog.vue'))
const ImportDialog = defineAsyncComponent(() => import('./ImportDialog.vue'))
const CaptureDialog = defineAsyncComponent(() => import('./CaptureDialog.vue'))
const CollectDialog = defineAsyncComponent(() => import('./CollectDialog.vue'))
const ClipDialog = defineAsyncComponent(() => import('./ClipDialog.vue'))
const HistoryDialog = defineAsyncComponent(() => import('./HistoryDialog.vue'))
const PersonCard = defineAsyncComponent(() => import('@/ui/PersonCard.vue'))
const MergeDialog = defineAsyncComponent(() => import('@/database/MergeDialog.vue'))
const ChangesDialog = defineAsyncComponent(() => import('@/database/ChangesDialog.vue'))
const Presenter = defineAsyncComponent(() => import('./Presenter.vue')), ViewersDialog = defineAsyncComponent(() => import('./ViewersDialog.vue'))
const RecorderBar = defineAsyncComponent(() => import('@/ai/RecorderBar.vue'))
const ShortcutsDialog = defineAsyncComponent(() => import('./ShortcutsDialog.vue'))

const router = useRouter(), failed = ref(false), hoverSide = ref(false)
async function boot() {
  failed.value = false
  const last = localStorage.getItem('gotion:last-ws'), id = session.workspaces.find((w) => w.id === last)?.id ?? session.workspaces[0]?.id
  if (!id) return
  // 直接打开页面链接时由 PageRoute 按页面所属工作区加载，这里只负责默认工作区
  try { await openWorkspace(id) } catch { failed.value = true }
}
// 搜索面板提前取好：第一次按 ⌘K 就立刻打字，不能丢字
onMounted(() => (window.requestIdleCallback ?? setTimeout)(() => void import('./CommandPalette.vue')))
onMounted(async () => {
  // 绑定单点登录后跳回来：打开账号设置，失败时说明原因
  const { settings, sso_error, detail, ...rest } = router.currentRoute.value.query
  if (settings) panels.settings = String(settings)
  if (sso_error) toastError(new ApiError(0, String(sso_error), String(detail ?? '')))
  if (router.currentRoute.value.name === 'clip') { panels.clip = source(router.currentRoute.value.query); void router.replace('/') } else if (settings || sso_error) void router.replace({ query: rest })
  await boot()
  // 空闲时先把编辑器和数据库的代码取回来，第一次打开页面就不用等；登录页也要，断网时退出才有得显示
  const idle = window.requestIdleCallback ?? ((f: () => void) => setTimeout(f, 400))
  idle(() => { void import('@/editor/Editor.vue'); void import('@/database/DatabaseView.vue'); void import('@/views/PageRoute.vue'); void import('@/views/Auth.vue') })
})
const floating = computed(() => !prefs.sidebarOpen && !isMobile.value)
watch(() => prefs.sidebarOpen, () => { hoverSide.value = false })

function keys(e: KeyboardEvent) {
  if (e.isComposing || asking.value) return
  const k = e.key.toLowerCase(), m = mod(e), typing = isInput(e.target)
  const editing = typing && !(e.target as Element).matches('.catch:not(.on)')  // 表格里只是选中单元格、没在编辑时，焦点也在一个输入框上
  const run = (f: () => void) => { e.preventDefault(); f() }
  if (m && !e.shiftKey && !e.altKey && (k === 'k' && !hasSelection() || k === 'p')) run(() => { panels.palette = !panels.palette })
  else if (m && e.shiftKey && k === 'p') run(() => { panels.palette = 'commands' })
  else if (m && k === '\\') run(() => { prefs.sidebarOpen = !prefs.sidebarOpen })
  else if (m && k === ',') run(() => { panels.settings = 'account' })
  else if (m && e.shiftKey && k === 'l') run(() => { prefs.theme = dark.value ? 'light' : 'dark' })
  else if (m && k === '/' && !typing) run(() => { panels.shortcuts = true })
  else if (m && k === '[') run(() => router.back())
  else if (m && k === ']') run(() => router.forward())
  else if (m && e.shiftKey && k === 'u') run(() => { const up = ancestors(currentPageId.value).at(-1); void router.push(up ? `/p/${up.id}` : '/') })
  else if (e.ctrlKey && e.shiftKey && (k === 'j' || k === 'k') && peekStep.value) run(() => stepPeek(k === 'k' ? -1 : 1))
  else if (m && e.altKey && e.code === 'KeyL') run(() => { if (activePageId.value) void copyLink(activePageId.value) })
  else if (m && e.altKey && e.code === 'KeyP') run(() => { if (rec.get(activePageId.value)?.kind === 'page') panels.presenting = activePageId.value })
  else if (m && e.altKey && e.code === 'KeyS') run(() => { const id = activePageId.value; if (rec.get(id)?.kind === 'page' && can(id, 'content')) toggleSuggesting(id) })
  else if (e.altKey && !m && e.code === 'KeyN' && !typing) run(() => openPage(createPage()))
  else if (m && e.altKey && e.code === 'KeyN') run(() => { panels.capture = true })
  else if (e.altKey && !m && e.code === 'KeyI' && !typing) run(() => { panels.inbox = !panels.inbox })
  else if (m && k === 'z' && !editing) run(() => (e.shiftKey ? redo() : undo()))
  else if (e.ctrlKey && k === 'y' && !editing) run(redo)
  else if (k === '?' && !typing && !menu.value) run(() => { panels.shortcuts = true })
}
const hasSelection = () => isInput(document.activeElement) && !!getSelection()?.toString()
onMounted(() => addEventListener('keydown', keys))
onUnmounted(() => removeEventListener('keydown', keys))
const unread = computed(() => ws.unread)
watch(unread, (n) => { if ('setAppBadge' in navigator) void (n ? navigator.setAppBadge(n) : navigator.clearAppBadge()).catch(() => {}) })
</script>

<template>
  <div class="shell" :class="{ mobile: isMobile }">
    <a class="skip" href="#main">{{ t('跳到正文') }}</a>
    <div v-if="floating" class="edge" @pointerenter="hoverSide = true" />
    <Transition name="slide">
      <div v-if="isMobile ? panels.sidebarMobile : prefs.sidebarOpen || hoverSide" class="aside" :class="{ floating, drawer: isMobile }" :style="{ width: isMobile ? undefined : prefs.sidebarWidth + 'px' }" @pointerleave="hoverSide = false"><Sidebar /></div>
    </Transition>
    <div v-if="isMobile && panels.sidebarMobile" class="shade" @click="panels.sidebarMobile = false" />
    <main id="main" tabindex="-1">
      <div v-if="failed" class="empty" style="height: 100%"><b>{{ t('工作区加载失败') }}</b><span>{{ t('请检查网络后重试。') }}</span><button class="btn" @click="boot">{{ t('重试') }}</button></div>
      <RouterView v-else-if="ws.loaded" />
      <div v-else class="boot"><span class="spinner" /></div>
    </main>
    <PeekPanel v-if="peek && ws.loaded" :id="peek.id" :as="peek.as" />
    <InboxPanel v-if="panels.inbox" @close="panels.inbox = false" />
    <TrashPanel v-if="panels.trash" @close="panels.trash = false" />
    <CommandPalette v-if="panels.palette" :commands="panels.palette === 'commands'" @close="panels.palette = false" />
    <MoveDialog v-if="panels.move" :ids="panels.move" @close="panels.move = null" />
    <SettingsDialog v-if="panels.settings" @close="panels.settings = ''" />
    <AskDialog v-if="panels.ask !== null" :first="panels.ask" @close="panels.ask = null" />
    <TemplatesDialog v-if="panels.templates" :place="panels.templates" @close="panels.templates = null" />
    <ImportDialog v-if="panels.importer" :place="panels.importer" @close="panels.importer = null" />
    <CaptureDialog v-if="panels.capture && ws.loaded" @close="panels.capture = false" />
    <CollectDialog v-if="panels.collect" @close="panels.collect = false" />
    <ClipDialog v-if="panels.clip && ws.loaded" :from="panels.clip" @close="panels.clip = null" />
    <MergeDialog v-if="panels.merge" :db="panels.merge.db" :ids="panels.merge.ids" @close="panels.merge = null" />
    <ChangesDialog v-if="panels.history && rec.get(panels.history)?.kind === 'database'" :id="panels.history" @close="panels.history = null" />
    <HistoryDialog v-else-if="panels.history" :id="panels.history" @close="panels.history = null" />
    <PersonCard v-if="panels.person && ws.loaded" :id="panels.person.id" :key="panels.person.id" :at="panels.person.at" @close="panels.person = null" />
    <ViewersDialog v-if="panels.viewers" :id="panels.viewers" @close="panels.viewers = null" />
    <Presenter v-if="panels.presenting" :id="panels.presenting" @close="panels.presenting = null" />
    <RecorderBar v-if="panels.recording" />
    <ShortcutsDialog v-if="panels.shortcuts" @close="panels.shortcuts = false" />
  </div>
</template>

<style scoped>
.shell { height: 100dvh; display: flex; overflow: hidden; }
.aside { flex: none; height: 100%; z-index: 20; }
.floating { position: fixed; top: 8px; bottom: 8px; left: 8px; height: auto; z-index: 45; border-radius: var(--r-3); overflow: hidden; box-shadow: var(--shadow-2); }
.edge { position: fixed; inset: 0 auto 0 0; width: 10px; z-index: 44; }
.drawer { position: fixed; inset: 0 auto 0 0; width: min(320px, 86vw); z-index: 46; box-shadow: var(--shadow-3); }
.shade { position: fixed; inset: 0; background: var(--bg-scrim); z-index: 45; animation: fade .15s; }
main { flex: 1; min-width: 0; height: 100%; outline: none; }
.boot { height: 100%; display: grid; place-items: center; }
.slide-enter-active.floating, .slide-leave-active.floating, .slide-enter-active.drawer, .slide-leave-active.drawer { transition: transform .18s var(--ease), opacity .18s; }
.slide-enter-from.floating, .slide-leave-to.floating { transform: translateX(-24px); opacity: 0; }
.slide-enter-from.drawer, .slide-leave-to.drawer { transform: translateX(-100%); }
.skip { position: fixed; top: -50px; left: 12px; z-index: 99; background: var(--accent); color: var(--accent-fg); padding: 8px 14px; border-radius: var(--r-2); }
.skip:focus { top: 12px; }
@media print { .aside { display: none; } .shell, main { height: auto; overflow: visible; display: block; } }
</style>
