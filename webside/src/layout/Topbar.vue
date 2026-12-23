<script setup lang="ts">
import { BadgeCheck, ChevronDown, ChevronUp, Clock, CloudOff, Eye, Download, Ellipsis, Import, Lock, LockOpen, Maximize2, Menu as MenuIcon, Package, MessageSquareText, PanelLeft, PanelRight, Presentation, Merge, RefreshCw, Square, Star, Undo2, X, Bell, ListTree, MoveHorizontal, PencilLine, ALargeSmall, Printer } from '@lucide/vue'
import { computed, ref } from 'vue'
import { put } from '@/lib/api'
import { ago, formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { download, keyLabel } from '@/lib/util'
import { detailOf, patchDetail } from '@/store/details'
import { clickMode, closePeek, openPage, peekStep, setPeekMode, stepPeek } from '@/store/nav'
import { pageMenu } from '@/store/pageMenu'
import { viewers, words } from '@/store/presence'
import { ancestors, isFavorite, kids, member, rec, ws } from '@/store/records'
import { session } from '@/store/session'
import { offline } from '@/store/socket'
import { suggesting, toggleSuggesting } from '@/store/suggesting'
import { canUndo, commit, saving, stuck, undo } from '@/store/tx'
import { isMobile, openMenu, panels, prefs, toastError, type MenuItem } from '@/store/ui'
import { can, canExport, pageTitle, toggleFavorite } from '@/store/workspace'
import { pendingDocs } from '@/store/ydocs'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import ShareMenu from './ShareMenu.vue'
import VerifiedBadge from '@/ui/VerifiedBadge.vue'

const p = defineProps<{ id: string; peek?: 'side' | 'center'; commentsOpen?: boolean }>()
const emit = defineEmits<{ comments: [] }>()
const page = computed(() => rec.get(p.id)), detail = computed(() => detailOf(p.id))
const trail = computed(() => {
  const a = ancestors(p.id)
  return a.length || !detail.value ? a : (detail.value.ancestors as any[])
})
const ts = computed(() => { const r = trail.value[0] ?? page.value; return r && 'teamspace_id' in r ? ws.teamspaces.find((x) => x.id === r.teamspace_id) : undefined })
/** 层级太深时中间收进菜单，首尾始终可见 */
const crumbs = computed(() => (trail.value.length > 3 ? [trail.value[0]!, null, trail.value.at(-1)!] : trail.value))
const others = computed(() => viewers.get(p.id) ?? [])
const share = ref<Element | null>(null)
const editor = computed(() => member(page.value?.updated_by))

function middle(e: Event) { openMenu(e, trail.value.slice(1, -1).map((x): MenuItem => ({ emoji: x.icon ?? '📄', label: pageTitle(x as any), run: () => openPage(x.id) }))) }
/** 点路径里的斜杠：看这一级还有哪些页面 */
const root = computed(() => (ts.value ? `ts:${ts.value.id}` : 'me'))
function siblings(e: Event, key: string) { openMenu(e, () => kids(key).map((x): MenuItem => ({ emoji: x.icon ?? '📄', label: pageTitle(x), checked: x.id === p.id || trail.value.some((a) => a.id === x.id), run: () => openPage(x.id, p.peek) })), { search: kids(key).length > 8 }) }
const setting = (k: string, v: unknown) => void commit({ op: 'page.update', id: p.id, set: { settings: { [k]: v } } }, { label: t('更改页面设置') })
function more(e: Event) {
  const s = page.value?.settings ?? {}, edit = can(p.id, 'edit'), isDoc = page.value?.kind === 'page'
  openMenu(e, () => {
    const s2 = rec.get(p.id)?.settings ?? s
    return [
      ...(isDoc ? [
        { icon: ALargeSmall, label: t('字体'), disabled: !edit, children: [
          { label: t('默认'), checked: !s2.font, run: () => setting('font', null) }, { label: t('衬线'), checked: s2.font === 'serif', run: () => setting('font', 'serif') }, { label: t('等宽'), checked: s2.font === 'mono', run: () => setting('font', 'mono') },
          { divider: true }, { label: t('小号文字'), toggle: true, checked: !!s2.small, run: () => setting('small', s2.small ? null : true) },
        ] },
        { icon: ListTree, label: t('浮动目录'), toggle: true, checked: s2.toc !== false, disabled: !edit, run: () => setting('toc', s2.toc === false ? null : false) },
      ] : []),
      { icon: MoveHorizontal, label: t('全宽'), toggle: true, checked: !!s2.full_width, disabled: !edit, run: () => setting('full_width', s2.full_width ? null : true) },
      ...(isDoc ? [{ icon: PencilLine, label: t('建议模式'), hint: keyLabel('mod+alt+s'), toggle: true, checked: suggesting.has(p.id), disabled: !can(p.id, 'content'), run: () => toggleSuggesting(p.id) }] : []),
      { icon: s2.locked ? Lock : LockOpen, label: t('锁定页面'), toggle: true, checked: !!s2.locked, disabled: !edit, run: () => setting('locked', s2.locked ? null : true) },
      { icon: BadgeCheck, label: t('验证内容'), disabled: !edit, children: [
        { title: t('告诉大家这一页可以放心引用') },
        ...([[7, t('7 天内有效')], [30, t('30 天内有效')], [90, t('90 天内有效')], [0, t('长期有效')]] as const).map(([d, label]) => ({ label, run: () => setting('verified', { by: session.user!.id, at: Date.now(), ...(d ? { until: Date.now() + d * 86_400_000 } : {}) }) })),
        ...(s2.verified ? [{ divider: true }, { label: t('取消验证'), danger: true, run: () => setting('verified', null) }] : []),
      ] },
      { divider: true },
      ...pageMenu(p.id).slice(3),
      { divider: true },
      { icon: Undo2, label: t('撤销'), hint: keyLabel('mod+z'), disabled: !canUndo(), run: undo },
      ...(isDoc ? [{ icon: Presentation, label: t('演示'), hint: keyLabel('mod+alt+p'), run: () => { panels.presenting = p.id } }] : []),
      { icon: Clock, label: isDoc ? t('历史版本') : t('改动记录'), disabled: !can(p.id, 'content'), run: () => { panels.history = p.id } },
      ...(isDoc || page.value?.kind !== 'database' ? [] : [{ icon: Merge, label: t('查找重复条目'), disabled: !can(p.id, 'content'), run: () => { panels.merge = { db: p.id } } }]),
      { icon: Eye, label: t('谁看过'), disabled: !can(p.id, 'content'), run: () => { panels.viewers = p.id } },
      { icon: Bell, label: t('通知'), children: ([['all', t('全部评论')], ['mentions', t('仅提及我')], ['off', t('不通知')]] as const).map(([k, label]) => ({ label, checked: detail.value?.subscription === k, run: () => { patchDetail(p.id, { subscription: k }); put(`/pages/${p.id}/subscription`, { level: k }).catch(toastError) } })) },
      { icon: Import, label: t('导入到此页…'), disabled: !edit, run: () => { panels.importer = { parent_id: p.id } } },
      { icon: Download, label: t('导出'), disabled: !canExport(), children: [
        { icon: Package, label: t('Gotion 数据包'), desc: t('含全部下级内容，能原样导回'), run: () => download(`/api/pages/${p.id}/export?format=gotion`) },
        { label: 'Markdown', desc: t('含子页面与附件'), run: () => download(`/api/pages/${p.id}/export?format=md&subpages=true`) }, { label: 'HTML', desc: t('含子页面与附件'), run: () => download(`/api/pages/${p.id}/export?format=html&subpages=true`) },
        ...(isDoc ? [] : [{ label: 'CSV', run: () => download(`/api/pages/${p.id}/export?format=csv`) }]), { icon: Printer, label: t('打印 / 存为 PDF'), run: () => window.open(`/api/pages/${p.id}/print`, '_blank') },
      ] },
      { divider: true },
      { title: [isDoc && words.get(p.id) !== undefined ? t('{n} 字', { n: words.get(p.id)! }) : '', page.value ? t('{name} 编辑于 {time}', { name: editor.value?.name ?? '—', time: formatStamp(page.value.updated_at) }) : ''].filter(Boolean).join(' · ') },
    ] as MenuItem[]
  }, { width: 256 })
}
const status = computed(() => (stuck.value || offline.value ? 'offline' : saving.value || pendingDocs.value.size ? 'saving' : ''))
</script>

<template>
  <div class="topbar no-print">
    <template v-if="peek">
      <button v-tip="t('关闭') + '|Esc'" class="icon-btn" @click="closePeek"><X :size="17" /></button>
      <button v-tip="t('展开为整页')" class="icon-btn" @click="openPage(id)"><Maximize2 :size="15" /></button>
      <button v-tip="peek === 'side' ? t('居中显示') : t('侧边显示')" class="icon-btn" @click="setPeekMode(peek === 'side' ? 'center' : 'side')"><component :is="peek === 'side' ? Square : PanelRight" :size="15" /></button>
      <template v-if="peekStep"><button v-tip="t('上一条') + '|' + keyLabel('ctrl+shift+k')" class="icon-btn" :disabled="!peekStep.prev" @click="stepPeek(-1)"><ChevronUp :size="17" /></button><button v-tip="t('下一条') + '|' + keyLabel('ctrl+shift+j')" class="icon-btn" :disabled="!peekStep.next" @click="stepPeek(1)"><ChevronDown :size="17" /></button></template>
    </template>
    <button v-else-if="isMobile" class="icon-btn" :aria-label="t('打开侧边栏')" @click="panels.sidebarMobile = true"><MenuIcon :size="19" /></button>
    <button v-else-if="!prefs.sidebarOpen" v-tip="t('展开侧边栏') + '|' + keyLabel('mod+\\')" class="icon-btn" @click="prefs.sidebarOpen = true"><PanelLeft :size="17" /></button>
    <nav class="crumbs" :aria-label="t('路径')">
      <template v-if="ts && !isMobile"><span class="crumb plain"><PageIcon v-if="ts.icon" :icon="ts.icon" :size="15" />{{ ts.name }}</span><button v-if="kids(root).length" v-tip="t('同级页面')" class="sl" @click="siblings($event, root)">/</button><i v-else>/</i></template>
      <template v-for="(c, i) in crumbs" :key="i">
        <button v-if="!c" class="crumb" @click="middle">…</button>
        <button v-else class="crumb" @click="openPage(c.id, clickMode($event, peek))"><PageIcon v-if="c.icon" :icon="c.icon" :size="16" /><span class="ellipsis">{{ pageTitle(c as any) }}</span></button>
        <button v-if="c && kids(c.id).length" v-tip="t('同级页面')" class="sl" @click="siblings($event, c.id)">/</button><i v-else>/</i>
      </template>
      <span v-if="page" class="crumb cur"><PageIcon v-if="page.icon" :icon="page.icon" :size="16" /><span class="ellipsis">{{ pageTitle(page) }}</span></span>
      <VerifiedBadge :of="page?.settings" />
      <Lock v-if="page?.settings?.locked" v-tip="t('页面已锁定')" :size="13" class="dimmer" />
    </nav>
    <span v-if="status === 'offline'" v-tip="t('改动已保存在本机，联网后自动同步')" class="st off"><CloudOff :size="14" />{{ t('离线') }}</span>
    <span v-else-if="status === 'saving'" class="st"><RefreshCw :size="13" class="spin" /></span>
    <span class="grow" />
    <div v-if="others.length" class="faces"><span v-for="u in others.slice(0, 4)" :key="u.id" v-tip="t('{name} 正在看', { name: u.name })"><Avatar :user="u" :size="24" ring /></span><small v-if="others.length > 4">+{{ others.length - 4 }}</small></div>
    <span v-if="page && !isMobile && !peek" class="edited">{{ t('编辑于 {time}', { time: ago(page.updated_at) }) }}</span>
    <button class="btn ghost sm" @click="share = share ? null : ($event.currentTarget as Element)">{{ t('分享') }}</button>
    <button v-tip="t('评论')" :aria-label="t('评论')" class="icon-btn" :class="{ active: commentsOpen }" @click="emit('comments')"><MessageSquareText :size="17" /><b v-if="detail?.openComments" class="n">{{ detail.openComments }}</b></button>
    <button v-tip="isFavorite(id) ? t('取消收藏') : t('收藏')" class="icon-btn" @click="toggleFavorite(id)"><Star :size="17" :class="{ fav: isFavorite(id) }" /></button>
    <button v-tip="t('更多')" class="icon-btn" @click="more"><Ellipsis :size="18" /></button>
    <ShareMenu v-if="share" :id="id" :anchor="share" @close="share = null" />
  </div>
</template>

<style scoped>
.topbar { display: flex; align-items: center; gap: 2px; height: 46px; padding: 0 10px; flex: none; position: relative; }
.crumbs { display: flex; align-items: center; gap: 1px; min-width: 0; overflow: hidden; padding-left: 4px; }
.crumb { display: flex; align-items: center; gap: 5px; padding: 3px 6px; border-radius: var(--r-1); min-width: 0; max-width: 200px; color: var(--fg-2); white-space: nowrap; }
.crumb:not(.plain, .cur):hover { background: var(--bg-hover); color: var(--fg); }
.cur { color: var(--fg); max-width: 300px; flex-shrink: 1; }
i, .sl { color: var(--fg-4); font-style: normal; } .sl { padding: 2px 5px; border-radius: var(--r-1); flex: none; } .sl:hover { background: var(--bg-hover); color: var(--fg); }
.st { display: flex; align-items: center; gap: 5px; font-size: 12.5px; color: var(--fg-3); padding: 0 8px; }
.off { color: var(--warn); }
.spin { animation: spin 1.4s linear infinite; }
.edited { font-size: 13px; color: var(--fg-3); padding: 0 8px; white-space: nowrap; }
.faces { display: flex; align-items: center; padding-right: 10px; gap: 5px; }
.fav { fill: #e5b640; color: #e5b640; }
.icon-btn { position: relative; }
.n { position: absolute; top: 1px; right: 0; min-width: 14px; height: 14px; border-radius: 7px; background: var(--accent); color: var(--accent-fg); font: 600 9.5px/14px var(--font); text-align: center; padding: 0 3px; }
@media (max-width: 900px) { .edited { display: none; } }
@media (max-width: 760px) { .crumb:not(.cur), i, .sl { display: none; } .topbar { gap: 0; padding: 0 4px; } }
</style>
