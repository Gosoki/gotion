<script setup lang="ts">
/** 所有页面：按位置筛选、按名字找、按时间排，多选后一起移动、归档或删除。只列页面和数据库，表格里的条目不在内。 */
import { Archive, ArrowDown, ArrowUp, Check, CornerUpRight, Menu as MenuIcon, PanelLeft, Search, Trash2, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useRowPick } from '@/database/useRowPick'
import { useVirtual } from '@/database/virtual'
import { dragPages } from '@/layout/drag'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { fuzzy } from '@/lib/util'
import { clickMode, openPage } from '@/store/nav'
import { archive, pageMenu, trash } from '@/store/pageMenu'
import { ancestors, listed, member, rec, treeIds, ws } from '@/store/records'
import { session } from '@/store/session'
import { isMobile, openMenu, panels, prefs } from '@/store/ui'
import { can, pageTitle, rootOf, sharedRoots } from '@/store/workspace'
import type { Page } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'

document.title = `${t('所有页面')} · Gotion`
const route = useRoute(), router = useRouter()
const place = computed({ get: () => String(route.query.in ?? 'all'), set: (v) => { void router.replace({ query: { ...route.query, in: v === 'all' ? undefined : v } }) } })
const who = computed({ get: () => String(route.query.who ?? ''), set: (v) => { void router.replace({ query: { ...route.query, who: v || undefined } }) } })
const q = ref(''), kind = ref(''), sort = ref<'at' | 'edited' | 'title' | 'where' | 'by'>('edited'), down = ref(true)
const recent = computed(() => new Map(ws.recents.map((r) => [r.page_id, r.visited_at]))), favs = computed(() => new Set(ws.favorites.map((f) => f.page_id))), mine = session.user!.id
const shared = computed(() => new Set(sharedRoots.value.map((p) => p.id)))
const places = computed(() => [['all', t('全部')], ['recent', t('最近访问')], ['fav', t('收藏')], ['by', t('我建的')], ['me', t('私人')], ...(shared.value.size ? [['shared', t('与我共享')]] : []), ...ws.teamspaces.map((x) => [`ts:${x.id}`, x.name])] as [string, string][])

interface Row { p: Page; root: Page; where: string }
const all = computed<Row[]>(() => [...treeIds].flatMap((id) => {
  const p = rec.get(id)
  if (!p || !listed(p)) return []
  const root = rootOf(id)!, home = shared.value.has(root.id) ? t('与我共享') : root.teamspace_id ? (ws.teamspaces.find((x) => x.id === root.teamspace_id)?.name ?? '') : t('私人')
  return [{ p, root, where: [home, ...ancestors(id).map(pageTitle)].join(' / ') }]
}))
const inPlace = ({ p, root }: Row, k: string) => (k === 'recent' ? recent.value.has(p.id) : k === 'fav' ? favs.value.has(p.id) : k === 'by' ? p.created_by === mine : k === 'shared' ? shared.value.has(root.id) : k === 'me' ? root.owner_id === mine : k.startsWith('ts:') ? root.teamspace_id === k.slice(3) && !shared.value.has(root.id) : true)
const rows = computed(() => {
  const s = q.value.trim(), k = place.value, l = all.value.filter((x) => inPlace(x, k) && (!who.value || x.p.created_by === who.value || x.p.updated_by === who.value) && (!kind.value || x.p.kind === kind.value) && (!s || fuzzy(s, pageTitle(x.p)) >= 0)), sign = down.value ? -1 : 1
  const name = (x: Row) => pageTitle(x.p), by = (x: Row) => member(x.p.created_by)?.name ?? ''
  return l.sort((a, b) => sign * (sort.value === 'edited' ? a.p.updated_at - b.p.updated_at : sort.value === 'at' ? (recent.value.get(a.p.id) ?? 0) - (recent.value.get(b.p.id) ?? 0) : sort.value === 'title' ? name(a).localeCompare(name(b), undefined, { numeric: true }) : sort.value === 'where' ? a.where.localeCompare(b.where) : by(a).localeCompare(by(b))))
})
watch(place, (k) => { sort.value = k === 'recent' ? 'at' : 'edited'; down.value = true }, { immediate: true })
function order(k: typeof sort.value) { if (sort.value === k) down.value = !down.value; else { sort.value = k; down.value = k === 'edited' || k === 'at' } }
const heads = computed(() => [['title', t('名称')], ['where', t('位置')], ['by', t('创建者')], [place.value === 'recent' ? 'at' : 'edited', place.value === 'recent' ? t('上次打开') : t('最近编辑')]] as [typeof sort.value, string][])

