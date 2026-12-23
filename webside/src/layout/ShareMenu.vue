<script setup lang="ts">
/** 分享与发布。所有改动立即生效，不用点保存。 */
import { Check, ChevronDown, ExternalLink, Eye, EyeOff, Plus, UserCheck, Globe, Link2, Lock, LockOpen, Building2, UserPlus, Users } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { get, post, put } from '@/lib/api'
import { DAY, formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { roleLabel, roleMenu } from '@/lib/roles'
import { copyText, fuzzy } from '@/lib/util'
import { loadDetail, patchDetail } from '@/store/details'
import { pageUrl } from '@/store/nav'
import { dbState, liveProps, member, rec, ws } from '@/store/records'
import { session } from '@/store/session'
import { sourcesOf } from '@/store/sources'
import { commit } from '@/store/tx'
import { openMenu, toast, toastError } from '@/store/ui'
import { can, loadDatabase, pageTitle, refreshBoot } from '@/store/workspace'
import type { Role } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'

const p = defineProps<{ id: string; anchor: Element }>()
const emit = defineEmits<{ close: [] }>()
interface Info { role: Role; inherit: boolean; has_parent: boolean; permissions: { principal: string; role: Role }[]; inherited: { principal: string; role: Role; from: string }[]; base: { teamspace_id?: string; owner_id?: string } | null; publish: { slug: string; indexable: boolean; allow_duplicate: boolean; expires_at: number | null } | null }
const info = ref<Info | null>(null), tab = ref<'share' | 'web'>('share'), q = ref(''), role = ref<Role>('full'), slug = ref('')
const full = computed(() => can(p.id, 'full'))
const load = async () => { try { info.value = await get(`/pages/${p.id}/share`); slug.value = info.value!.publish?.slug ?? ''; void checkSources() } catch (e) { toastError(e) } }
onMounted(load)
const run = async (f: () => Promise<unknown>) => { try { await f(); refreshBoot(); await load(); void loadDetail(p.id, false) } catch (e) { toastError(e); await load() } }
const setRole = (principal: string, r: Role | null) => run(() => put(`/pages/${p.id}/share`, { principal, role: r }))
const own = (k: string) => info.value?.permissions.find((x) => x.principal === k)?.role ?? null

// ── 邀请 ─────────────────────────────────────────────────
const isEmail = computed(() => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(q.value.trim()))
const hits = computed(() => {
  const s = q.value.trim()
  if (!s) return []
  const l = [...ws.members.filter((m) => m.id !== session.user?.id).map((m) => ({ principal: 'user:' + m.id, name: m.name, sub: m.email, user: m as any, s: Math.max(fuzzy(s, m.name), fuzzy(s, m.email)) })), ...ws.groups.map((g) => ({ principal: 'group:' + g.id, name: g.name, sub: t('{n} 位成员', { n: g.members.length }), user: null, s: fuzzy(s, g.name) }))]
  return l.filter((x) => x.s > 10).sort((a, b) => b.s - a.s).slice(0, 6)
})
async function invite(principal: string) { q.value = ''; await setRole(principal, role.value); toast(t('已分享')) }
/** 工作区外的人：生成只对这一页生效的访客邀请链接 */
async function inviteGuest() {
  try { const r = await post(`/workspaces/${ws.info!.id}/invites`, { role: 'guest', email: q.value.trim(), page_id: p.id, page_role: role.value }); await copyText(`${location.origin}/invite/${r.token}`); toast(t('访客邀请链接已复制，发给对方即可'), { kind: 'success' }); q.value = '' } catch (e) { toastError(e) }
}
interface Line { key: string; name: string; sub: string; user?: any; icon?: any; role: Role; from?: string; fixed?: boolean }
const lines = computed<Line[]>(() => {
  const i = info.value
  if (!i) return []
  const out: Line[] = [], seen = new Set<string>()
  const describe = (k: string): Pick<Line, 'name' | 'sub' | 'user' | 'icon'> => { const [kind, id] = k.split(':'); if (kind === 'user') { const m = member(id); return { name: m?.name ?? t('已离开的成员'), sub: m?.email ?? '', user: m ?? { id: id!, name: '?' } } } const g = ws.groups.find((x) => x.id === id); return { name: g?.name ?? t('用户组'), sub: t('{n} 位成员', { n: g?.members.length ?? 0 }), icon: Users } }
  if (i.base?.owner_id) { out.push({ key: 'owner', ...describe('user:' + i.base.owner_id), role: 'full', fixed: true }); seen.add('user:' + i.base.owner_id) }
  if (i.base?.teamspace_id) { const s = ws.teamspaces.find((x) => x.id === i.base!.teamspace_id); out.push({ key: 'ts', name: t('「{name}」的成员', { name: s?.name ?? '' }), sub: t('来自团队空间'), icon: Users, role: s?.default_role ?? 'full', fixed: true }) }
  for (const x of i.permissions) if (!['workspace', 'public'].includes(x.principal) && !seen.has(x.principal)) { seen.add(x.principal); out.push({ key: x.principal, ...describe(x.principal), role: x.role }) }
  for (const x of i.inherited) if (!['workspace', 'public'].includes(x.principal) && !seen.has(x.principal)) out.push({ key: x.principal, ...describe(x.principal), role: x.role, from: x.from })
  return out
})
const wsRole = computed(() => own('workspace') ?? info.value?.inherited.find((x) => x.principal === 'workspace')?.role ?? null), pubRole = computed(() => own('public') ?? info.value?.inherited.find((x) => x.principal === 'public')?.role ?? null)
const copy = async () => { await copyText(pageUrl(p.id)); toast(t('链接已复制')) }

// ── 条目规则（仅数据库）─────────────────────────────────
const isDb = computed(() => rec.get(p.id)?.kind === 'database'), rules = computed(() => rec.get(p.id)?.settings?.row_access ?? { restrict: false, rules: [] })
watch(isDb, (v) => { if (v) void loadDatabase(p.id) }, { immediate: true })
const people = computed(() => (isDb.value ? liveProps(dbState(p.id)).filter((x) => x.type === 'person') : []))
const whoOf = (by: string) => people.value.find((x) => x.id === by)?.name ?? t('已删除的属性')
const setRules = (x: Partial<typeof rules.value>) => {
  const n = { ...rules.value, ...x }
  void commit({ op: 'page.update', id: p.id, set: { settings: { row_access: n.restrict || n.rules.length ? n : null } } }, { label: t('更改条目权限') })
}
const ruleMenu = (cur: Role | null, set: (r: Role | null) => unknown, none?: string) => roleMenu(cur, set, { only: ['content', 'comment', 'view'], none })
/** 打开「只看相关条目」时先给创建者一条规则，不然自己新建的条目自己都看不到 */
const toggleRestrict = () => setRules(rules.value.restrict ? { restrict: false } : { restrict: true, rules: rules.value.rules.length ? rules.value.rules : [...people.value.slice(0, 1).map((x) => ({ by: x.id, role: 'content' as Role })), { by: 'created_by', role: 'content' as Role }] })
const addRule = (e: MouseEvent) => openMenu(e, [...people.value.map((x) => ({ label: t('「{name}」里的人', { name: x.name }), by: x.id })), { label: t('条目的创建者'), by: 'created_by' }].filter((x) => !rules.value.rules.some((r) => r.by === x.by)).map((x) => ({ label: x.label, run: () => setRules({ rules: [...rules.value.rules, { by: x.by, role: 'content' }] }) })))

// ── 发布 ─────────────────────────────────────────────────
const site = computed(() => `${location.origin}/s/${info.value?.publish?.slug ?? ''}`)
const publish = (x: Partial<NonNullable<Info['publish']>> & { enabled?: boolean } = {}) => run(async () => { const b = info.value!.publish; await put(`/pages/${p.id}/publish`, { enabled: true, slug: b?.slug, indexable: b?.indexable ?? false, allow_duplicate: b?.allow_duplicate ?? false, expires_at: b?.expires_at ?? null, ...x }); if (x.enabled === false) patchDetail(p.id, { publish: undefined }) })
const expiry = (e: MouseEvent) => openMenu(e, ([[0, t('一直有效')], [1, t('1 天后')], [7, t('7 天后')], [30, t('30 天后')], [90, t('90 天后')]] as const).map(([d, label]) => ({ label, checked: !d && !info.value!.publish!.expires_at, run: () => publish({ expires_at: d ? Date.now() + d * DAY : null }) })))
/** 发布了一张合集，但它合并的表没有公开：访客那边会少条目，得让发布的人知道 */
const closed = ref<string[]>([]), names = computed(() => closed.value.map((i) => t('「{name}」', { name: pageTitle(rec.get(i)) })).join(t('、')))
async function checkSources() {
  if (!info.value?.publish) { closed.value = []; return }
  const l = await Promise.all(sourcesOf(p.id).map(async (s) => { const i = await get(`/pages/${s.db}/share`).catch(() => null) as Info | null; return i && [...i.permissions, ...i.inherited].some((x) => x.principal === 'public') ? null : s.db }))
  closed.value = l.filter((x) => x !== null)
}
const openSources = () => run(() => Promise.all(closed.value.map((i) => put(`/pages/${i}/share`, { principal: 'public', role: 'view' }))))
const copySite = async () => { await copyText(site.value); toast(t('链接已复制')) }
</script>

<template>
  <Popover :anchor="anchor" placement="bottom-end" :width="420" @close="emit('close')">
    <div class="tabs"><button :class="{ on: tab === 'share' }" @click="tab = 'share'">{{ t('分享') }}</button><button :class="{ on: tab === 'web' }" @click="tab = 'web'">{{ t('发布') }}<i v-if="info?.publish" /></button></div>
    <div v-if="!info" class="wait"><span class="spinner" /></div>
    <div v-else-if="tab === 'share'" class="b scroll">
      <div v-if="full" class="inv"><div class="box"><input v-model="q" autofocus :placeholder="t('输入姓名、用户组或邮箱')" @keydown.enter.prevent="hits[0] ? invite(hits[0].principal) : isEmail && inviteGuest()"><button class="r" @click="openMenu($event, roleMenu(role, (r) => { role = r! }), { placement: 'bottom-end', width: 250 })">{{ roleLabel(role) }}<ChevronDown :size="13" /></button></div></div>
      <div v-if="q" class="l"><button v-for="h in hits" :key="h.principal" class="li" @click="invite(h.principal)"><Avatar v-if="h.user" :user="h.user" :size="26" /><Users v-else :size="18" class="gi" /><span class="grow"><b class="ellipsis">{{ h.name }}</b><small>{{ h.sub }}</small></span></button><button v-if="isEmail && !ws.members.some((m) => m.email === q.trim().toLowerCase())" class="li" @click="inviteGuest"><UserPlus :size="18" class="gi" /><span class="grow"><b class="ellipsis">{{ q.trim() }}</b><small>{{ t('作为访客邀请，只能看到这一页') }}</small></span></button><p v-if="!hits.length && !isEmail" class="hint" style="padding: 8px 10px">{{ t('没有找到成员。输入完整邮箱可以邀请访客。') }}</p></div>
      <template v-else>
        <div class="l"><div v-for="x in lines" :key="x.key" class="li"><Avatar v-if="x.user" :user="x.user" :size="26" /><component :is="x.icon" v-else :size="18" class="gi" /><span class="grow"><b class="ellipsis">{{ x.name }}<template v-if="x.user?.id === session.user?.id"> · {{ t('我') }}</template></b><small class="ellipsis"><template v-if="x.from">{{ t('继承自「{name}」', { name: pageTitle(rec.get(x.from)) }) }}</template><template v-else>{{ x.sub }}</template></small></span><span v-if="x.fixed || !full" class="r off">{{ roleLabel(x.role) }}</span><button v-else class="r" @click="openMenu($event, roleMenu(x.role, (r) => setRole(x.key, r), x.from ? {} : { none: t('移除') }), { placement: 'bottom-end', width: 250 })">{{ roleLabel(x.role) }}<ChevronDown :size="13" /></button></div></div>
        <div class="section-title g">{{ t('一般访问权限') }}</div>
        <div class="l">
          <div class="li"><Building2 :size="18" class="gi" /><span class="grow"><b class="ellipsis">{{ t('「{name}」的所有成员', { name: ws.info?.name ?? '' }) }}</b></span><button class="r" :disabled="!full" @click="openMenu($event, roleMenu(wsRole, (r) => setRole('workspace', r), { none: t('不开放') }), { placement: 'bottom-end', width: 250 })">{{ wsRole ? roleLabel(wsRole) : t('不开放') }}<ChevronDown :size="13" /></button></div>
          <div class="li"><Globe :size="18" class="gi" /><span class="grow"><b class="ellipsis">{{ t('知道链接的任何人') }}</b></span><button class="r" :disabled="!full" @click="openMenu($event, roleMenu(pubRole, (r) => setRole('public', r), { only: ['comment', 'view'], none: t('不开放') }), { placement: 'bottom-end', width: 250 })">{{ pubRole ? roleLabel(pubRole) : t('不开放') }}<ChevronDown :size="13" /></button></div>
          <button role="switch" :aria-checked="!!(info.inherit)" v-if="info.has_parent && full" class="li" @click="run(() => put(`/pages/${id}/inherit`, { inherit: !info!.inherit }))"><component :is="info.inherit ? LockOpen : Lock" :size="18" class="gi" /><span class="grow"><b>{{ t('沿用上级的权限') }}</b><small>{{ info.inherit ? t('上级的成员自动可以访问') : t('只有上面列出的人可以访问') }}</small></span><i class="switch" :class="{ on: info.inherit }" /></button>
        </div>
        <template v-if="isDb && (full || rules.restrict || rules.rules.length)">
          <div class="section-title g">{{ t('条目权限') }}</div>
          <div class="l">
            <button role="switch" :aria-checked="rules.restrict" class="li" :disabled="!full" @click="toggleRestrict"><component :is="rules.restrict ? EyeOff : Eye" :size="18" class="gi" /><span class="grow"><b>{{ t('只看与自己相关的条目') }}</b><small>{{ rules.restrict ? t('能改结构的人仍看得到全部，其他人只看得到下面规则命中的') : t('打开表格的人看得到全部条目') }}</small></span><i class="switch" :class="{ on: rules.restrict }" /></button>
            <div v-for="r in rules.rules" :key="r.by" class="li"><UserCheck :size="18" class="gi" /><span class="grow"><b class="ellipsis">{{ r.by === 'created_by' ? t('条目的创建者') : t('「{name}」里的人', { name: whoOf(r.by) }) }}</b></span><button class="r" :disabled="!full" @click="openMenu($event, ruleMenu(r.role, (x) => setRules({ rules: x ? rules.rules.map((y) => (y.by === r.by ? { ...y, role: x } : y)) : rules.rules.filter((y) => y.by !== r.by) }), t('移除')), { placement: 'bottom-end', width: 250 })">{{ roleLabel(r.role) }}<ChevronDown :size="13" /></button></div>
            <button v-if="full && rules.rules.length <= people.length" class="li add" @click="addRule"><Plus :size="18" class="gi" />{{ t('按人员给条目授权') }}</button>
          </div>
        </template>
      </template>
      <footer><button class="btn sm" @click="copy"><Link2 :size="14" />{{ t('复制链接') }}</button></footer>
    </div>
    <div v-else class="b web">
      <template v-if="info.publish">
        <div class="site"><span class="ellipsis dimmer">{{ site.replace(/^https?:\/\//, '').replace(info.publish.slug, '') }}</span><input v-model="slug" :disabled="!full" spellcheck="false" :aria-label="t('网址')" @keydown.enter.prevent="publish({ slug })" @blur="slug !== info.publish.slug && publish({ slug })"><Check v-if="slug === info.publish.slug" :size="15" style="color: var(--ok)" /></div>
        <button role="switch" :aria-checked="!!(info.publish.indexable)" class="li" :disabled="!full" @click="publish({ indexable: !info.publish.indexable })"><span class="grow"><b>{{ t('允许搜索引擎收录') }}</b></span><i class="switch" :class="{ on: info.publish.indexable }" /></button>
        <div class="li"><span class="grow"><b>{{ t('自动取消发布') }}</b></span><button class="r" :disabled="!full" @click="expiry">{{ info.publish.expires_at ? formatStamp(info.publish.expires_at) : t('一直有效') }}<ChevronDown v-if="full" :size="14" /></button></div>
        <button role="switch" :aria-checked="!!(info.publish.allow_duplicate)" class="li" :disabled="!full" @click="publish({ allow_duplicate: !info.publish.allow_duplicate })"><span class="grow"><b>{{ t('允许访客复制到自己的工作区') }}</b></span><i class="switch" :class="{ on: info.publish.allow_duplicate }" /></button>
        <div v-if="closed.length" class="warn"><span class="grow">{{ t('{names}没有公开，访客看不到从那里合并进来的条目。', { names }) }}</span><button v-if="full && closed.every((i) => can(i, 'full'))" class="btn sm" :title="t('知道链接的任何人都能查看{names}', { names })" @click="openSources">{{ t('一起公开') }}</button></div>
        <footer><button class="btn sm" @click="copySite"><Link2 :size="14" />{{ t('复制链接') }}</button><a class="btn sm" :href="site" target="_blank"><ExternalLink :size="14" />{{ t('打开网站') }}</a><span class="grow" /><button v-if="full" class="btn sm danger" @click="publish({ enabled: false })">{{ t('取消发布') }}</button></footer>
      </template>
      <template v-else>
        <div class="pre"><div class="win"><i /><i /><i /><span>{{ site.replace(/^https?:\/\//, '') }}{{ id.slice(-12) }}</span></div><div class="pg"><PageIcon v-if="rec.get(id)?.icon" :icon="rec.get(id)!.icon" :size="26" /><b>{{ pageTitle(rec.get(id)) }}</b><s /><s /><s style="width: 60%" /></div></div>
        <b style="font-size: 15px">{{ t('发布成网页') }}</b><p class="dim">{{ t('任何人都能通过网址查看这一页和它的子页面，内容改动会实时更新。') }}</p>
        <button class="btn primary" :disabled="!full" @click="publish()"><Globe :size="15" />{{ t('发布') }}</button>
      </template>
    </div>
  </Popover>
</template>

<style scoped>
.tabs { display: flex; gap: 4px; padding: 8px 12px 0; border-bottom: 1px solid var(--line); } .tabs button { padding: 5px 8px 9px; color: var(--fg-3); font-weight: 550; position: relative; } .tabs .on { color: var(--fg); box-shadow: 0 2px 0 var(--fg); } .tabs i { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: var(--ok); margin-left: 6px; vertical-align: 2px; }
.wait { display: grid; place-items: center; height: 160px; } .b { padding: 12px 8px 10px; min-height: 0; } .inv { padding: 0 6px 8px; } .box { display: flex; align-items: center; border: 1px solid var(--line-2); border-radius: var(--r-2); height: 36px; padding: 0 4px 0 10px; } .box:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); } .box input { flex: 1; min-width: 0; border: 0; background: none; }
.l { display: grid; } .li { display: flex; align-items: center; gap: 11px; min-height: 44px; padding: 5px 8px; border-radius: var(--r-2); width: 100%; } button.li:hover:not(:disabled) { background: var(--bg-hover); } .li b { display: block; font-weight: 500; } .li small { display: block; color: var(--fg-3); font-size: 12px; } .gi { width: 26px; color: var(--fg-2); }
.r { display: flex; align-items: center; gap: 3px; height: 28px; padding: 0 7px; border-radius: var(--r-2); color: var(--fg-2); white-space: nowrap; } button.r:hover:not(:disabled) { background: var(--bg-active); } .r.off { color: var(--fg-3); } .g { padding: 12px 8px 4px; } .add { color: var(--fg-2); }
footer { display: flex; align-items: center; gap: 8px; padding: 10px 6px 2px; margin-top: 6px; border-top: 1px solid var(--line); }
.web { display: grid; gap: 8px; padding: 14px; } .site { display: flex; align-items: center; gap: 1px; height: 36px; border: 1px solid var(--line-2); border-radius: var(--r-2); padding: 0 10px; } .site input { flex: 1; min-width: 60px; border: 0; background: none; } .site .ellipsis { flex-shrink: 1; }
.warn { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: var(--r-2); background: var(--b-yellow); }
.pre { border-radius: var(--r-3); overflow: hidden; border: 1px solid var(--line); margin-bottom: 6px; } .win { display: flex; align-items: center; gap: 5px; background: var(--bg-soft); padding: 8px 10px; font-size: 11.5px; color: var(--fg-3); } .win i { width: 8px; height: 8px; border-radius: 50%; background: var(--line-2); } .win span { margin-left: 8px; } .pg { padding: 18px 22px 22px; display: grid; gap: 8px; } .pg b { font-size: 17px; } .pg s { height: 6px; border-radius: 3px; background: var(--bg-hover); }
</style>
