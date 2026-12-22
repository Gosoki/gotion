<script setup lang="ts">
import { ChevronDown, ChevronRight, Globe, Lock, Plus, Trash2, UserPlus, UsersRound, X } from '@lucide/vue'
import { ref } from 'vue'
import { del, patch, post, put } from '@/lib/api'
import { t } from '@/lib/i18n'
import { roleLabel, roleMenu } from '@/lib/roles'
import { member, ws } from '@/store/records'
import { session } from '@/store/session'
import { confirmBox, openMenu, promptBox, toastError, type Anchor } from '@/store/ui'
import { refreshBoot } from '@/store/workspace'
import type { Teamspace } from '@/types'
import PersonPicker from '@/database/PersonPicker.vue'
import Avatar from '@/ui/Avatar.vue'
import IconPicker from '@/ui/IconPicker.vue'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'

defineOptions({ inheritAttrs: false })

const p = defineProps<{ focus?: string }>()
const base = `/workspaces/${ws.info!.id}/teamspaces`, open = ref(p.focus ?? ''), icon = ref<{ s: Teamspace; at: Anchor } | null>(null), picking = ref<{ s: Teamspace; at: Anchor } | null>(null)
const run = async (f: () => Promise<unknown>) => { try { await f(); refreshBoot(); refreshBoot.flush() } catch (e) { toastError(e) } }
const manage = (s: Teamspace) => s.members.some((m) => m.id === session.user!.id && m.role === 'owner') || (['owner', 'admin'].includes(ws.info!.role) && s.access !== 'private')
const upd = (s: Teamspace, x: Partial<Teamspace>) => run(() => patch(`${base}/${s.id}`, x))
const ACCESS = () => [{ id: 'open', name: t('公开'), desc: t('工作区成员都能看到并自行加入') }, { id: 'closed', name: t('需邀请'), desc: t('都能看到，但要由所有者添加') }, { id: 'private', name: t('私密'), desc: t('只有成员知道它存在') }] as const
async function create() { const name = await promptBox({ title: t('新建团队空间'), input: { value: '', placeholder: t('例如：产品、设计、项目 A') }, ok: t('创建') }); if (name?.trim()) await run(async () => { open.value = (await post(base, { name })).id }) }
async function remove(s: Teamspace) { if (await confirmBox({ title: t('删除「{name}」？', { name: s.name }), text: t('其中的页面会移到你的回收站，可以恢复。'), ok: t('删除'), danger: true })) await run(() => del(`${base}/${s.id}`)) }
const add = (s: Teamspace, l: string[]) => run(async () => { const cur = new Set(s.members.map((m) => m.id)); for (const u of l) if (!cur.has(u)) await put(`${base}/${s.id}/members`, { user_id: u, role: 'member' }); for (const u of cur) if (!l.includes(u)) await del(`${base}/${s.id}/members/${u}`) })
</script>

