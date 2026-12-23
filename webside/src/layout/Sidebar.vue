<script setup lang="ts">
import { CalendarDays, ChevronDown, Database, Files, ChevronsLeft, ChevronsUpDown, Home, Inbox, Layers, LayoutTemplate, MoreHorizontal, Plus, Search, Settings, Sparkles, SquarePen, Trash2, Upload, UserPlus, Users, LogOut, Check, FilePlus2, Waypoints } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { del, post, put } from '@/lib/api'
import { t } from '@/lib/i18n'
import { keyLabel } from '@/lib/util'
import { posBetween } from '@/lib/ids'
import { currentPageId, openPage } from '@/store/nav'
import { childrenOf, kids, rec, ws } from '@/store/records'
import { logout } from '@/store/logout'
import { session } from '@/store/session'
import { commit } from '@/store/tx'
import { confirmBox, isMobile, openMenu, panels, prefs, promptBox, toastError, type MenuItem } from '@/store/ui'
import { createPage, databaseOp, openWorkspace, refreshBoot, sharedRoots } from '@/store/workspace'
import type { Page, Teamspace } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import { draggedPages, endDrag } from './drag'
import Tree from './Tree.vue'

const router = useRouter(), route = useRoute()
const favorites = computed(() => ws.favorites.map((f) => rec.get(f.page_id)).filter((p): p is Page => !!p && !p.trashed_at && !p.archived_at))
const guest = computed(() => ws.info?.role === 'guest')
const joined = computed(() => ws.teamspaces.filter((x) => x.joined))
const closed = (s: string) => prefs.collapsedSections.includes(s)
const toggle = (s: string) => { prefs.collapsedSections = closed(s) ? prefs.collapsedSections.filter((x) => x !== s) : [...prefs.collapsedSections, s] }

// 当前页面所在位置自动展开，切页面后不用自己去找
const trees = ref<Record<string, InstanceType<typeof Tree> | null>>({})
watch([currentPageId, () => ws.loaded], ([id]) => {
  if (!id || !rec.has(id)) return
  for (const k of Object.keys(trees.value)) if (k !== 'fav') trees.value[k]?.reveal(id)
}, { flush: 'post' })

