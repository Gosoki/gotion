<script setup lang="ts">
import type { Editor } from '@tiptap/core'
import { CalendarDays, FilePlus2, FileText, UserRound } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { get } from '@/lib/api'
import { formatDate, parseNatural, type DateValue } from '@/lib/dates'
import { locale, t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { debounce, fuzzy } from '@/lib/util'
import { emojiContent, findEmojis } from '@/store/emojis'
import { ancestors, listed, rec, ws } from '@/store/records'
import { can, createPage, pageTitle } from '@/store/workspace'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import type { Member, Page } from '@/types'
import { useCtx } from './context'
import { newSubPage, slashItems, type SlashItem } from './slash'
import { closeSuggest, suggest } from './suggest'

interface Item { id: string; group: string; label: string; icon?: any; hint?: string; desc?: string; color?: string; page?: { icon?: string; kind: string }; user?: Member; emoji?: string; run: (e: Editor) => unknown }
const p = defineProps<{ editor: Editor }>()
const ctx = useCtx()
const mine = computed(() => (suggest.editor === p.editor ? suggest.kind : ''))
const at = ref(0), box = ref<HTMLElement | null>(null), pos = ref({ left: 0, top: 0, up: false })
const slash = computed(() => (mine.value === 'slash' ? slashItems(ctx) : []))
const remote = shallowRef<any[]>([])
const find = debounce(async (q: string) => { if (!ws.info) return; try { const r = await get(`/workspaces/${ws.info.id}/search?title_only=true&limit=12&q=${encodeURIComponent(q)}`); if (suggest.query.trim() === q) remote.value = r.results } catch { /* 离线时只用本地结果 */ } }, 160)
watch(() => suggest.query, (q) => { remote.value = []; if ((mine.value === 'mention' || mine.value === 'link') && q.trim()) find(q.trim()) })

const emojis = shallowRef<{ u: string; k: string; l: string }[]>([])
watch(mine, async (k) => {
  if (k !== 'emoji' || emojis.value.length) return
  const load = { zh: () => import('emojibase-data/zh/compact.json'), ja: () => import('emojibase-data/ja/compact.json'), en: () => import('emojibase-data/en/compact.json') }
  const [a, b] = await Promise.all([load[locale.value](), load.en()])
  const en = new Map((b.default as any[]).map((e) => [e.hexcode, `${e.label} ${(e.tags ?? []).join(' ')}`]))
  emojis.value = (a.default as any[]).filter((e) => e.group !== undefined && e.group !== 2).map((e) => ({ u: e.unicode, l: e.label, k: `${e.label} ${(e.tags ?? []).join(' ')} ${en.get(e.hexcode) ?? ''}`.toLowerCase() }))
}, { immediate: true })

const mention = (attrs: Record<string, unknown>) => (e: Editor) => e.commands.insertContent([{ type: 'mention', attrs }, { type: 'text', text: ' ' }])
const dateItem = (label: string, v: DateValue, remind?: string): Item => ({ id: 'd' + label, group: t('日期'), label, icon: CalendarDays, desc: formatDate(v, 'full'), run: mention({ kind: 'date', ...v, ...(remind ? { remind } : {}), uid: shortId() }) })
function pages(q: string): Item[] {
  const seen = new Set<string>(), out: { s: number; p: Page | any }[] = []
  for (const x of rec.values()) {
    if (!listed(x) || x.id === ctx.pageId) continue
    const s = q ? fuzzy(q, x.title) : ws.recents.findIndex((r) => r.page_id === x.id) >= 0 ? 50 - ws.recents.findIndex((r) => r.page_id === x.id) : -1
    if (s >= 0) { out.push({ s, p: x }); seen.add(x.id) }
  }
  out.sort((a, b) => b.s - a.s)
  for (const x of remote.value) if (!seen.has(x.id) && x.id !== ctx.pageId) out.push({ s: 0, p: x })
  return out.slice(0, q ? 8 : 5).map(({ p: x }) => ({ id: x.id, group: t('页面'), label: pageTitle(x), page: x, desc: ancestors(x.id).map(pageTitle).join(' / '), run: mine.value === 'link' && lineEmpty() ? (e: Editor) => e.commands.insertContent({ type: 'pageLink', attrs: { pageId: x.id } }) : mention({ kind: 'page', id: x.id }) }))
}
/** 独占一行的 [[ 变成页面块，夹在文字里则是行内提及 */
const lineEmpty = () => { const { $from } = p.editor.state.selection; return $from.parent.type.name === 'paragraph' && $from.parent.content.size === (suggest.range ? suggest.range.to - suggest.range.from : 0) }

const items = computed<Item[]>(() => {
  const q = suggest.query.trim()
  if (mine.value === 'slash') {
    const all = slash.value
    const wrap = (x: SlashItem): Item => ({ ...x, run: (e) => x.run(e, ctx) })
    if (!q) return all.filter((x) => !/^(color|bg)-/.test(x.id)).map(wrap)
    return all.map((x) => ({ x, s: Math.max(fuzzy(q, x.label), ...x.keys.split(' ').map((k) => { const s = fuzzy(q, k); return s > 40 ? s - 4 : -1 })) })).filter((o) => o.s > 24).sort((a, b) => b.s - a.s).slice(0, 14).map((o) => wrap(o.x))
  }
  if (mine.value === 'emoji') return [...findEmojis(q).map((e): Item => ({ id: e.url, group: t('表情'), label: e.name, emoji: e.url, run: (ed: Editor) => ed.commands.insertContent(emojiContent(e.url)) })), ...emojis.value.filter((e) => e.k.includes(q.toLowerCase())).slice(0, 24).map((e) => ({ id: e.u, group: t('表情'), label: e.l, emoji: e.u, run: (ed: Editor) => ed.commands.insertContent(e.u) }))]
  if (!mine.value) return []
  const out: Item[] = []
  if (mine.value === 'mention') {
    const n = q ? parseNatural(q) : null
    if (n) out.push(dateItem(q, n), { ...dateItem(t('提醒我：{when}', { when: q }), n, 'at'), id: 'remind' })
    else if (!q) out.push(dateItem(t('今天'), parseNatural('今天')!), dateItem(t('明天'), parseNatural('明天')!))
    out.push(...ws.members.map((m) => ({ m, s: q ? Math.max(fuzzy(q, m.name), fuzzy(q, m.email.split('@')[0]!)) : 1 })).filter((o) => o.s >= 0).sort((a, b) => b.s - a.s).slice(0, q ? 6 : 4).map(({ m }) => ({ id: m.id, group: t('成员'), label: m.name, user: m, icon: UserRound, run: mention({ kind: 'user', id: m.id, label: m.name }) })))
  }
  out.push(...pages(q))
  if (q && can(ctx.pageId, 'edit')) out.push({ id: 'new', group: t('新建'), label: t('新建子页面「{name}」', { name: q }), icon: FilePlus2, run: (e) => { if (lineEmpty()) newSubPage(e, ctx, q, false); else mention({ kind: 'page', id: createPage({ parent_id: ctx.pageId, title: q }) })(e) } })
  return out
})
watch(items, () => { at.value = 0 })
const grouped = computed(() => { const out: { name: string; items: { x: Item; i: number }[] }[] = []; items.value.forEach((x, i) => { const g = out.at(-1); if (g?.name === x.group) g.items.push({ x, i }); else out.push({ name: x.group, items: [{ x, i }] }) }); return out })

function pick(i: number) {
  const x = items.value[i], range = suggest.range, kind = mine.value
  if (!x || !range || !kind) return false
  const e = p.editor
  closeSuggest(e, kind)
  // 先删触发文字；空行保留，后面的命令据此判断是「替换」还是「插入」
  e.chain().focus().deleteRange(range).run()
  x.run(e)
  return true
}
function key(ev: KeyboardEvent): boolean {
  const n = items.value.length
  if (!n) return false
  if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { at.value = (at.value + (ev.key === 'ArrowDown' ? 1 : -1) + n) % n; void nextTick(() => box.value?.querySelector('.at')?.scrollIntoView({ block: 'nearest' })); return true }
  if (ev.key === 'Enter' || ev.key === 'Tab') return pick(at.value)
  return false
}
watch(mine, (k) => { suggest.onKey = k ? key : suggest.onKey }, { immediate: true })
watch([mine, () => suggest.query, items], async () => {
  if (!mine.value) return
  await nextTick()
  const r = suggest.rect?.()
  if (!r) return
  const h = box.value?.offsetHeight ?? 300, w = box.value?.offsetWidth ?? 300
  const up = r.bottom + h + 12 > innerHeight && r.top > innerHeight / 2
  pos.value = { left: Math.max(8, Math.min(r.left, innerWidth - w - 8)), top: up ? innerHeight - r.top + 6 : r.bottom + 6, up }
}, { flush: 'post' })
const out = (e: PointerEvent) => { if (mine.value && !box.value?.contains(e.target as Node)) closeSuggest(p.editor, mine.value) }
onMounted(() => addEventListener('pointerdown', out, true))
onBeforeUnmount(() => removeEventListener('pointerdown', out, true))
</script>

<template>
  <Teleport to="body">
    <div v-if="mine && (items.length || mine === 'slash')" ref="box" class="sm scroll" :class="{ grid: mine === 'emoji' }" :style="{ left: pos.left + 'px', [pos.up ? 'bottom' : 'top']: pos.top + 'px' }" @pointerdown.prevent>
      <template v-if="mine === 'emoji'"><button v-for="(x, i) in items" :key="x.id" class="em" :class="{ at: at === i }" :title="x.label" @click="pick(i)"><PageIcon :icon="x.emoji" :size="24" /></button></template>
      <template v-else>
        <section v-for="g in grouped" :key="g.name + g.items[0]!.i">
          <h5>{{ g.name }}</h5>
          <button v-for="{ x, i } in g.items" :key="x.id" class="it" :class="{ at: at === i }" @pointermove="at = i" @click="pick(i)">
            <span class="ic"><Avatar v-if="x.user" :user="x.user" :size="20" /><PageIcon v-else-if="x.page" :icon="x.page.icon" :kind="x.page.kind" :size="18" /><span v-else-if="x.color" class="sw" :style="{ background: x.color }" /><component :is="x.icon ?? FileText" v-else :size="18" :stroke-width="1.7" /></span>
            <span class="tx"><span class="ellipsis">{{ x.label }}</span><small v-if="x.desc" class="ellipsis">{{ x.desc }}</small></span>
            <span v-if="x.hint" class="kbd">{{ x.hint }}</span>
          </button>
        </section>
        <div v-if="!items.length" class="none">{{ t('没有匹配的命令') }}</div>
      </template>
    </div>
  </Teleport>
</template>

<style scoped>
.sm { position: fixed; z-index: 58; width: 316px; max-height: 360px; padding: 5px; background: var(--bg-raise); border-radius: var(--r-3); box-shadow: var(--shadow-2); font: 14px var(--font); }
h5 { margin: 0; padding: 8px 8px 3px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.it { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 32px; padding: 4px 8px; border-radius: var(--r-2); }
.at { background: var(--bg-hover); }
.ic { width: 22px; display: grid; place-items: center; color: var(--fg-2); }
.tx { flex: 1; min-width: 0; display: flex; flex-direction: column; }
small { color: var(--fg-3); font-size: 12px; }
.sw { width: 18px; height: 18px; border-radius: 5px; border: 1px solid var(--line); }
.none { padding: 12px; color: var(--fg-3); text-align: center; }
.grid { display: grid; grid-template-columns: repeat(8, 1fr); }
.em { height: 36px; display: grid; place-items: center; font-size: 21px; border-radius: var(--r-2); }
</style>
