<script setup lang="ts">
/** 首页：接着做、我的任务、提醒、最近更新。 */
import { AlarmClock, CalendarClock, Check, CircleCheckBig, Database, FilePlus2, LayoutTemplate, Upload, Menu as MenuIcon, PanelLeft } from '@lucide/vue'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { get } from '@/lib/api'
import { ago, diffDays, fmt, formatDate, formatStamp, parseDate } from '@/lib/dates'
import { t } from '@/lib/i18n'
import CaptureBox from '@/layout/CaptureBox.vue'
import { coverStyle } from '@/page/covers'
import { thumb } from '@/store/files'
import { clickMode, openPage } from '@/store/nav'
import { pageMenu } from '@/store/pageMenu'
import { isLocked, listed, member, putPage, rec, ws } from '@/store/records'
import { session } from '@/store/session'
import { onConnected } from '@/store/socket'
import { commit } from '@/store/tx'
import { isMobile, openMenu, panels, prefs, toast } from '@/store/ui'
import { createPage, databaseOp, pageTitle } from '@/store/workspace'
import type { Page, Prop } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'

const data = ref<{ tasks: string[]; props: Record<string, Prop[]>; databases: Record<string, string>; reminders: { page_id: string; remind_at: number; title: string; icon?: string }[] } | null>(null)
const load = async () => { try { const r = await get(`/workspaces/${ws.info!.id}/home`); for (const x of r.tasks as Page[]) if (!rec.has(x.id) || rec.get(x.id)!.updated_at < x.updated_at) putPage(x); data.value = { ...r, tasks: r.tasks.map((x: Page) => x.id) } } catch { /* 离线：只显示最近 */ } }
document.title = 'Gotion'
let off = () => {}
onMounted(() => { void load(); off = onConnected((again) => { if (again) void load() }) })
onUnmounted(() => off())

const hour = new Date().getHours(), hello = computed(() => { const g = hour < 5 ? t('夜深了') : hour < 11 ? t('早上好') : hour < 14 ? t('中午好') : hour < 18 ? t('下午好') : t('晚上好'); return session.user ? t('{g}，{name}', { g, name: session.user.name }) : g })
const recents = computed(() => ws.recents.map((r) => ({ p: rec.get(r.page_id), at: r.visited_at })).filter((x): x is { p: Page; at: number } => !!x.p && !x.p.trashed_at).slice(0, 10))
const updated = computed(() => [...rec.values()].filter((p) => listed(p) && p.updated_by !== session.user?.id).sort((a, b) => b.updated_at - a.updated_at).slice(0, 7))

// ── 我的任务 ─────────────────────────────────────────────
interface Task { row: Page; db: string; st?: Prop; cb?: Prop; due?: any; done: boolean; bucket: number }
const kept = reactive(new Set<string>())
const tasks = computed<Task[]>(() => (data.value?.tasks ?? []).flatMap((id) => {
  const row = rec.get(id)
  if (!row || row.trashed_at) return []
  const ps = data.value!.props[row.db_id!] ?? [], st = ps.find((x) => x.type === 'status'), cb = st ? undefined : ps.find((x) => x.type === 'checkbox'), dp = ps.find((x) => x.type === 'date'), due = dp ? row.props?.[dp.id] : undefined
  const o = st?.config.options?.find((x: any) => x.id === row.props?.[st.id]), done = st ? o?.group === 'done' : cb ? !!row.props?.[cb.id] : false
  const n = due?.start ? diffDays(new Date(), parseDate(due.end ?? due.start)) : null
  return done && !kept.has(id) ? [] : [{ row, db: row.db_id!, st, cb, due, done, bucket: n === null ? 4 : n < 0 ? 0 : n === 0 ? 1 : n < 7 ? 2 : 3 }]
}).sort((a, b) => a.bucket - b.bucket || String(a.due?.start ?? '').localeCompare(String(b.due?.start ?? ''))))
const NAMES = () => [t('已逾期'), t('今天'), t('7 天内'), t('以后'), t('没有日期')]
const groups = computed(() => NAMES().map((name, i) => ({ name, i, list: tasks.value.filter((x) => x.bucket === i) })).filter((g) => g.list.length))
function toggle(x: Task) {
  const to = (g: string) => x.st!.config.options.find((o: any) => (o.group ?? 'todo') === g)?.id ?? null, set = x.st ? { [x.st.id]: x.done ? to('todo') : to('done') } : { [x.cb!.id]: x.done ? null : true }
  if (isLocked((x.st ?? x.cb)!)) { toast(t('「{name}」只有能改结构的人能改', { name: (x.st ?? x.cb)!.name })); return }
  kept.add(x.row.id)  // 勾完先留在原地，方便反悔；下次打开首页才消失
  void commit({ op: 'page.props', id: x.row.id, set }, { label: t('更改任务状态') })
}
const newDb = () => { const o = databaseOp(); void commit(o, { label: t('新建数据库') }); openPage(o.id) }
const empty = computed(() => recents.value.length < 2 && !tasks.value.length)
</script>

