<script setup lang="ts">
import { Building2, History, KeyRound, SmilePlus, ServerCog, SlidersHorizontal, UserRound, Users, UsersRound } from '@lucide/vue'
import { computed, defineAsyncComponent, watchEffect } from 'vue'
import { t } from '@/lib/i18n'
import { ws } from '@/store/records'
import { session } from '@/store/session'
import { panels } from '@/store/ui'
import Dialog from '@/ui/Dialog.vue'

const emit = defineEmits<{ close: [] }>()
const VIEWS: Record<string, any> = {
  account: defineAsyncComponent(() => import('./settings/Account.vue')), preferences: defineAsyncComponent(() => import('./settings/Preferences.vue')), tokens: defineAsyncComponent(() => import('./settings/Tokens.vue')), general: defineAsyncComponent(() => import('./settings/General.vue')),
  members: defineAsyncComponent(() => import('./settings/Members.vue')), teamspaces: defineAsyncComponent(() => import('./settings/Teamspaces.vue')), emojis: defineAsyncComponent(() => import('./settings/Emojis.vue')), audit: defineAsyncComponent(() => import('./settings/Audit.vue')), admin: defineAsyncComponent(() => import('./settings/Admin.vue')),
}
const admin = computed(() => ['owner', 'admin'].includes(ws.info?.role ?? '')), guest = computed(() => ws.info?.role === 'guest')
const nav = computed(() => [
  { title: t('账号'), items: [{ id: 'account', icon: UserRound, label: t('我的账号') }, { id: 'preferences', icon: SlidersHorizontal, label: t('偏好') }, { id: 'tokens', icon: KeyRound, label: t('API 与 AI 助手') }] },
  ...(guest.value ? [] : [{ title: t('工作区'), items: [...(admin.value ? [{ id: 'general', icon: Building2, label: t('常规') }] : []), { id: 'members', icon: Users, label: t('成员') }, { id: 'teamspaces', icon: UsersRound, label: t('团队空间') }, { id: 'emojis', icon: SmilePlus, label: t('自定义表情') }, ...(admin.value ? [{ id: 'audit', icon: History, label: t('操作记录') }] : [])] }]),
  ...(session.user?.is_admin ? [{ title: t('服务器'), items: [{ id: 'admin', icon: ServerCog, label: t('管理') }] }] : []),
])
const parts = computed(() => (panels.settings || 'account').split(':')), tab = computed(() => ({ teamspace: 'teamspaces' })[parts.value[0]!] ?? parts.value[0]!)
watchEffect(() => { if (panels.settings && !nav.value.some((g) => g.items.some((i) => i.id === tab.value))) panels.settings = 'account' })
</script>

<template>
  <Dialog bare :title="t('设置')" width="min(1000px, 95vw)" height="min(720px, 90vh)" @close="emit('close')">
    <div class="sd">
      <nav><template v-for="g in nav" :key="g.title"><div class="section-title">{{ g.title }}</div><button v-for="i in g.items" :key="i.id" :class="{ on: tab === i.id }" @click="panels.settings = i.id"><component :is="i.icon" :size="16" />{{ i.label }}</button></template></nav>
      <div class="pane scroll"><component :is="VIEWS[tab]" :key="tab" :focus="parts[1]" @close="emit('close')" /></div>
    </div>
  </Dialog>
</template>

<style scoped>
.sd { display: flex; height: 100%; min-height: 0; } nav { width: 212px; flex: none; background: var(--bg-side); border-right: 1px solid var(--line); padding: 14px 10px; overflow: auto; } .section-title { padding: 10px 10px 5px; } nav button { display: flex; align-items: center; gap: 10px; width: 100%; height: 32px; padding: 0 10px; border-radius: var(--r-2); color: var(--fg-2); font-weight: 500; } nav button:hover, nav .on { background: var(--bg-hover); } nav .on { color: var(--fg); }
.pane { flex: 1; min-width: 0; padding: 30px 40px 50px; }
.pane :deep(h2) { font-size: 19px; font-weight: 650; margin-bottom: 18px; } .pane :deep(h3) { font-size: 14px; font-weight: 600; margin: 30px 0 4px; padding-bottom: 9px; border-bottom: 1px solid var(--line); }
.pane :deep(.set) { display: flex; align-items: center; gap: 20px; min-height: 58px; padding: 9px 0; } .pane :deep(.set > .grow > b) { display: block; font-weight: 500; } .pane :deep(.set > .grow > small) { display: block; color: var(--fg-3); font-size: 12.5px; line-height: 1.5; } .pane :deep(.set select.input) { width: 170px; }
.pane :deep(table) { width: 100%; border-collapse: collapse; } .pane :deep(th) { text-align: left; font-size: 12px; font-weight: 550; color: var(--fg-3); padding: 7px 8px; border-bottom: 1px solid var(--line); } .pane :deep(td) { padding: 8px; border-bottom: 1px solid var(--line); vertical-align: middle; }
@media (max-width: 760px) { .pane :deep(.set:has(> .btn + .btn)) { flex-wrap: wrap; gap: 10px; } .pane :deep(.set:has(> .btn + .btn) > .grow) { flex: 1 0 100%; } .sd { flex-direction: column; } nav { width: auto; display: flex; overflow-x: auto; padding: 8px; border: 0; border-bottom: 1px solid var(--line); flex: none; } .section-title { display: none; } nav button { width: auto; white-space: nowrap; } .pane { padding: 20px 18px 40px; } .pane :deep(.set) { flex-wrap: wrap; gap: 10px; } }
</style>