// ── 多选 ─────────────────────────────────────────────────
const { picked, pick, clear } = useRowPick(() => rows.value.map((x) => x.p.id))
watch([place, kind, q, who], clear)
const ids = computed(() => rows.value.map((x) => x.p.id).filter((x) => picked.value.has(x)))
const every = computed(() => !!rows.value.length && ids.value.length === rows.value.length)
const editable = computed(() => ids.value.every((x) => can(x, 'edit'))), movable = computed(() => ids.value.every((x) => can(x, 'full')))
/** 上级和下级都选中时只处理上级，下级会跟着走 */
const tops = () => ids.value.filter((x) => !ancestors(x).some((a) => picked.value.has(a.id)))
function act(fn: (l: string[]) => void) { const l = tops(); clear(); fn(l) }

const outer = ref<HTMLElement | null>(null), list = ref<HTMLElement | null>(null), H = computed(() => (isMobile.value ? 54 : 40))
const v = useVirtual({ count: () => rows.value.length, key: (i) => rows.value[i]!.p.id, size: () => H.value, el: list, scroller: () => outer.value })
</script>

<template>
  <div ref="outer" class="lib scroll">
    <div class="tb"><button v-if="isMobile" class="icon-btn" :aria-label="t('打开侧边栏')" @click="panels.sidebarMobile = true"><MenuIcon :size="19" /></button><button v-else-if="!prefs.sidebarOpen" class="icon-btn" :aria-label="t('展开侧边栏')" @click="prefs.sidebarOpen = true"><PanelLeft :size="17" /></button></div>
    <main>
      <h1>{{ t('所有页面') }}</h1>
      <div class="chips" role="tablist"><button v-for="[k, name] in places" :key="k" role="tab" :aria-selected="place === k" :class="{ on: place === k }" @click="place = k">{{ name }}</button></div>
      <div class="bar"><label class="find"><Search :size="15" class="dimmer" /><input v-model="q" class="input" :placeholder="t('按名称查找…')" :aria-label="t('按名称查找…')"></label><select v-model="kind" class="input sm" :aria-label="t('类型')"><option value="">{{ t('页面和数据库') }}</option><option value="page">{{ t('只看页面') }}</option><option value="database">{{ t('只看数据库') }}</option></select><select v-if="ws.members.length > 1 || who" v-model="who" class="input sm" :aria-label="t('谁建的或改的')"><option value="">{{ t('不限成员') }}</option><option v-for="m in ws.members" :key="m.id" :value="m.id">{{ m.name }}</option></select><span class="n dimmer">{{ t('{n} 项', { n: rows.length }) }}</span></div>
      <div class="r hd"><button class="check" :class="{ on: every, some: ids.length && !every }" role="checkbox" :aria-checked="every" :aria-label="t('全选')" @click="picked = new Set(every ? [] : rows.map((x) => x.p.id))"><Check v-if="every" :size="11" :stroke-width="3.2" /></button><button v-for="[k, name] in heads" :key="k" :class="['c-' + (k === 'at' ? 'edited' : k), { on: sort === k }]" @click="order(k)">{{ name }}<component :is="down ? ArrowDown : ArrowUp" v-if="sort === k" :size="12" /></button></div>
      <div ref="list" class="list" :style="{ height: v.total.value + 'px' }">
        <div v-for="(x, i) in rows.slice(v.range.value[0], v.range.value[1])" :key="x.p.id" class="r" :class="{ picked: picked.has(x.p.id) }" :data-page="x.p.id" :style="{ top: (v.range.value[0] + i) * H + 'px', height: H + 'px' }" draggable="true" @dragstart="dragPages(picked.has(x.p.id) ? tops() : [x.p.id], $event)" @click="picked.size ? pick(x.p.id, $event) : openPage(x.p.id, clickMode($event))" @contextmenu="openMenu($event, () => pageMenu(x.p.id))">
          <button class="check" :class="{ on: picked.has(x.p.id) }" role="checkbox" :aria-checked="picked.has(x.p.id)" :aria-label="t('选择这一行')" @click.stop="pick(x.p.id, $event)"><Check v-if="picked.has(x.p.id)" :size="11" :stroke-width="3.2" /></button>
          <button class="c-title" @click.stop="picked.size ? pick(x.p.id, $event) : openPage(x.p.id, clickMode($event))"><PageIcon :icon="x.p.icon" :kind="x.p.kind" :size="18" /><span class="ellipsis">{{ pageTitle(x.p) }}</span></button>
          <span class="c-where ellipsis" :title="x.where">{{ x.where }}</span>
          <span class="c-by"><Avatar v-if="member(x.p.created_by)" :user="member(x.p.created_by)!" :size="18" /><span class="ellipsis">{{ member(x.p.created_by)?.name ?? t('已离开的成员') }}</span></span>
          <span class="c-edited">{{ ago(place === 'recent' ? recent.get(x.p.id)! : x.p.updated_at) }}</span>
        </div>
      </div>
      <p v-if="!rows.length" class="none">{{ q || kind ? t('没有符合条件的页面') : t('这里还没有页面') }}</p>
    </main>
    <Teleport to="body"><div v-if="ids.length" class="bb" role="toolbar" :aria-label="t('批量操作')"><span class="n">{{ t('已选 {n} 项', { n: ids.length }) }}</span><button :disabled="!movable" @click="act((l) => { panels.move = l })"><CornerUpRight :size="15" />{{ t('移动') }}</button><button :disabled="!editable" @click="act((l) => archive(l))"><Archive :size="15" />{{ t('归档') }}</button><button class="del" :disabled="!editable" @click="act(trash)"><Trash2 :size="15" />{{ t('删除') }}</button><button :aria-label="t('取消选择')" @click="clear"><X :size="15" /></button></div></Teleport>
  </div>
