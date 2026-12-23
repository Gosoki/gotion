<script setup lang="ts">
import { ChevronDown, Copy, Link2, Pencil, Trash2, UserPlus, Users, X } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { del, get, patch, post, put } from '@/lib/api'
import { formatDay } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { wsRoleLabel } from '@/lib/roles'
import { copyText, fuzzy } from '@/lib/util'
import { member, ws } from '@/store/records'
import { session } from '@/store/session'
import { confirmBox, openMenu, panels, toast, toastError, type Anchor, type MenuItem } from '@/store/ui'
import { refreshBoot } from '@/store/workspace'
import type { Group, Member, WsRole } from '@/types'
import PersonPicker from '@/database/PersonPicker.vue'
import Avatar from '@/ui/Avatar.vue'
import Popover from '@/ui/Popover.vue'

defineOptions({ inheritAttrs: false })

const base = `/workspaces/${ws.info!.id}`, admin = computed(() => ['owner', 'admin'].includes(ws.info?.role ?? '')), owner = computed(() => ws.info?.role === 'owner')
const tab = ref<'members' | 'groups' | 'invites'>('members'), q = ref(''), invites = ref<any[]>([]), emails = ref(''), role = ref<'member' | 'admin' | 'guest'>('member')
const run = async (f: () => Promise<unknown>) => { try { await f(); refreshBoot(); refreshBoot.flush(); if (admin.value) invites.value = await get(`${base}/invites`) } catch (e) { toastError(e) } }
onMounted(() => { if (admin.value) void run(async () => {}) })
const list = computed(() => ws.members.filter((m) => !q.value || fuzzy(q.value, m.name) > 0 || fuzzy(q.value, m.email) > 20))
const link = (x: { token: string }) => `${location.origin}/invite/${x.token}`
const copy = async (x: { token: string }) => { await copyText(link(x)); toast(t('邀请链接已复制')) }
const openLink = () => run(async () => { const old = invites.value.find((i) => !i.email && i.role === role.value && !i.max_uses && !i.page_id); await copy(old ?? (await post(`${base}/invites`, { role: role.value, days: 30 }))) })
/** 自托管环境没有邮件服务：每个邮箱生成一条专属链接，由管理员自己发出去 */
const invite = () => run(async () => {
  const l = emails.value.split(/[\s,，;；]+/).filter((x) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(x)), out: string[] = []
  if (!l.length) { toast(t('邮箱格式不正确'), { kind: 'error' }); return }
  for (const email of l) out.push(`${email}\t${link(await post(`${base}/invites`, { role: role.value, email, days: 14 }))}`)
  await copyText(l.length === 1 ? out[0]!.split('\t')[1]! : out.join('\n'))
  emails.value = ''; tab.value = 'invites'
  toast(t('已生成 {n} 条邀请链接并复制到剪贴板', { n: l.length }), { kind: 'success' })
})
const roleItems = (cur: WsRole, set: (r: WsRole) => void, o: WsRole[] = ['owner', 'admin', 'member', 'guest']): MenuItem[] => o.map((r) => ({ label: wsRoleLabel(r), desc: ({ owner: t('可以删除工作区'), admin: t('管理成员与设置'), member: t('创建页面、加入团队空间'), guest: t('只能看到分享给他的页面') })[r], checked: cur === r, run: () => set(r) }))
const menu = (e: Event, m: Member) => openMenu(e, [...roleItems(m.role, (r) => void run(() => patch(`${base}/members/${m.id}`, { role: r })), owner.value ? undefined : ['admin', 'member', 'guest']), { divider: true }, { label: m.id === session.user!.id ? t('退出工作区') : t('移出工作区'), danger: true, run: () => remove(m) }], { placement: 'bottom-end', width: 240 })
async function remove(m: Member) { const self = m.id === session.user!.id; if (await confirmBox({ title: self ? t('退出「{name}」？', { name: ws.info!.name }) : t('移出「{name}」？', { name: m.name }), text: self ? t('之后将无法访问这里的内容。') : t('之后将无法访问这里的内容。对方私人区里分享过的页面会转到你名下，没分享过的保持不变。'), ok: self ? t('退出¦成员') : t('移出'), danger: true })) { await run(() => del(`${base}/members/${m.id}`)); if (self) location.href = '/' } }
// ── 用户组 ───────────────────────────────────────────────
const picking = ref<{ g: Group; at: Anchor } | null>(null)
const saveGroup = (g: Group) => run(() => put(`${base}/groups/${g.id}`, { name: g.name, icon: g.icon, members: g.members }))
const addGroup = () => run(() => post(`${base}/groups`, { name: t('新用户组'), members: [] }))
</script>