function newPage(place: { teamspace_id?: string; parent_id?: string } = {}) { panels.sidebarMobile = false; openPage(createPage(place)) }
function newMenu(e: Event, place: { teamspace_id?: string }) {
  openMenu(e, [
    { icon: FilePlus2, label: t('新页面'), run: () => newPage(place) },
    { icon: Database, label: t('新数据库'), run: () => { const o = databaseOp(place); void commit(o, { label: t('新建数据库') }); openPage(o.id) } },
    { icon: Layers, label: t('合集（几张表放在一起）'), run: () => { panels.collect = true } },
    { icon: LayoutTemplate, label: t('从模板新建…'), run: () => { panels.templates = place } },
    { icon: Upload, label: t('导入…'), run: () => { panels.importer = place } },
  ])
}
async function switchTo(id: string) { if (id === ws.info?.id) return; try { await router.push('/'); await openWorkspace(id) } catch (e) { toastError(e) } }
function wsMenu(e: Event) {
  const admin = ['owner', 'admin'].includes(ws.info?.role ?? '')
  openMenu(e, [
    { title: session.user?.email },
    ...session.workspaces.map((w): MenuItem => ({ emoji: w.icon ?? '🗂️', label: w.id === ws.info?.id ? ws.info!.name : w.name, checked: w.id === ws.info?.id, run: () => switchTo(w.id) })),
    ...(session.allowWorkspaceCreate ? [{ icon: Plus, label: t('新建工作区'), run: createWs }] : []),
    { divider: true },
    ...(admin ? [{ icon: UserPlus, label: t('邀请成员'), run: () => { panels.settings = 'members' } }] : []),
    { icon: Settings, label: t('设置'), hint: keyLabel('mod+,'), run: () => { panels.settings = 'account' } },
    { icon: LogOut, label: t('退出登录'), run: logout },
  ], { width: 272 })
}
async function createWs() {
  const name = await promptBox({ title: t('新建工作区'), input: { value: '', placeholder: t('工作区名称') }, ok: t('创建') })
  if (!name?.trim()) return
  try {
    const r = await post('/workspaces', { name, locale: prefs.locale ?? 'zh' })
    session.workspaces.push({ id: r.id, name, role: 'owner' })
    await switchTo(r.id)
  } catch (e) { toastError(e) }
}
function tsMenu(ts: Teamspace, e: Event) {
  const owner = ts.members.some((m) => m.id === session.user!.id && m.role === 'owner') || ['owner', 'admin'].includes(ws.info!.role)
  const base = `/workspaces/${ws.info!.id}/teamspaces/${ts.id}`
  openMenu(e, [
    { icon: Users, label: t('成员与权限'), run: () => { panels.settings = `teamspace:${ts.id}` } },
    { icon: Check, label: t('退出团队空间'), run: async () => { try { await del(`${base}/members/${session.user!.id}`); refreshBoot() } catch (x) { toastError(x) } } },
    ...(owner ? [{ divider: true }, { icon: Trash2, label: t('删除团队空间'), danger: true, run: async () => {
      if (!(await confirmBox({ title: t('删除「{name}」？', { name: ts.name }), text: t('其中的页面会移到你的回收站，可以恢复。'), ok: t('删除'), danger: true }))) return
      try { await del(base); refreshBoot() } catch (x) { toastError(x) }
    } } as MenuItem] : []),
  ])
}
async function createTs() {
  const name = await promptBox({ title: t('新建团队空间'), text: t('团队空间里的页面默认对成员可见，适合按部门或项目划分。'), input: { value: '', placeholder: t('例如：产品、设计、项目 A') }, ok: t('创建') })
  if (!name?.trim()) return
  try { await post(`/workspaces/${ws.info!.id}/teamspaces`, { name }); refreshBoot() } catch (e) { toastError(e) }
}
/** 拖到分区标题：移到该分区的末尾；拖到收藏则加入收藏。 */
const overHead = ref('')
async function dropHead(s: string, e: DragEvent) {
  overHead.value = ''
  const ids = draggedPages.value
  if (!ids.length) return
  e.preventDefault()
  endDrag()
  if (s === 'fav') { for (const id of ids) if (!ws.favorites.some((f) => f.page_id === id)) { const position = posBetween(ws.favorites.at(-1)?.position, null); ws.favorites = [...ws.favorites, { page_id: id, position }]; await put(`/pages/${id}/favorite`, { on: true, position }).catch(toastError) } return }
  let last = kids(s).at(-1)?.position
  void commit(ids.map((id) => ({ op: 'page.move', id, parent_id: null, teamspace_id: s.startsWith('ts:') ? s.slice(3) : null, position: (last = posBetween(last, null)) })), { label: t('移动') })
}
const headDrag = (s: string, e: DragEvent) => { if (draggedPages.value.length) { e.preventDefault(); overHead.value = s } }

function resize(e: PointerEvent) {
  const x0 = e.clientX, w0 = prefs.sidebarWidth
  const move = (m: PointerEvent) => { const w = w0 + m.clientX - x0; if (w < 150) prefs.sidebarOpen = false; else { prefs.sidebarOpen = true; prefs.sidebarWidth = Math.min(460, Math.max(210, w)) } }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); document.body.style.cursor = '' }
  document.body.style.cursor = 'col-resize'
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
// 换页时让侧边栏滚到当前页面
const nav = ref<HTMLElement | null>(null), moved = ref(false)
watch(currentPageId, (id) => { if (id) void nextTick(() => nav.value?.querySelector(`[data-page="${id}"]`)?.scrollIntoView({ block: 'nearest' })) }, { immediate: true, flush: 'post' })
const count = computed(() => (childrenOf.value.get('me')?.length ?? 0))
</script>