</template>

<style scoped>
.lib { height: 100%; background: var(--bg); } .tb { height: 46px; padding: 9px 10px; position: absolute; } main { max-width: 1160px; margin: 0 auto; padding: 72px 48px 100px; } h1 { font-size: 30px; font-weight: 700; letter-spacing: -.02em; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 18px 0 14px; } .chips button { height: 32px; padding: 0 13px; border-radius: 16px; border: 1px solid var(--line-2); color: var(--fg-2); white-space: nowrap; } .chips button:hover { background: var(--bg-soft); } .chips .on { background: var(--accent-soft); border-color: transparent; color: var(--accent-text); font-weight: 600; }
.bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; } .find { position: relative; flex: 0 1 320px; } .find svg { position: absolute; left: 11px; top: 50%; translate: 0 -50%; } .find .input { width: 100%; padding-left: 33px; } .bar select { width: auto; padding-right: 28px; } .bar .n { margin-left: auto; font-size: 13px; }
.list { position: relative; }
.r { display: grid; grid-template-columns: 17px minmax(0, 2.2fr) minmax(0, 1.8fr) minmax(0, 1fr) 110px; align-items: center; gap: 14px; padding: 0 10px; border-bottom: 1px solid var(--line); } .list .r { position: absolute; left: 0; right: 0; cursor: pointer; } .list .r:hover { background: var(--bg-soft); } .list .picked, .list .picked:hover { background: var(--accent-soft); }
.hd { height: 34px; position: sticky; top: 0; z-index: 2; background: var(--bg); font-size: 13px; color: var(--fg-3); } .hd button:not(.check) { display: flex; align-items: center; gap: 5px; height: 100%; } .hd button:not(.check):hover, .hd .on:not(.check) { color: var(--fg); }
.check { width: 17px; height: 17px; border-radius: 4px; border: 1.5px solid var(--fg-4); display: grid; place-items: center; color: #fff; opacity: 0; } .r:hover .check, .check.on, .check.some, .check:focus-visible { opacity: 1; } .check.on { background: var(--accent); border-color: var(--accent); } .check.some { border-color: var(--accent); background: linear-gradient(var(--accent), var(--accent)) center / 9px 2px no-repeat; } @media (hover: none) { .check { opacity: 1; } }
.c-title { display: flex; align-items: center; gap: 9px; min-width: 0; font-weight: 500; text-align: left; } .c-where, .c-edited, .c-by { color: var(--fg-3); font-size: 13.5px; } .c-by { display: flex; align-items: center; gap: 7px; min-width: 0; }
.none { padding: 40px 0; text-align: center; color: var(--fg-3); }
.bb { position: fixed; bottom: 22px; left: 50%; translate: -50% 0; z-index: 40; display: flex; align-items: center; gap: 2px; padding: 5px; border-radius: var(--r-3); background: #2a2925; color: #f1efe6; box-shadow: var(--shadow-3); max-width: calc(100vw - 16px); overflow-x: auto; } .bb > button { display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 10px; border-radius: var(--r-2); white-space: nowrap; font-size: 13px; } .bb > button:hover:not(:disabled) { background: rgba(255, 255, 255, .12); } .bb > button:disabled { opacity: .4; } .bb .n { padding: 0 10px; font-size: 13px; font-weight: 600; white-space: nowrap; } .del { color: #f2a496; }
@media (max-width: 760px) { main { padding: 64px 16px 90px; } .chips { flex-wrap: nowrap; overflow-x: auto; margin: 16px -16px 12px; padding: 0 16px; scrollbar-width: none; } .bar .n { display: none; } .hd .c-where, .c-by, .hd .c-by { display: none !important; } .r { grid-template-columns: 17px minmax(0, 1fr) auto; gap: 2px 12px; padding: 0 4px; } .list .r { align-content: center; } .list .c-where { grid-area: 2 / 2 / 3 / 4; font-size: 12.5px; padding-left: 27px; } .list .check { grid-row: 1 / 3; } }
</style>
