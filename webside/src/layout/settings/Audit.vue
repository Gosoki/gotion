<script setup lang="ts">
/** 操作记录：工作区管理员看本工作区的，服务器管理员看整个服务器的（server）。 */
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import { fmt } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { roleLabel, wsRoleLabel } from '@/lib/roles'
import { pagePath } from '@/store/nav'
import { ws } from '@/store/records'
import { toastError } from '@/store/ui'
import type { WsRole } from '@/types'
import Avatar from '@/ui/Avatar.vue'

defineOptions({ inheritAttrs: false })
const p = defineProps<{ server?: boolean; labels?: Record<string, [string, string]> }>()
interface Entry { id: string; action: string; at: number; by?: { id: string; name: string; avatar: string | null }; data: Record<string, any> }

const list = ref<Entry[]>([]), more = ref(false), kind = ref(''), busy = ref(true)
const path = p.server ? '/admin/audit' : `/workspaces/${ws.info!.id}/audit`
async function load(next = false) {
  busy.value = true
  try { const r = await get<{ items: Entry[]; more: boolean }>(`${path}?kind=${kind.value}${next ? `&before=${list.value.at(-1)!.id}` : ''}`); list.value = next ? [...list.value, ...r.items] : r.items; more.value = r.more } catch (e) { toastError(e) } finally { busy.value = false }
}
onMounted(() => void load())
const access = (a: string) => (({ open: t('公开'), closed: t('需邀请'), private: t('私密') })[a] ?? a)
/** 每种操作对应一整句话：各语言语序不同，不能拿零件拼 */
function say(x: Entry): string {
  const { action, data: d } = x
  const name = d.name ?? t('（私密团队空间）'), user = d.user?.name ?? t('已删除的账号'), role = d.role ? (action.startsWith('page') ? roleLabel(d.role) : wsRoleLabel(d.role as WsRole)) : '', page = d.page ? (d.title !== undefined ? t('「{name}」', { name: d.title || t('未命名') }) : t('一个你看不到的页面')) : ''
  switch (action) {
    case 'member.role': return t('把 {user} 的身份从「{old}」改为「{role}」', { user, old: wsRoleLabel(d.old), role })
    case 'member.remove': return d.user && d.user.id === x.by?.id ? t('退出了工作区') : t('移出了 {user}', { user })
    case 'member.join': return t('通过 {user} 的邀请加入，身份是「{role}」', { user, role })
    case 'member.invite': return d.email ? t('邀请 {email}，身份是「{role}」', { email: d.email, role }) : t('生成了邀请链接，身份是「{role}」', { role })
    case 'member.uninvite': return d.email ? t('撤销了给 {email} 的邀请', { email: d.email }) : t('撤销了一条邀请链接')
    case 'group.create': return t('新建了用户组「{name}」', { name })
    case 'group.members': return t('调整了用户组「{name}」：加入 {added} 人，移出 {removed} 人', { name, added: d.added, removed: d.removed })
    case 'group.delete': return t('删除了用户组「{name}」', { name })
    case 'teamspace.create': return t('新建了团队空间「{name}」（{access}）', { name, access: access(d.access) })
    case 'teamspace.access': return t('把团队空间「{name}」改为「{access}」，默认权限「{role}」', { name, access: access(d.access), role: roleLabel(d.role) })
    case 'teamspace.delete': return t('删除了团队空间「{name}」', { name })
    case 'teamspace.member': return d.role === 'owner' ? t('让 {user} 管理团队空间「{name}」', { user, name }) : t('让 {user} 加入团队空间「{name}」', { user, name })
    case 'teamspace.unmember': return t('让 {user} 离开团队空间「{name}」', { user, name })
    case 'page.share': {
      const to = d.to === 'user' ? user : d.to === 'group' ? t('用户组「{name}」', { name: d.name ?? t('已删除') }) : d.to === 'public' ? t('知道链接的任何人') : t('工作区全体成员')
      return d.role ? t('让 {to} 对{page}有「{role}」权限', { to, page, role }) : t('收回了 {to} 对{page}的权限', { to, page })
    }
    case 'page.inherit': return d.on ? t('让{page}重新继承上级权限', { page }) : t('让{page}不再继承上级权限', { page })
    case 'page.publish': return d.on ? t('把{page}发布成网页', { page }) : t('取消发布{page}', { page })
    case 'page.export': return t('导出了{page}（{format}）', { page, format: d.format })
    case 'page.purge': return d.title ? t('彻底删除了「{title}」', { title: d.title }) : t('彻底删除了 {n} 个页面', { n: d.count })
    case 'workspace.rename': return t('把工作区从「{old}」改名为「{name}」', { old: d.old, name })
    case 'workspace.no_export': return d.on ? t('把导出限制为只有管理员') : t('允许所有成员导出')
    case 'workspace.export': return t('导出了整个工作区（{format}）', { format: d.format })
    case 'token.create': return d.readonly ? t('创建了只读 API 令牌「{name}」', { name }) : t('创建了 API 令牌「{name}」', { name })
    case 'token.revoke': return t('撤销了 API 令牌「{name}」', { name })
    case 'server.setting': return d.value === undefined || d.value === '' ? t('修改了规则「{key}」', { key: p.labels?.[d.key]?.[0] ?? d.key }) : t('把规则「{key}」改为 {value}', { key: p.labels?.[d.key]?.[0] ?? d.key, value: d.value === true ? t('开') : d.value === false ? t('关') : String(d.value) })
    case 'server.admin': return d.on ? t('把 {user} 设为服务器管理员', { user }) : t('取消了 {user} 的服务器管理员身份', { user })
    case 'server.disable': return d.on ? t('停用了 {user} 的账号', { user }) : t('恢复了 {user} 的账号', { user })
    case 'server.reset': return t('为 {user} 生成了重设密码链接', { user })
    case 'server.backup': return t('手动备份了一次')
    case 'server.workspace_delete': return t('删除了工作区「{name}」', { name })
  }
  return action
}
const KINDS = () => [['', t('全部')], ['member', t('成员')], ['page', t('页面')], ['teamspace', t('团队空间')], ['group', t('用户组')], ['token', t('API 令牌')], ['workspace', t('工作区')]] as const
const time = (ms: number) => fmt(new Date(ms), { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', ...(new Date(ms).getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }) })
</script>

<template>
  <h3 v-if="server">{{ t('操作记录') }}</h3><h2 v-else>{{ t('操作记录') }}</h2>
  <p v-if="!server" class="dim">{{ t('成员、权限、发布、令牌的改动，以及导出和彻底删除。别人私人页面的标题不会显示。') }}</p>
  <select v-if="!server" v-model="kind" class="input" style="width: 170px; margin: 14px 0 6px" :aria-label="t('类型')" @change="load()"><option v-for="[k, n] in KINDS()" :key="k" :value="k">{{ n }}</option></select>
  <ul>
    <li v-for="x in list" :key="x.id"><Avatar :user="x.by" :size="26" /><div><b>{{ x.by?.name ?? t('已删除的账号') }}</b> {{ say(x) }}<a v-if="x.data.page && x.data.title !== undefined" :href="pagePath(x.data.page)" target="_blank">{{ t('打开') }}</a></div><time>{{ time(x.at) }}</time></li>
  </ul>
  <div v-if="!busy && !list.length" class="empty">{{ t('还没有记录') }}</div>
  <button v-if="more" class="btn" style="margin-top: 12px" :disabled="busy" @click="load(true)">{{ t('加载更多') }}</button>
</template>

<style scoped>
ul { list-style: none; margin: 0; padding: 0; }
li { display: flex; align-items: flex-start; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--line); line-height: 1.6; }
li > div { flex: 1; min-width: 0; overflow-wrap: anywhere; }
b { font-weight: 550; } a { margin-left: 8px; color: var(--accent-text); } time { flex: none; color: var(--fg-3); font-variant-numeric: tabular-nums; }
</style>