<template>
  <div class="row"><h2 class="grow">{{ t('团队空间') }}</h2><button class="btn primary" @click="create"><Plus :size="15" />{{ t('新建团队空间') }}</button></div>
  <p class="hint">{{ t('团队空间里的页面默认对成员可见，适合按部门或项目划分。') }}</p>
  <div v-for="s in ws.teamspaces" :key="s.id" class="ts" :class="{ open: open === s.id }">
    <div class="hd"><button class="grow row" @click="open = open === s.id ? '' : s.id"><ChevronRight :size="15" class="ch" /><PageIcon v-if="s.icon" :icon="s.icon" :size="19" /><UsersRound v-else :size="18" class="dimmer" /><span class="grow"><b class="ellipsis">{{ s.name }}</b><small>{{ ACCESS().find((a) => a.id === s.access)!.name }} · {{ t('{n} 位成员', { n: s.members.length }) }}</small></span></button><button v-if="!s.joined && s.access === 'open'" class="btn sm" @click="run(() => put(`${base}/${s.id}/members`, { user_id: session.user!.id, role: 'member' }))">{{ t('加入') }}</button><button v-else-if="s.joined" class="btn sm ghost" @click="run(() => del(`${base}/${s.id}/members/${session.user!.id}`))">{{ t('退出¦成员') }}</button></div>
    <div v-if="open === s.id" class="bd">
      <template v-if="manage(s)">
        <div class="row"><button class="ic" :aria-label="t('更改图标')" @click="icon = { s, at: $event.currentTarget as Element }"><PageIcon v-if="s.icon" :icon="s.icon" :size="22" /><UsersRound v-else :size="18" /></button><input class="input" :value="s.name" :aria-label="t('名称')" @change="upd(s, { name: ($event.target as HTMLInputElement).value })"></div>
        <textarea class="input" rows="2" :value="s.description ?? ''" :placeholder="t('这个团队空间放什么？')" @change="upd(s, { description: ($event.target as HTMLTextAreaElement).value })" />
        <div class="acc"><button v-for="a in ACCESS()" :key="a.id" :class="{ on: s.access === a.id }" @click="upd(s, { access: a.id })"><b><component :is="a.id === 'open' ? Globe : Lock" :size="14" />{{ a.name }}</b><small>{{ a.desc }}</small></button></div>
        <div class="set"><div class="grow"><b>{{ t('成员的默认权限') }}</b></div><button class="btn sm" @click="openMenu($event, roleMenu(s.default_role, (r) => upd(s, { default_role: r! })), { width: 250, placement: 'bottom-end' })">{{ roleLabel(s.default_role) }}<ChevronDown :size="13" /></button></div>
        <div class="set"><div class="grow"><b>{{ t('新成员自动加入') }}</b><small>{{ t('以后加入工作区的人会直接进入这个团队空间') }}</small></div><button role="switch" :aria-label="t('新成员自动加入')" :aria-checked="s.auto_join" @click="upd(s, { auto_join: !s.auto_join })"><i class="switch" style="display: block" :class="{ on: s.auto_join }" /></button></div>
      </template>
      <p v-else-if="s.description" class="dim">{{ s.description }}</p>
      <div v-for="m in s.members" :key="m.id" class="m"><Avatar :user="member(m.id)" :size="24" /><span class="grow">{{ member(m.id)?.name ?? '—' }}</span><button v-if="manage(s)" class="btn sm ghost" @click="run(() => put(`${base}/${s.id}/members`, { user_id: m.id, role: m.role === 'owner' ? 'member' : 'owner' }))">{{ m.role === 'owner' ? t('所有者') : t('成员') }}</button><span v-else class="dimmer">{{ m.role === 'owner' ? t('所有者') : t('成员') }}</span><button v-if="manage(s)" class="icon-btn sm" :aria-label="t('移除')" @click="run(() => del(`${base}/${s.id}/members/${m.id}`))"><X :size="14" /></button></div>
      <div v-if="manage(s)" class="row" style="padding-top: 8px"><button class="btn sm" @click="picking = { s, at: $event.currentTarget as Element }"><UserPlus :size="14" />{{ t('添加成员') }}</button><span class="grow" /><button class="btn sm danger" @click="remove(s)"><Trash2 :size="14" />{{ t('删除团队空间') }}</button></div>
    </div>
  </div>
  <div v-if="!ws.teamspaces.length" class="empty"><UsersRound :size="32" :stroke-width="1.4" /><span>{{ t('还没有团队空间') }}</span></div>
  <IconPicker v-if="icon" :anchor="icon.at" :current="icon.s.icon ?? undefined" @close="icon = null" @pick="upd(icon!.s, { icon: $event }); icon = null" />
  <Popover v-if="picking" :anchor="picking.at" :width="300" @close="picking = null"><PersonPicker :model-value="ws.teamspaces.find((x) => x.id === picking!.s.id)?.members.map((m) => m.id) ?? []" @update:model-value="add(ws.teamspaces.find((x) => x.id === picking!.s.id)!, $event)" /></Popover>
</template>

<style scoped>
.ts { border: 1px solid var(--line); border-radius: var(--r-3); margin-top: 10px; } .hd { display: flex; align-items: center; gap: 10px; padding: 10px 14px; } .hd .row { gap: 11px; } .hd b { display: block; font-weight: 550; } .hd small { color: var(--fg-3); } .ch { transition: transform .15s; color: var(--fg-3); } .open .ch { transform: rotate(90deg); }
.bd { padding: 4px 16px 14px; display: grid; gap: 10px; border-top: 1px solid var(--line); padding-top: 14px; } .ic { width: 34px; height: 34px; border-radius: var(--r-2); display: grid; place-items: center; background: var(--bg-soft); flex: none; } .acc { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; } .acc button { padding: 10px 12px; border: 1px solid var(--line-2); border-radius: var(--r-2); display: grid; gap: 3px; align-content: start; } .acc b { display: flex; align-items: center; gap: 6px; font-weight: 550; } .acc small { color: var(--fg-3); font-size: 12px; line-height: 1.45; } .acc .on { border-color: var(--accent); background: var(--accent-soft); }
.m { display: flex; align-items: center; gap: 10px; min-height: 32px; }
@media (max-width: 760px) { .acc { grid-template-columns: 1fr; } }
</style>