<template>
  <nav class="side" :aria-label="t('侧边栏')">
    <header>
      <button class="ws" @click="wsMenu"><PageIcon v-if="ws.info?.icon" :icon="ws.info.icon" :size="22" /><span v-else class="mono">{{ [...(ws.info?.name ?? 'G')][0] }}</span><span class="ellipsis">{{ ws.info?.name }}</span><ChevronsUpDown :size="13" class="dimmer" /></button>
      <button v-if="!isMobile" v-tip="t('收起侧边栏') + '|' + keyLabel('mod+\\')" class="icon-btn hide" @click="prefs.sidebarOpen = false"><ChevronsLeft :size="17" /></button>
      <button v-tip="t('新页面') + '|' + keyLabel('alt+n')" class="icon-btn" @click="newPage()"><SquarePen :size="16" /></button>
    </header>
    <div class="nav">
      <button @click="panels.palette = true; panels.sidebarMobile = false"><Search :size="16" /><span class="grow">{{ t('搜索') }}</span><span v-if="!isMobile" class="kbd">{{ keyLabel('mod+k') }}</span></button>
      <button :class="{ on: route.name === 'home' }" @click="router.push('/'); panels.sidebarMobile = false"><Home :size="16" />{{ t('首页') }}</button>
      <button :class="{ on: route.name === 'library' }" @click="router.push('/library'); panels.sidebarMobile = false"><Files :size="16" />{{ t('所有页面') }}</button>
      <button :class="{ on: route.name === 'calendar' }" @click="router.push('/calendar'); panels.sidebarMobile = false"><CalendarDays :size="16" />{{ t('日历') }}</button>
      <button :class="{ on: route.name === 'graph' }" @click="router.push('/graph'); panels.sidebarMobile = false"><Waypoints :size="16" />{{ t('关系图') }}</button>
      <button v-if="session.ai" @click="panels.ask = ''; panels.sidebarMobile = false"><Sparkles :size="16" />{{ t('问 AI') }}</button>
      <button data-panel="inbox" :class="{ on: panels.inbox }" @click.stop="panels.inbox = !panels.inbox; panels.sidebarMobile = false"><Inbox :size="16" /><span class="grow">{{ t('收件箱') }}</span><span v-if="ws.unread" class="badge">{{ ws.unread > 99 ? '99+' : ws.unread }}</span></button>
    </div>
    <div ref="nav" class="trees scroll" :class="{ moved }" @scroll.passive="moved = ($event.target as Element).scrollTop > 4">
      <section v-if="favorites.length">
        <div class="head" :class="{ over: overHead === 'fav' }" @dragover="headDrag('fav', $event)" @dragleave="overHead = ''" @drop="dropHead('fav', $event)"><button class="grow" @click="toggle('fav')">{{ t('收藏') }}<ChevronDown :size="12" :class="{ shut: closed('fav') }" /></button></div>
        <Tree v-if="!closed('fav')" root="" :pages="favorites" section="fav" />
      </section>
      <section v-for="ts in joined" :key="ts.id">
        <div class="head" :class="{ over: overHead === 'ts:' + ts.id }" @dragover="headDrag('ts:' + ts.id, $event)" @dragleave="overHead = ''" @drop="dropHead('ts:' + ts.id, $event)"><button class="grow ellipsis" @click="toggle(ts.id)"><PageIcon v-if="ts.icon" :icon="ts.icon" :size="14" />{{ ts.name }}<ChevronDown :size="12" :class="{ shut: closed(ts.id) }" /></button><button class="a" :aria-label="t('更多')" @click="tsMenu(ts, $event)"><MoreHorizontal :size="15" /></button><button class="a" :aria-label="t('新页面')" @click="newMenu($event, { teamspace_id: ts.id })"><Plus :size="15" /></button></div>
        <Tree v-if="!closed(ts.id)" :ref="(el: any) => { trees[ts.id] = el }" :root="'ts:' + ts.id" :section="ts.id" :empty-text="t('还没有页面')" />
      </section>
      <section v-if="sharedRoots.length">
        <div class="head"><button class="grow" @click="toggle('shared')">{{ t('与我共享') }}<ChevronDown :size="12" :class="{ shut: closed('shared') }" /></button></div>
        <Tree v-if="!closed('shared')" root="" :pages="sharedRoots" section="shared" readonly />
      </section>
      <section v-if="!guest || count">
        <div class="head" :class="{ over: overHead === 'me' }" @dragover="headDrag('me', $event)" @dragleave="overHead = ''" @drop="dropHead('me', $event)"><button class="grow" @click="toggle('me')">{{ t('私人') }}<ChevronDown :size="12" :class="{ shut: closed('me') }" /></button><button class="a" :aria-label="t('新页面')" @click="newMenu($event, {})"><Plus :size="15" /></button></div>
        <Tree v-if="!closed('me')" :ref="(el: any) => { trees.me = el }" root="me" section="me" :empty-text="t('点右上角的 + 写下第一页')" />
      </section>
    </div>
    <footer>
      <button v-if="!guest" @click="createTs"><Users :size="16" />{{ t('新建团队空间') }}</button>
      <button @click="panels.templates = {}; panels.sidebarMobile = false"><LayoutTemplate :size="16" />{{ t('模板') }}</button>
      <button data-panel="trash" @click.stop="panels.trash = !panels.trash; panels.sidebarMobile = false"><Trash2 :size="16" />{{ t('回收站') }}</button>
      <button :aria-label="`${session.user?.name} · ${t('设置')}`" @click="panels.settings = 'account'; panels.sidebarMobile = false"><Avatar :user="session.user" :size="18" /><span class="ellipsis">{{ session.user?.name }}</span><Settings :size="15" class="dimmer end" /></button>
    </footer>
    <div class="grip" @pointerdown.prevent="resize" @dblclick="prefs.sidebarWidth = 256" />
  </nav>
