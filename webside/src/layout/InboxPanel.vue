<script setup lang="ts">
import { Archive, ArchiveRestore, BellRing, Check, CheckCheck, ChevronDown, CornerUpLeft, Inbox, ListFilter, MailOpen, Mail, Zap } from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { get, post, put } from '@/lib/api'
import { ago, formatDay } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { roleLabel, roleMenu } from '@/lib/roles'
import { noticeText, openNotice } from '@/store/notices'
import { member, ws } from '@/store/records'
import { isMobile, openMenu, toast, toastError } from '@/store/ui'
import { noticeBus } from '@/store/workspace'
import type { CommentSeg, Notice } from '@/types'
import CommentInput from '@/page/CommentInput.vue'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import SidePanel from './SidePanel.vue'

const emit = defineEmits<{ close: [] }>()
const items = ref<Notice[]>([]), mode = ref<'all' | 'unread' | 'archived'>('all'), busy = ref(false), end = ref(false), replying = ref('')
const base = `/workspaces/${ws.info!.id}/inbox`
async function load(more = false) {
  if (busy.value) return
  busy.value = true
  try {
    const q = new URLSearchParams({ ...(mode.value === 'archived' ? { archived: 'true' } : mode.value === 'unread' ? { unread: 'true' } : {}), ...(more && items.value.length ? { before: String(items.value.at(-1)!.created_at) } : {}) })
    const r = await get(`${base}?${q}`)
    items.value = more ? [...items.value, ...r.items] : r.items
    ws.unread = r.unread
    end.value = r.items.length < 50
  } catch (e) { toastError(e) } finally { busy.value = false }
}
const live = (n: Notice) => { if (mode.value !== 'archived') items.value = [{ ...n, page_title: n.data.title }, ...items.value.filter((x) => x.id !== n.id)] }
onMounted(() => { void load(); noticeBus.add(live) })
onUnmounted(() => noticeBus.delete(live))
async function act(action: 'read' | 'unread' | 'archive' | 'unarchive', ids?: string[]) {
  const now = Date.now(), hit = (n: Notice) => !ids || ids.includes(n.id), before = items.value
  items.value = action === 'archive' || action === 'unarchive' ? items.value.filter((n) => !hit(n)) : items.value.map((n) => (hit(n) ? { ...n, read_at: action === 'read' ? (n.read_at ?? now) : null } : n))
  try { ws.unread = (await post(base, { action, ids })).unread } catch (e) { items.value = before; toastError(e) }
}
function archiveAll() { const ids = items.value.map((n) => n.id); if (!ids.length) return; void act('archive', ids); toast(t('已归档 {n} 条通知', { n: ids.length }), { action: { label: t('撤销'), run: () => post(base, { action: 'unarchive', ids }).then(() => load()) } }) }
function open(n: Notice) { if (!n.read_at) void act('read', [n.id]); openNotice(n); if (isMobile.value) emit('close') }
const send = (n: Notice) => async (b: CommentSeg[]) => { try { await post(`/discussions/${n.data.discussion_id}/comments`, { body: b }); replying.value = ''; void act('read', [n.id]); toast(t('已回复')); return true } catch (e) { toastError(e); return false } }
/** 同意访问申请。先看一眼是否已有人放行，免得把别人给的权限改低 */
const allow = (e: Event, n: Notice) => openMenu(e, roleMenu(null, async (r) => {
  try {
    const who = `user:${n.actor_id}`, had = (await get(`/pages/${n.page_id}/share`)).permissions.some((x: { principal: string }) => x.principal === who)
    if (!had) await put(`/pages/${n.page_id}/share`, { principal: who, role: r })
    items.value = items.value.map((x) => (x.type === 'access' && x.page_id === n.page_id && x.actor_id === n.actor_id ? { ...x, granted: true } : x))
    if (!n.read_at) void act('read', [n.id])
    toast(had ? t('已经有人允许过了') : t('{name} 现在{role}', { name: member(n.actor_id)?.name ?? '', role: roleLabel(r!) }))
  } catch (x) { toastError(x) }
}))
const setMode = (m: typeof mode.value) => { mode.value = m; void load() }
const filter = (e: Event) => openMenu(e, [{ label: t('全部通知'), checked: mode.value === 'all', run: () => setMode('all') }, { label: t('仅未读'), checked: mode.value === 'unread', run: () => setMode('unread') }, { label: t('已归档'), checked: mode.value === 'archived', run: () => setMode('archived') }], { placement: 'bottom-end' })
const groups = computed(() => { const out: { day: string; list: Notice[] }[] = []; for (const n of items.value) { const day = formatDay(new Date(n.created_at), 'relative'); if (out.at(-1)?.day === day) out.at(-1)!.list.push(n); else out.push({ day, list: [n] }) } return out })
const scroll = (e: Event) => { const el = e.target as HTMLElement; if (!end.value && el.scrollHeight - el.scrollTop - el.clientHeight < 300) void load(true) }
</script>