<template>
  <div class="home scroll">
    <div class="tb"><button v-if="isMobile" class="icon-btn" :aria-label="t('打开侧边栏')" @click="panels.sidebarMobile = true"><MenuIcon :size="19" /></button><button v-else-if="!prefs.sidebarOpen" class="icon-btn" :aria-label="t('展开侧边栏')" @click="prefs.sidebarOpen = true"><PanelLeft :size="17" /></button></div>
    <main>
      <header><h1>{{ hello }}</h1><p>{{ fmt(new Date(), { month: 'long', day: 'numeric', weekday: 'long' }) }}</p></header>
      <CaptureBox class="jot" />
      <div class="qa"><button @click="openPage(createPage())"><FilePlus2 :size="17" />{{ t('新页面') }}</button><button @click="newDb"><Database :size="17" />{{ t('新数据库') }}</button><button @click="panels.templates = {}"><LayoutTemplate :size="17" />{{ t('从模板开始') }}</button><button @click="panels.importer = {}"><Upload :size="17" />{{ t('导入') }}</button></div>
      <section v-if="recents.length"><h2>{{ t('最近访问') }}</h2>
        <div class="cards"><button v-for="{ p, at } in recents" :key="p.id" class="card" @click="openPage(p.id, clickMode($event))" @contextmenu="openMenu($event, () => pageMenu(p.id))"><span class="cv" :class="{ none: !p.cover }" :style="p.cover ? coverStyle(/^[gp]:/.test(p.cover) ? p.cover : thumb(p.cover, 260), p.settings?.cover_pos) : undefined" /><span class="ic"><PageIcon :icon="p.icon" :kind="p.kind" :size="26" /></span><b>{{ pageTitle(p) }}</b><small>{{ ago(at) }}</small></button></div>
      </section>
      <div class="cols">
        <section class="tasks"><h2>{{ t('我的任务') }}<small v-if="tasks.length">{{ tasks.filter((x) => !x.done).length }}</small></h2>
          <div v-if="!data" class="col"><div v-for="i in 3" :key="i" class="skeleton" style="height: 30px" /></div>
          <template v-for="g in groups" :key="g.i"><h3 :class="{ late: g.i === 0 }">{{ g.name }}</h3><div v-for="x in g.list" :key="x.row.id" class="tk" :class="{ done: x.done }"><button v-if="x.st || x.cb" class="ck" :aria-label="x.done ? t('标为未完成') : t('标为已完成')" @click="toggle(x)"><Check v-if="x.done" :size="12" :stroke-width="3" /></button><button class="grow tl" @click="openPage(x.row.id, clickMode($event, 'side'))"><span class="ellipsis">{{ pageTitle(x.row) }}</span><small class="ellipsis">{{ data!.databases[x.db] || t('未命名数据库') }}</small></button><span v-if="x.due" class="du" :class="{ late: g.i === 0 && !x.done }">{{ formatDate({ start: x.due.start, end: x.due.end }, 'relative') }}</span></div></template>
          <div v-if="data && !tasks.length" class="no"><CircleCheckBig :size="26" :stroke-width="1.4" /><span>{{ t('在任意数据库的「人员」属性里选上自己，任务就会汇总到这里。') }}</span></div>
        </section>
        <div class="side">
          <section v-if="data?.reminders.length"><h2>{{ t('即将提醒') }}</h2><button v-for="r in data.reminders.slice(0, 6)" :key="r.page_id + r.remind_at" class="li" @click="openPage(r.page_id, clickMode($event))"><AlarmClock :size="16" class="dimmer" /><span class="grow ellipsis">{{ r.title || t('无标题') }}</span><small>{{ formatStamp(r.remind_at) }}</small></button></section>
          <section v-if="updated.length"><h2>{{ t('团队最近更新') }}</h2><button v-for="p in updated" :key="p.id" class="li" @click="openPage(p.id, clickMode($event))"><PageIcon :icon="p.icon" :kind="p.kind" :size="17" /><span class="grow ellipsis">{{ pageTitle(p) }}</span><Avatar :user="member(p.updated_by)" :size="18" /><small>{{ ago(p.updated_at) }}</small></button></section>
          <section v-if="empty" class="tips"><h2>{{ t('从这里开始') }}</h2><p><CalendarClock :size="16" />{{ t('先用一个模板试试，或者把 Notion 导出的 ZIP 拖进「导入」。') }}</p></section>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.home { height: 100%; background: var(--bg); } .tb { height: 46px; padding: 9px 10px; position: absolute; } main { max-width: 1060px; margin: 0 auto; padding: 72px 48px 80px; } h1 { font-size: 30px; font-weight: 700; letter-spacing: -.02em; } header p { color: var(--fg-3); margin-top: 3px; font-size: 15px; }
