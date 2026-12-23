<script setup lang="ts">
/** 页脚：正文没有引用到的子页面（保证删掉链接后子页面不会「失踪」）+ 谁链接到了这里（正文、表格里的链接都算），按来源的表归组 + 文字里写到了这里的名字却没链接的地方，点一下就链接过来。 */
import { Link2, Merge, Unlink2 } from '@lucide/vue'
import { computed, onUnmounted, ref, watch } from 'vue'
import { nameKey } from '@/database/twins'
import { get, post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { router } from '@/router'
import { hoverCard } from '@/editor/hovercard'
import { clickMode, openPage, peek } from '@/store/nav'
import { dbRows, dbs, kids, listed, rec, ws } from '@/store/records'
import { onMessage } from '@/store/socket'
import { absorb, commit } from '@/store/tx'
import { panels, toastError } from '@/store/ui'
import { session } from '@/store/session'
import { can, page, pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'

const p = defineProps<{ id: string; referenced: Set<string> | null; count: number }>()
const loose = computed(() => (p.referenced ? kids(p.id).filter((c) => !p.referenced!.has(c.id)) : []))
interface Link { page: Page; via: string[]; text?: [string, string, string] }
const open = ref(true), links = ref<Link[] | null>(null)
async function load() { const id = p.id, r = await get(`/pages/${id}/backlinks`).catch(() => null); if (id === p.id && r) links.value = r }
watch(() => [p.id, p.count] as const, ([id, n], old) => { if (id !== old?.[0]) links.value = null; if (n) void load() }, { immediate: true })
/** 同一张表里的同名条目：多半是随手又记了一条 */
const me = computed(() => rec.get(p.id))
const same = computed(() => { const r = me.value, d = r?.db_id && listed(r) && r.title.trim() && can(r.db_id, 'content') ? dbs.get(r.db_id) : null; if (!d) return []; const k = nameKey(r!.title); return dbRows(d).filter((x) => x.id !== r!.id && listed(x) && nameKey(x.title) === k).map((x) => x.id) })
const total = computed(() => links.value?.length ?? p.count)
interface Mention { page: Page; prop: { id: string; name: string; linked: string } | null; can: boolean; text: [string, string, string] }
const loosely = ref<Mention[]>([]), show = ref(false), busy = ref(false)
const able = computed(() => loosely.value.filter((m) => m.can))
let wait: ReturnType<typeof setTimeout> | undefined
/** 要全文查一遍，等页面显示稳了再查；改名之后重新查 */
async function look() { const id = p.id, r = await get(`/pages/${id}/mentions`).catch(() => null); if (id === p.id && r) loosely.value = r }
const lookSoon = (ms: number) => { clearTimeout(wait); wait = setTimeout(look, ms) }
watch(() => [p.id, rec.get(p.id)?.title] as const, ([id], old) => { if (id !== old?.[0]) { loosely.value = []; show.value = false } if (session.user) lookSoon(old ? 1500 : 600) }, { immediate: true })
async function link(list: Mention[]) {
  busy.value = true
  try {
    for (const m of list) {
      if (m.prop) {
        const now = rec.get(m.page.id)
        if (now?.props && now.props[m.prop.id] !== m.page.props?.[m.prop.id]) continue  // 列出来之后又被改过：重新查
        if (!now?.props) absorb({ pages: [m.page] })
        if (!(await commit({ op: 'page.props', id: m.page.id, set: { [m.prop.id]: m.prop.linked } }, { label: t('链接到这里') }))) continue
      } else await post(`/pages/${m.page.id}/link-mention`, { target: p.id })
      loosely.value = loosely.value.filter((x) => x !== m)
    }
  } catch (e) { toastError(e) }
  busy.value = false
  void load()
  void look()
}
onUnmounted(() => clearTimeout(wait))
onUnmounted(onMessage((m) => { if (m.type === 'links' && m.targets.includes(p.id)) { void load(); lookSoon(1500) } }))
const groups = computed(() => {
  const by = new Map<string, { id: string; name: string; icon?: string | null; list: Link[] }>()
  for (const x of links.value ?? []) {
    const k = x.page.db_id ?? '', up = k ? page(k) : null
    if (!by.has(k)) by.set(k, { id: k, name: k ? pageTitle(up) : t('页面'), icon: up?.icon, list: [] })
    by.get(k)!.list.push(x)
  }
  return [...by.values()].sort((a, b) => Number(!a.id) - Number(!b.id))
})
const go = (id: string, e: MouseEvent) => openPage(id, clickMode(e, peek.value ? peek.value.as : 'full'))
</script>

<template>
  <div class="foot no-print">
    <section v-if="loose.length"><h3>{{ t('子页面') }}</h3><button v-for="c in loose" :key="c.id" class="line" @click="go(c.id, $event)"><PageIcon :icon="c.icon" :kind="c.kind" :size="18" /><span class="ellipsis">{{ pageTitle(c) }}</span></button></section>
    <section v-if="same.length" class="hit same"><Merge :size="15" /><span class="grow">{{ t('这张表里还有 {n} 条同名的', { n: same.length }) }}</span><button class="act" @click="panels.merge = { db: me!.db_id!, ids: [p.id, ...same] }">{{ t('合并') }}</button></section>
    <section v-if="total">
      <div class="bar"><button class="tog" :aria-expanded="open" @click="open = !open"><Link2 :size="15" />{{ t('{n} 处链接到这里', { n: total }) }}</button><button v-if="ws.info" class="act" @click="router.push({ path: '/graph', query: { root: p.id } })">{{ t('关系图') }}</button></div>
      <template v-if="open"><div v-for="g in groups" :key="g.id"><h4><PageIcon v-if="g.id" :icon="g.icon" kind="database" :size="14" />{{ g.name }}</h4><button v-for="x in g.list" :key="x.page.id" class="line" @click="go(x.page.id, $event)" @pointerenter="hoverCard(x.page.id, $event)" @pointerleave="hoverCard('')"><PageIcon :icon="x.page.icon" :kind="x.page.kind" :size="18" /><span class="what"><span class="ellipsis">{{ pageTitle(x.page) }}</span><span v-if="x.text" class="ctx ellipsis">{{ x.text[0] }}<mark>{{ x.text[1] || t('无标题') }}</mark>{{ x.text[2] }}</span></span><small v-if="x.via.length" class="dimmer ellipsis">{{ x.via.join('、') }}</small></button></div></template>
    </section>
    <section v-if="loosely.length" class="maybe">
      <div class="bar"><button class="tog" :aria-expanded="show" @click="show = !show"><Unlink2 :size="15" />{{ t('{n} 处提到但没链接', { n: loosely.length < 50 ? loosely.length : '50+' }) }}</button><button v-if="show && able.length > 1" class="act" :disabled="busy" @click="link(able)">{{ t('全部链接') }}</button></div>
      <template v-if="show"><div v-for="m in loosely" :key="m.page.id" class="hit"><button class="line" @click="go(m.page.id, $event)" @pointerenter="hoverCard(m.page.id, $event)" @pointerleave="hoverCard('')"><PageIcon :icon="m.page.icon" :kind="m.page.kind" :size="18" /><span class="what"><span class="ellipsis">{{ pageTitle(m.page) }}</span><span class="ctx ellipsis"><template v-if="m.prop">{{ m.prop.name }}：</template>{{ m.text[0] }}<mark>{{ m.text[1] }}</mark>{{ m.text[2] }}</span></span></button><button v-if="m.can" class="act" :disabled="busy" @click="link([m])">{{ t('链接') }}</button></div></template>
    </section>
  </div>
</template>

<style scoped>
.foot { font: 14px var(--font); margin-top: 28px; }
section { border-top: 1px solid var(--line); padding: 12px 0; }
h3 { font-size: 12px; font-weight: 600; color: var(--fg-3); margin-bottom: 4px; }
h4 { display: flex; align-items: center; gap: 6px; margin: 10px 0 2px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.line small { margin-left: auto; flex: none; max-width: 40%; font-size: 12px; font-weight: 400; }
.line { text-align: left; display: flex; align-items: center; gap: 8px; width: 100%; padding: 5px 8px; margin-left: -8px; border-radius: var(--r-2); font-weight: 500; }
.line:hover { background: var(--bg-hover); }
.tog { display: flex; align-items: center; gap: 7px; color: var(--fg-3); }
.tog:hover { color: var(--fg); }
.bar { display: flex; align-items: center; justify-content: space-between; min-height: 28px; }
.hit { display: flex; align-items: center; gap: 8px; }
.same { color: var(--fg-3); } .same .grow { flex: 1; }
.hit .line { flex: 1; min-width: 0; }
.what { display: flex; flex-direction: column; min-width: 0; }
.ctx { font-size: 13px; font-weight: 400; color: var(--fg-3); }
.ctx mark { background: none; color: var(--fg); font-weight: 600; }
.act { flex: none; padding: 4px 10px; border-radius: var(--r-2); font-weight: 500; color: var(--accent-text); }
.act:hover { background: var(--bg-hover); }
@media (pointer: coarse) { .act { padding: 9px 12px; } }
</style>
