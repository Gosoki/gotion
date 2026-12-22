<script setup lang="ts">
/** 搜索与命令合一：输入即搜页面标题（本地瞬时）与全文（服务端），输入 > 只看命令。 */
import { Archive, ArrowUpDown, CalendarDays, CornerDownLeft, FilePlus2, FileType, Search, Sparkles, Type, User, X } from '@lucide/vue'
import { computed, nextTick, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { get } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { debounce, fuzzy, keyLabel, mod } from '@/lib/util'
import { commands, type Command } from '@/store/commands'
import { currentPageId, openPage } from '@/store/nav'
import { ancestors, listed, member, rec, ws } from '@/store/records'
import { session } from '@/store/session'
import { isMobile, openMenu, panels } from '@/store/ui'
import { can, createPage, pageTitle } from '@/store/workspace'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'
import VerifiedBadge from '@/ui/VerifiedBadge.vue'
import PagePreview from '@/ui/PagePreview.vue'

const p = defineProps<{ commands: boolean }>()
const emit = defineEmits<{ close: [] }>()
interface Hit { id: string; title: string; icon?: string; kind?: string; path: string; snippet?: string; at?: number }
type Row = { key: string; group?: string } & ({ hit: Hit } | { cmd: Command } | { create: string } | { ask: string })
const q = ref(p.commands ? '>' : ''), at = ref(0), busy = ref(false), remote = shallowRef<any[]>([]), list = ref<HTMLElement | null>(null), input = ref<HTMLInputElement | null>(null)
const f = reactive<{ title_only: boolean; archived: boolean; kind: string; created_by: string; days: number; sort: string }>({ title_only: false, archived: false, kind: '', created_by: '', days: 0, sort: 'best' })
const filtered = computed(() => f.title_only || f.archived || f.kind || f.created_by || f.days || f.sort !== 'best')
const onlyCmd = computed(() => q.value.startsWith('>')), text = computed(() => (onlyCmd.value ? q.value.slice(1) : q.value).trim())
const all = commands()

let ctl: AbortController | undefined
const search = debounce(async () => {
  ctl?.abort(); ctl = new AbortController()
  const s = new URLSearchParams({ q: text.value, sort: f.sort, limit: '40' })
  if (f.title_only) s.set('title_only', 'true')
  if (f.archived) s.set('archived', 'true')
  if (f.kind) s.set('kind', f.kind)
  if (f.created_by) s.set('created_by', f.created_by)
  if (f.days) s.set('days', String(f.days))
  try { remote.value = (await get(`/workspaces/${ws.info!.id}/search?${s}`, { signal: ctl.signal })).results; busy.value = false } catch (e) { if ((e as Error).name !== 'AbortError') busy.value = false }
}, 130)
watch([text, f], () => { at.value = 0; remote.value = []; ctl?.abort(); if (!onlyCmd.value && (text.value || filtered.value)) { busy.value = true; search() } else { search.cancel(); busy.value = false } })

const pathOf = (id: string) => ancestors(id).map(pageTitle).join(' / ') || pageTitle(rec.get(rec.get(id)?.db_id ?? '')).replace(t('无标题'), '')
const hitOf = (id: string): Hit | null => { const x = rec.get(id); return x && !x.trashed_at ? { id, title: pageTitle(x), icon: x.icon, kind: x.kind, path: pathOf(id), at: x.updated_at } : null }
const rows = computed<Row[]>(() => {
  const s = text.value, out: Row[] = []
  const cmds = (n: number) => all.map((c) => ({ c, s: s ? Math.max(fuzzy(s, c.label), fuzzy(s, c.words ?? '') - 12) : 1 })).filter((x) => x.s > (s ? 12 : 0)).sort((a, b) => (s ? b.s - a.s : 0)).slice(0, n)
  if (onlyCmd.value) { for (const { c } of cmds(80)) out.push({ key: c.id, cmd: c, group: s ? t('命令') : c.group }); return out }
  if (!s && !filtered.value) {
    for (const r of ws.recents.filter((x) => x.page_id !== currentPageId.value).slice(0, 9)) { const h = hitOf(r.page_id); if (h) out.push({ key: h.id, hit: h, group: t('最近访问') }) }
    for (const c of all.filter((x) => ['new', 'tpl', 'import', 'link', 'move', 'theme'].includes(x.id))) out.push({ key: c.id, cmd: c, group: t('常用操作') })
    return out
  }
  const seen = new Set<string>()
  if (!filtered.value) {
    const local = [...rec.values()].filter((x) => listed(x)).map((x) => ({ x, s: fuzzy(s, x.title) })).filter((o) => o.s > 14).sort((a, b) => b.s - a.s || b.x.updated_at - a.x.updated_at).slice(0, 12)
    for (const { x } of local) { seen.add(x.id); const r = remote.value.find((y) => y.id === x.id); out.push({ key: x.id, hit: { ...hitOf(x.id)!, snippet: r?.snippet }, group: t('页面') }) }
  }
  for (const r of remote.value) if (!seen.has(r.id)) out.push({ key: r.id, hit: { id: r.id, title: r.title || t('无标题'), icon: r.icon, kind: r.kind, path: r.path.map((x: any) => x.title || t('无标题')).join(' / '), snippet: r.snippet, at: r.updated_at }, group: t('页面') })
  if (!filtered.value) {
    if (s && session.ai) out.push({ key: '?', ask: s, group: 'AI' })
    for (const { c } of cmds(5)) out.push({ key: c.id, cmd: c, group: t('命令') })
    if (s) out.push({ key: '+', create: s, group: t('新建') })
  }
  return out
})
const cur = computed(() => rows.value[at.value]), preview = computed(() => (!isMobile.value && cur.value && 'hit' in cur.value ? cur.value.hit.id : ''))
const shownPreview = ref('')
watch(preview, debounce((v: string) => { shownPreview.value = v }, 160), { immediate: true })
watch(at, () => nextTick(() => list.value?.querySelector('.on')?.scrollIntoView({ block: 'nearest' })))
function go(r: Row | undefined, e?: MouseEvent | KeyboardEvent) {
  if (!r) return
  emit('close')
  if ('cmd' in r) void nextTick(() => r.cmd.run())
  else if ('ask' in r) panels.ask = r.ask
  else if ('create' in r) openPage(createPage({ title: r.create, ...(e?.shiftKey && currentPageId.value && can(currentPageId.value, 'edit') ? { parent_id: currentPageId.value } : {}) }))
  else openPage(r.hit.id, e && mod(e) ? 'tab' : e?.altKey ? 'side' : 'full')
}
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  const n = rows.value.length
  if (e.key === 'ArrowDown' || (e.ctrlKey && e.key === 'n')) at.value = n ? (at.value + 1) % n : 0
  else if (e.key === 'ArrowUp' || (e.ctrlKey && e.key === 'p')) at.value = n ? (at.value - 1 + n) % n : 0
  else if (e.key === 'Enter') go(cur.value, e)
  else if (e.key === 'Backspace' && !q.value && filtered.value) Object.assign(f, { title_only: false, archived: false, kind: '', created_by: '', days: 0, sort: 'best' })
  else return
  e.preventDefault()
}
onMounted(() => input.value?.focus())
/** 片段里高亮查询词：split 带捕获组时奇数位就是命中 */
const marks = (s: string) => { const w = text.value.split(/\s+/).filter(Boolean).map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')); return w.length ? s.split(new RegExp(`(${w.join('|')})`, 'gi')) : [s] }
const kinds = () => [{ id: '', n: t('全部类型') }, { id: 'page', n: t('页面') }, { id: 'database', n: t('数据库') }, { id: 'row', n: t('数据库条目') }]
const spans = () => [{ id: 0, n: t('不限时间') }, { id: 1, n: t('今天编辑过') }, { id: 7, n: t('最近 7 天') }, { id: 30, n: t('最近 30 天') }, { id: 365, n: t('最近一年') }]
const sorts = () => [{ id: 'best', n: t('最相关') }, { id: 'updated', n: t('最近编辑') }, { id: 'created', n: t('最近创建') }]
</script>

<template>
  <Dialog bare :title="t('搜索')" :width="shownPreview ? 940 : 660" @close="emit('close')">
    <div class="cp">
      <div class="top"><Search :size="18" class="dimmer" /><input ref="input" v-model="q" autofocus :placeholder="t('搜索页面、正文和命令…  输入 > 只看命令')" role="combobox" aria-expanded="true" :aria-activedescendant="'pr-' + at" @keydown="key"><span v-if="busy" class="spinner" /><button v-if="q" class="icon-btn sm" :aria-label="t('清除')" @click="q = ''; input?.focus()"><X :size="15" /></button></div>
      <div v-if="!onlyCmd" class="fs">
        <button :class="{ on: f.title_only }" @click="f.title_only = !f.title_only"><Type :size="13" />{{ t('仅标题') }}</button>
        <button :class="{ on: f.kind }" @click="openMenu($event, kinds().map((k) => ({ label: k.n, checked: f.kind === k.id, run: () => { f.kind = k.id } })))"><FileType :size="13" />{{ kinds().find((k) => k.id === f.kind)!.n }}</button>
        <button :class="{ on: f.created_by }" @click="openMenu($event, [{ label: t('任何人'), checked: !f.created_by, run: () => { f.created_by = '' } }, ...ws.members.map((m) => ({ label: m.name, checked: f.created_by === m.id, run: () => { f.created_by = m.id } }))], { search: true })"><User :size="13" />{{ f.created_by ? member(f.created_by)?.name : t('创建者') }}</button>
        <button :class="{ on: f.days }" @click="openMenu($event, spans().map((k) => ({ label: k.n, checked: f.days === k.id, run: () => { f.days = k.id } })))"><CalendarDays :size="13" />{{ spans().find((k) => k.id === f.days)!.n }}</button>
        <button :class="{ on: f.archived }" @click="f.archived = !f.archived"><Archive :size="13" />{{ t('含已归档') }}</button>
        <button :class="{ on: f.sort !== 'best' }" @click="openMenu($event, sorts().map((k) => ({ label: k.n, checked: f.sort === k.id, run: () => { f.sort = k.id } })))"><ArrowUpDown :size="13" />{{ sorts().find((k) => k.id === f.sort)!.n }}</button>
      </div>
      <div class="main">
        <div ref="list" class="ls scroll" role="listbox">
          <template v-for="(r, i) in rows" :key="r.key"><div v-if="r.group && r.group !== rows[i - 1]?.group" class="section-title g">{{ r.group }}</div>
            <button :id="'pr-' + i" role="option" :aria-selected="at === i" class="r" :class="{ on: at === i }" @pointermove="at = i" @click="go(r, $event)">
              <template v-if="'hit' in r"><PageIcon :icon="r.hit.icon" :kind="r.hit.kind" :size="19" /><span class="grow"><span class="ti"><b class="ellipsis">{{ r.hit.title }}</b><VerifiedBadge :of="rec.get(r.hit.id)?.settings" :size="14" /><small v-if="r.hit.path" class="ellipsis">{{ r.hit.path }}</small></span><span v-if="r.hit.snippet" class="sn"><template v-for="(m, j) in marks(r.hit.snippet)" :key="j"><mark v-if="j % 2">{{ m }}</mark><template v-else>{{ m }}</template></template></span></span><small v-if="r.hit.at && at !== i">{{ ago(r.hit.at) }}</small><CornerDownLeft v-else :size="14" class="dimmer" /></template>
              <template v-else-if="'cmd' in r"><component :is="r.cmd.icon" :size="17" class="ci" /><span class="grow ellipsis">{{ r.cmd.label }}</span><span class="kbd">{{ r.cmd.hint }}</span></template>
              <template v-else-if="'ask' in r"><Sparkles :size="17" class="ci" /><span class="grow ellipsis">{{ t('问 AI：{q}', { q: r.ask }) }}</span></template>
              <template v-else><FilePlus2 :size="17" class="ci" /><span class="grow ellipsis">{{ t('新建页面「{name}」', { name: r.create }) }}</span></template>
            </button>
          </template>
          <div v-if="!rows.length && !busy" class="empty"><span>{{ t('没有找到匹配的内容') }}</span></div>
        </div>
        <div v-if="shownPreview && preview" class="pre scroll"><PagePreview :id="shownPreview" /></div>
      </div>
      <footer v-if="!isMobile"><span><kbd>↑↓</kbd>{{ t('选择') }}</span><span><kbd>↵</kbd>{{ t('打开') }}</span><span><kbd>{{ keyLabel('alt+enter') }}</kbd>{{ t('侧边打开') }}</span><span><kbd>{{ keyLabel('mod+enter') }}</kbd>{{ t('新标签页') }}</span><span><kbd>&gt;</kbd>{{ t('命令') }}</span></footer>
    </div>
  </Dialog>
</template>

<style scoped>
.cp { display: flex; flex-direction: column; height: min(600px, 78vh); min-height: 0; }
.top { display: flex; align-items: center; gap: 11px; padding: 0 18px; height: 54px; flex: none; } .top input { flex: 1; min-width: 0; border: 0; background: none; font-size: 17px; }
.fs { display: flex; gap: 6px; padding: 0 16px 10px; overflow-x: auto; scrollbar-width: none; flex: none; } .fs button { display: flex; align-items: center; gap: 5px; height: 25px; padding: 0 9px; border-radius: 13px; border: 1px solid var(--line-2); font-size: 12.5px; color: var(--fg-2); white-space: nowrap; } .fs button:hover { background: var(--bg-hover); } .fs .on { background: var(--accent-soft); color: var(--accent-text); border-color: transparent; }
.main { flex: 1; min-height: 0; display: flex; border-top: 1px solid var(--line); } .ls { flex: 1; min-width: 0; padding: 6px 8px 10px; } .pre { width: 340px; flex: none; border-left: 1px solid var(--line); background: var(--bg-soft); }
.g { padding: 10px 10px 4px; }
.r { display: flex; align-items: center; gap: 11px; width: 100%; min-height: 40px; padding: 6px 10px; border-radius: var(--r-2); scroll-margin: 34px 0 8px; } .r.on { background: var(--bg-hover); } .r small { color: var(--fg-3); font-size: 12px; white-space: nowrap; } .ci { color: var(--fg-2); margin: 0 1px; }
.ti { display: flex; align-items: baseline; gap: 9px; } .ti b { font-weight: 500; flex-shrink: 0; max-width: 70%; } .sn { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-size: 12.5px; color: var(--fg-2); } mark { background: var(--b-yellow); color: inherit; font-weight: 600; border-radius: 2px; }
footer { display: flex; gap: 18px; padding: 9px 18px; border-top: 1px solid var(--line); font-size: 12px; color: var(--fg-3); flex: none; } footer span { display: flex; align-items: center; gap: 6px; } kbd { font: 500 11px var(--font); background: var(--bg-hover); border-radius: 4px; padding: 1px 5px; }
@media (max-width: 760px) { .cp { height: 88dvh; } .top input { font-size: 16px; } }
</style>