<template>
  <h2>{{ t('成员') }}</h2>
  <div v-if="admin" class="inv">
    <div class="row"><textarea v-model="emails" rows="1" class="input grow" :placeholder="t('输入邮箱，多个用逗号或换行分隔')" /><button class="btn" @click="openMenu($event, roleItems(role, (r) => { role = r as any }, ['member', 'admin', 'guest']), { width: 240 })">{{ wsRoleLabel(role) }}<ChevronDown :size="13" /></button><button class="btn primary" :disabled="!emails.trim()" @click="invite"><UserPlus :size="15" />{{ t('邀请') }}</button></div>
    <button class="lk" @click="openLink"><Link2 :size="15" />{{ t('复制通用邀请链接（{role}，30 天有效）', { role: wsRoleLabel(role) }) }}</button>
  </div>
  <div class="tabs"><button :class="{ on: tab === 'members' }" @click="tab = 'members'">{{ t('成员') }} <small>{{ ws.members.length }}</small></button><button :class="{ on: tab === 'groups' }" @click="tab = 'groups'">{{ t('用户组') }} <small>{{ ws.groups.length || '' }}</small></button><button v-if="admin" :class="{ on: tab === 'invites' }" @click="tab = 'invites'">{{ t('待接受的邀请') }} <small>{{ invites.length || '' }}</small></button><span class="grow" /><input v-if="tab === 'members' && ws.members.length > 6" v-model="q" class="input sm" style="width: 180px" :placeholder="t('搜索成员')"></div>
  <table v-if="tab === 'members'"><tbody><tr v-for="m in list" :key="m.id"><td style="width: 40px"><Avatar :user="m" :size="30" /></td><td><b role="button" tabindex="0" style="cursor: pointer" @click="panels.person = { id: m.id, at: $event.currentTarget as Element }" @keydown.enter="panels.person = { id: m.id, at: $event.currentTarget as Element }">{{ m.name }}<template v-if="m.id === session.user?.id"> · {{ t('我') }}</template></b><small>{{ m.email }}</small></td><td class="dimmer">{{ t('{date} 加入', { date: formatDay(new Date(m.joined_at)) }) }}</td><td style="text-align: right"><button v-if="(admin && (owner || m.role !== 'owner')) || m.id === session.user?.id" class="btn sm ghost" @click="admin ? menu($event, m) : remove(m)">{{ admin ? wsRoleLabel(m.role) : t('退出工作区') }}<ChevronDown v-if="admin" :size="13" /></button><span v-else class="dimmer">{{ wsRoleLabel(m.role) }}</span></td></tr></tbody></table>
  <template v-else-if="tab === 'groups'">
    <p class="hint" style="padding: 8px 0">{{ t('把常一起协作的人编成组，分享页面时可以一次选中。') }}</p>
    <div v-for="g in ws.groups" :key="g.id" class="set"><Users :size="18" class="dimmer" /><div class="grow"><input class="gn" :value="g.name" :disabled="!admin" @change="saveGroup({ ...g, name: ($event.target as HTMLInputElement).value })"><div class="fs"><Avatar v-for="u in g.members.slice(0, 12)" :key="u" v-tip="member(u)?.name" :user="member(u)" :size="22" /><small class="dimmer">{{ t('{n} 位成员', { n: g.members.length }) }}</small></div></div><template v-if="admin"><button class="btn sm" @click="picking = { g, at: $event.currentTarget as Element }"><Pencil :size="13" />{{ t('成员') }}</button><button class="icon-btn" :aria-label="t('删除')" @click="run(() => del(`${base}/groups/${g.id}`))"><Trash2 :size="15" /></button></template></div>
    <button v-if="admin" class="btn" style="margin-top: 10px" @click="addGroup"><Users :size="15" />{{ t('新建用户组') }}</button>
    <Popover v-if="picking" :anchor="picking.at" :width="300" placement="bottom-end" @close="saveGroup(picking!.g); picking = null"><PersonPicker :model-value="picking.g.members" @update:model-value="picking = { ...picking!, g: { ...picking!.g, members: $event } }" /></Popover>
  </template>
  <template v-else>
    <div v-for="i in invites" :key="i.id" class="set"><Link2 :size="18" class="dimmer" /><div class="grow"><b>{{ i.email ?? t('通用邀请链接') }}</b><small>{{ wsRoleLabel(i.role) }}<template v-if="i.page_id"> · {{ t('仅一个页面') }}</template> · {{ t('{date} 前有效', { date: formatDay(new Date(i.expires_at)) }) }}<template v-if="i.uses"> · {{ t('已使用 {n} 次', { n: i.uses }) }}</template></small></div><button class="btn sm" @click="copy(i)"><Copy :size="13" />{{ t('复制链接') }}</button><button class="icon-btn" :aria-label="t('撤销邀请')" @click="run(() => del(`${base}/invites/${i.id}`))"><X :size="16" /></button></div>
    <div v-if="!invites.length" class="empty">{{ t('没有待接受的邀请') }}</div>
  </template>
</template>

<style scoped>
.inv { display: grid; gap: 10px; padding: 14px; background: var(--bg-soft); border-radius: var(--r-3); } .inv textarea { height: 34px; min-height: 34px; resize: vertical; padding: 6px 10px; } .lk { display: flex; align-items: center; gap: 7px; color: var(--accent-text); font-weight: 500; }
.tabs { display: flex; align-items: center; gap: 4px; margin: 22px 0 6px; border-bottom: 1px solid var(--line); padding-bottom: 8px; } .tabs button { height: 28px; padding: 0 10px; border-radius: var(--r-2); color: var(--fg-3); font-weight: 550; } .tabs .on { background: var(--bg-hover); color: var(--fg); }
td b { display: block; font-weight: 500; } td small { color: var(--fg-3); } .gn { border: 0; background: none; font-weight: 550; padding: 2px 6px; margin-left: -6px; border-radius: 4px; } .gn:hover:not(:disabled), .gn:focus { background: var(--bg-hover); } .fs { display: flex; align-items: center; gap: 4px; padding-top: 4px; }
</style>