.jot { margin-top: 22px; } .qa { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 34px; } .qa button { display: flex; align-items: center; gap: 8px; height: 36px; padding: 0 14px; border-radius: var(--r-3); border: 1px solid var(--line-2); font-weight: 500; transition: background .12s; } .qa button:hover { background: var(--bg-soft); } .qa svg { color: var(--accent-text); }
section { margin-bottom: 36px; } h2 { font-size: 13px; font-weight: 600; color: var(--fg-3); margin-bottom: 11px; display: flex; gap: 7px; } h2 small { font-weight: 500; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(158px, 1fr)); gap: 13px; } .cards .card:nth-child(n + 6) { display: none; } @media (min-width: 1500px) { .cards .card:nth-child(n + 6) { display: block; } } .card { position: relative; height: 142px; border-radius: var(--r-3); box-shadow: 0 0 0 1px var(--line); overflow: hidden; padding: 62px 13px 0; transition: box-shadow .15s, transform .15s var(--ease); } .card:hover { box-shadow: var(--shadow-2); transform: translateY(-1px); } .cv { position: absolute; inset: 0 0 auto; height: 46px; } .cv.none { background: var(--bg-soft); } .ic { position: absolute; top: 31px; left: 12px; } .card b { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-weight: 550; line-height: 1.4; min-height: 40px; } .card small { position: absolute; left: 13px; bottom: 11px; color: var(--fg-3); font-size: 12px; }
.cols { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 44px; } h3 { font-size: 12.5px; font-weight: 600; color: var(--fg-2); margin: 14px 0 3px; } h3.late, .du.late { color: var(--danger); }
.tk { display: flex; align-items: center; gap: 11px; min-height: 38px; border-bottom: 1px solid var(--line); } .ck { width: 17px; height: 17px; border-radius: 50%; border: 1.6px solid var(--fg-3); display: grid; place-items: center; color: #fff; flex: none; } .ck:hover { border-color: var(--accent); background: var(--accent-soft); } .done .ck { background: var(--accent); border-color: var(--accent); } .done .tl > span { text-decoration: line-through; color: var(--fg-3); } .tl { display: flex; align-items: baseline; gap: 10px; padding: 8px 0; } .tl > span { font-weight: 500; } .tl small { color: var(--fg-3); flex-shrink: 2; } .tl:hover > span { color: var(--accent-text); } .du { font-size: 12.5px; color: var(--fg-3); white-space: nowrap; }
.no { display: flex; align-items: center; gap: 14px; padding: 18px; background: var(--bg-soft); border-radius: var(--r-3); color: var(--fg-2); } .li { display: flex; align-items: center; gap: 10px; width: calc(100% + 16px); margin: 0 -8px; height: 34px; padding: 0 8px; border-radius: var(--r-2); } .li:hover { background: var(--bg-hover); } .li small { color: var(--fg-3); font-size: 12px; white-space: nowrap; } .tips p { display: flex; gap: 10px; color: var(--fg-2); }
@media (max-width: 900px) { .cols { grid-template-columns: 1fr; gap: 0; } } @media (max-width: 760px) { main { padding: 64px 18px 60px; } .cards { display: flex; overflow-x: auto; margin: 0 -18px; padding: 2px 18px; scrollbar-width: none; } .cards .card, .cards .card:nth-child(n + 6) { display: block; flex: 0 0 146px; } .qa { display: grid; grid-template-columns: 1fr 1fr; } .qa button { height: auto; min-height: 40px; padding: 6px 12px; text-align: left; line-height: 1.25; } .qa svg { flex: none; } }
</style>