<template>
  <SidePanel name="inbox" :title="mode === 'archived' ? t('已归档') : t('收件箱')" @close="emit('close')">
    <template #tools><button v-tip="t('筛选')" class="icon-btn" :class="{ active: mode !== 'all' }" @click="filter"><ListFilter :size="16" /></button><template v-if="mode !== 'archived'"><button v-tip="t('全部标为已读')" class="icon-btn" @click="act('read')"><CheckCheck :size="16" /></button><button v-tip="t('全部归档')" class="icon-btn" @click="archiveAll"><Archive :size="16" /></button></template></template>
    <div class="ls scroll" @scroll.passive="scroll">
      <template v-for="g in groups" :key="g.day"><div class="section-title d">{{ g.day }}</div>
        <div v-for="n in g.list" :key="n.id" class="n" :class="{ un: !n.read_at }">
          <div class="hit" role="button" tabindex="0" @click="open(n)" @keydown.enter.self="open(n)">
            <span class="ic"><Avatar v-if="n.actor_id" :user="member(n.actor_id) ?? { id: n.actor_id, name: '?' }" :size="28" /><i v-else><component :is="n.type === 'reminder' ? BellRing : Zap" :size="15" /></i></span>
            <span class="grow"><span class="h"><span>{{ noticeText(n) }}</span><small>{{ ago(n.created_at) }}</small></span><span v-if="n.page_id" class="p"><PageIcon :icon="n.page_icon" :size="14" /><span class="ellipsis">{{ n.page_title || n.data.title || t('无标题') }}</span></span><span v-if="n.data.text || (n.type === 'share' && n.data.message)" class="q">{{ n.data.text || n.data.message }}</span></span>
          </div>
          <div class="acts"><button v-if="n.data.discussion_id" v-tip="t('回复')" class="icon-btn sm" @click="replying = replying === n.id ? '' : n.id"><CornerUpLeft :size="15" /></button><button v-tip="n.read_at ? t('标为未读') : t('标为已读')" class="icon-btn sm" @click="act(n.read_at ? 'unread' : 'read', [n.id])"><component :is="n.read_at ? Mail : MailOpen" :size="15" /></button><button v-tip="mode === 'archived' ? t('移回收件箱') : t('归档')" class="icon-btn sm" @click="act(mode === 'archived' ? 'unarchive' : 'archive', [n.id])"><component :is="mode === 'archived' ? ArchiveRestore : Archive" :size="15" /></button></div>
          <div v-if="n.type === 'access'" class="ask"><span v-if="n.granted"><Check :size="15" />{{ t('已允许') }}</span><template v-else><button class="btn sm primary" @click="allow($event, n)">{{ t('允许访问') }}<ChevronDown :size="14" /></button><button class="btn sm" @click="act('archive', [n.id])">{{ t('忽略') }}</button></template></div>
          <div v-if="replying === n.id" class="rp"><CommentInput :page-id="n.page_id!" focus cancelable :placeholder="t('回复…')" :send="send(n)" @cancel="replying = ''" /></div>
        </div>
      </template>
      <div v-if="busy && !items.length" style="padding: 12px 18px; display: grid; gap: 14px"><div v-for="i in 5" :key="i" class="skeleton" style="height: 44px" /></div>
      <div v-else-if="!items.length" class="empty" style="padding-top: 110px"><Inbox :size="36" :stroke-width="1.3" /><span>{{ mode === 'unread' ? t('没有未读通知') : t('提及、评论、指派和提醒会出现在这里') }}</span></div>
    </div>
  </SidePanel>
</template>

<style scoped>
.ls { flex: 1; min-height: 0; padding: 0 8px 30px; } .d { padding: 12px 10px 5px; }
.n { position: relative; border-radius: var(--r-3); } .n:hover { background: var(--bg-hover); } .hit { display: flex; gap: 12px; padding: 10px; cursor: pointer; border-radius: var(--r-3); }
.ic { position: relative; flex: none; } .ic i { width: 28px; height: 28px; border-radius: 50%; background: var(--accent-soft); color: var(--accent-text); display: grid; place-items: center; } .un .ic::before { content: ""; position: absolute; left: -7px; top: 10px; width: 6px; height: 6px; border-radius: 50%; background: var(--accent); }
.h { display: flex; justify-content: space-between; gap: 10px; } .h small { color: var(--fg-3); white-space: nowrap; font-size: 12px; line-height: 21px; } .un .h > span { font-weight: 550; }
.p { display: flex; align-items: center; gap: 6px; color: var(--fg-2); font-size: 13px; margin-top: 1px; } .q { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; margin-top: 5px; padding-left: 9px; border-left: 2.5px solid var(--line-2); color: var(--fg-2); font-size: 13px; }
.acts { position: absolute; top: 6px; right: 6px; display: flex; opacity: 0; background: var(--bg-raise); border-radius: var(--r-2); box-shadow: var(--shadow-2); padding: 2px; } .n:hover .acts, .acts:focus-within { opacity: 1; } .ask { display: flex; gap: 8px; padding: 0 10px 10px 50px; } .ask span { display: flex; align-items: center; gap: 5px; color: var(--fg-2); font-size: 14px; } .rp { padding: 0 10px 10px 50px; }
@media (max-width: 760px) { .acts { opacity: 1; position: static; box-shadow: none; background: none; padding: 0 0 6px 46px; } }
</style>