</template>

<style scoped>
.side { height: 100%; display: flex; flex-direction: column; background: var(--bg-side); border-right: 1px solid var(--line); position: relative; }
header { display: flex; align-items: center; gap: 2px; padding: 9px 8px 6px; }
.ws { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; height: 32px; padding: 0 6px; border-radius: var(--r-2); font-weight: 600; }
.ws:hover { background: var(--bg-hover); }
.mono { width: 22px; height: 22px; border-radius: 6px; background: var(--accent); color: var(--accent-fg); display: grid; place-items: center; font-size: 12px; flex: none; }
.hide { opacity: 0; }
.side:hover .hide, .hide:focus-visible { opacity: 1; }
.nav, footer { padding: 0 8px; display: grid; }
.nav button, footer button { display: flex; align-items: center; gap: 9px; height: 30px; padding: 0 8px; border-radius: var(--r-2); color: var(--fg-2); font-weight: 500; min-width: 0; }
.nav button:hover, footer button:hover, .nav .on { background: var(--bg-hover); }
.nav .on { color: var(--fg); }
.trees { flex: 1; min-height: 0; padding: 10px 8px 24px; border-top: 1px solid transparent; margin-top: 6px; }
.trees.moved { border-top-color: var(--line); }
section { margin-bottom: 14px; }
.head { display: flex; align-items: center; height: 26px; border-radius: var(--r-2); font-size: 12px; font-weight: 600; color: var(--fg-3); }
.head.over { background: var(--accent-soft); box-shadow: inset 0 0 0 1.5px var(--accent); }
.head .grow { display: flex; align-items: center; gap: 4px; height: 100%; padding-left: 8px; border-radius: var(--r-2); }
.head .grow:hover { background: var(--bg-hover); }
.head svg { transition: transform .15s; }
.head .grow > svg { opacity: 0; }
.head:hover .grow > svg { opacity: 1; }
.shut { transform: rotate(-90deg); opacity: 1 !important; }
.a { width: 23px; height: 23px; display: grid; place-items: center; border-radius: var(--r-1); opacity: 0; }
.head:hover .a, .a:focus-visible { opacity: 1; }
.a:hover { background: var(--bg-active); color: var(--fg); }
footer { padding-block: 6px 8px; border-top: 1px solid var(--line); }
.end { margin-left: auto; }
.grip { position: absolute; right: -3px; top: 0; bottom: 0; width: 6px; cursor: col-resize; z-index: 3; }
.grip:hover { background: linear-gradient(90deg, transparent 2px, var(--accent) 2px 4px, transparent 4px); }
@media (max-width: 760px) { .nav button, footer button { height: 42px; } .a { opacity: 1; width: 34px; height: 30px; } .grip { display: none; } .head { height: 32px; } }
</style>
