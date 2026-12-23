<script setup lang="ts">
/** 服务器管理：实例规则（存数据库、即时生效）与账号。 */
import { MoreHorizontal } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { get, patch, post } from '@/lib/api'
import { formatDay } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { copyText, debounce, fileSize } from '@/lib/util'
import { session } from '@/store/session'
import { openMenu, toast, toastError } from '@/store/ui'
import Avatar from '@/ui/Avatar.vue'
import Audit from './Audit.vue'
import Backups from './Backups.vue'

defineOptions({ inheritAttrs: false })

interface Spec { type: 'bool' | 'int' | 'str'; default: any; min: number | null; max: number | null }
const values = ref<Record<string, any>>({}), spec = ref<Record<string, Spec>>({}), info = ref<any>(null), users = ref<any[]>([]), q = ref(''), end = ref(false)
const LABEL = computed<Record<string, [string, string]>>(() => ({
  allow_signup: [t('允许注册'), t('关闭后只能通过邀请链接加入')], signup_hourly_max: [t('每小时注册上限'), t('同一个 IP 每小时最多注册几个账号，0 表示不限。整间办公室通常共用一个 IP')], allow_workspace_create: [t('允许成员新建工作区'), t('关闭后只有服务器管理员可以新建')], session_days: [t('登录保持天数'), t('超过这么久没使用需要重新登录')], max_upload_mb: [t('单个文件上限（MB）'), t('上传和导入都按这个限制')],
  trash_days: [t('回收站保留天数'), t('到期自动永久删除，0 表示一直保留')], history_days: [t('历史版本保留天数'), t('0 表示一直保留')], history_full_days: [t('保留全部历史版本的天数'), t('更早的版本每页每天只留最后一个，省下空间。0 表示一直全部保留')], history_interval_min: [t('历史版本间隔（分钟）'), t('连续编辑时，至少隔这么久才存一个版本')],
  activity_days: [t('改动记录保留天数'), t('条目和页面的动态、属性新旧值。0 表示一直保留')], audit_days: [t('操作记录保留天数'), t('谁改了权限、成员、规则等。0 表示一直保留')], backup_days: [t('自动备份保留天数'), t('每天自动备份一次，过期的自动清理。0 表示不自动备份')], link_preview: [t('抓取网页标题和封面'), t('粘贴网址变成书签时使用')], webhook_enabled: [t('允许自动化发送 Webhook'), t('关闭后已有的 Webhook 动作会跳过')], webhook_allow_private: [t('允许访问内网地址'), t('仅在可信环境打开，否则成员可能借此探测内网')], hook_hourly_max: [t('入站 Webhook 每小时次数'), t('每个接收网址每小时最多触发几次，0 表示全部关闭')], calendar_refresh_min: [t('外部日历刷新间隔（分钟）'), t('「日历」里接入的别处日历，隔多久重新取一次')], calendar_sources_max: [t('每人可接入的外部日历数'), t('0 表示不允许接入')], calendar_past_days: [t('日历订阅保留的天数'), t('订阅到外部日历时，早于这么多天的条目不再输出')], login_max_attempts: [t('登录失败次数上限'), t('15 分钟内超过这个次数会暂时锁定')],
  oidc_issuer: [t('身份服务地址'), t('OpenID Connect 的 issuer，例如 Authentik、Keycloak、Google、Entra ID。和客户端 ID 都填了才会启用')], oidc_client_id: [t('客户端 ID'), t('在身份服务里登记应用时得到')], oidc_client_secret: [t('客户端密钥'), t('公开客户端可以不填。保存后不再显示')], oidc_name: [t('按钮上的名字'), t('显示为「用 … 登录」')],
  oidc_signup: [t('第一次来的人自动建账号'), t('关闭后，还要看上面是否允许注册')], oidc_trust_email: [t('相信身份服务给的邮箱'), t('对方没有声明邮箱已验证时也接受。只在邮箱由你自己管理时打开')],
  stt_url: [t('转写服务地址'), t('兼容 OpenAI 的 /audio/transcriptions 接口，例如本机 Speaches 的 http://localhost:8000/v1')], stt_model: [t('模型名称'), t('有的服务可以留空')], stt_key: [t('密钥'), t('本地服务一般不需要。保存后不再显示')],
  map_tiles: [t('地图底图地址'), t('默认用 OpenStreetMap 的公共服务，用量大时请换成自己的或付费的')], map_attribution: [t('底图版权说明'), t('显示在地图右下角')], map_link: [t('「在地图中打开」的网址'), t('用 {lat}、{lng} 代表坐标')], map_geocoder: [t('地名搜索服务'), t('Nominatim 接口的地址。搜索的文字会发到这个服务，留空则关闭')],
  ai_url: [t('模型服务地址'), t('兼容 OpenAI 的接口，例如本机 Ollama 的 http://localhost:11434/v1。地址和模型都填了才会启用')], ai_model: [t('模型名称'), t('例如 qwen3:8b')], ai_key: [t('密钥'), t('本地模型一般不需要。保存后不再显示')], ai_prompt: [t('附加要求'), t('每次都会告诉模型，例如语气和固定译法')],
  ai_context_chars: [t('最多给模型看多少字'), t('小模型记不住太长的内容，可以调低')], ai_max_tokens: [t('回答长度上限（token）'), t('一次最多写多长')], ai_hourly_max: [t('每人每小时次数'), t('0 表示不限')],
}))
const HEAD = computed<Record<string, [string, string]>>(() => ({ oidc_issuer: [t('单点登录'), t('可选。在身份服务里把回调地址填成 {url}', { url: `${location.origin}/api/auth/oidc/callback` })], stt_url: [t('语音转文字'), t('可选。录音只会发给下面填的这个地址')], map_tiles: [t('地图'), ''], ai_url: ['AI', t('可选。页面内容只会发给下面填的这个地址')] }))
/** 试连一次，顺便列出能选的模型 */
const trying = ref(false)
async function tryAi(e: MouseEvent) {
  const el = e.currentTarget as Element
  trying.value = true
  try { const l = await get<string[]>('/admin/ai-models'); if (l.length) openMenu(el, l.map((m) => ({ label: m, checked: m === values.value.ai_model, run: () => save('ai_model', m) })), { search: l.length > 8 }); else toast(t('连上了，但没有可用的模型')) } catch (x) { toastError(x) } finally { trying.value = false }
}
onMounted(async () => { try { const s = await get('/admin/settings'); values.value = s.values; spec.value = s.spec; info.value = await get('/admin/overview') } catch (e) { toastError(e) } void load() })
async function save(k: string, v: any) { const old = values.value[k]; values.value[k] = v; try { values.value = (await patch('/admin/settings', { [k]: v })).values ?? values.value } catch (e) { values.value[k] = old; toastError(e) } }
async function load(more = false) { try { const l = await get(`/admin/users?q=${encodeURIComponent(q.value)}${more && users.value.length ? `&after=${users.value.at(-1).created_at}` : ''}`); users.value = more ? [...users.value, ...l] : l; end.value = l.length < 50 } catch (e) { toastError(e) } }
watch(q, debounce(() => void load(), 200))
const upd = async (u: any, x: any) => { try { await patch(`/admin/users/${u.id}`, x); Object.assign(u, x) } catch (e) { toastError(e) } }
const reset = async (u: any) => { try { const r = await post(`/admin/users/${u.id}/reset-link`); await copyText(`${location.origin}/reset/${r.token}`); toast(t('重设链接已复制，24 小时内有效；使用后会同时关闭两步验证'), { kind: 'success' }) } catch (e) { toastError(e) } }
const menu = (e: Event, u: any) => openMenu(e, [{ label: t('复制重设密码链接'), run: () => reset(u) }, { label: u.is_admin ? t('取消服务器管理员') : t('设为服务器管理员'), run: () => upd(u, { is_admin: !u.is_admin }) }, { divider: true }, { label: u.disabled ? t('恢复账号') : t('停用账号'), danger: !u.disabled, run: () => upd(u, { disabled: !u.disabled }) }], { placement: 'bottom-end' })
</script>

<template>
  <h2>{{ t('服务器管理') }}</h2>
  <div v-if="info" class="st"><div v-for="[n, v] in [[t('账号'), info.counts.users], [t('工作区'), info.counts.workspaces], [t('页面'), info.counts.pages], [t('文件'), fileSize(info.counts.bytes)], [t('数据库'), info.database]]" :key="n"><b>{{ typeof v === 'number' ? v.toLocaleString() : v }}</b><small>{{ n }}</small></div></div>
  <Backups v-if="info?.database === 'SQLite'" :days="values.backup_days" />
  <h3>{{ t('规则') }}</h3>
  <template v-for="(s, k) in spec" :key="k"><div v-if="HEAD[k]" class="hd"><h3>{{ HEAD[k]![0] }}</h3><small>{{ HEAD[k]![1] }}</small></div><div class="set"><div class="grow"><b>{{ LABEL[k]?.[0] ?? k }}</b><small>{{ LABEL[k]?.[1] }}</small></div><button v-if="s.type === 'bool'" :aria-label="LABEL[k]?.[0]" role="switch" :aria-checked="!!values[k]" @click="save(k, !values[k])"><i class="switch" style="display: block" :class="{ on: values[k] }" /></button><button v-if="k === 'ai_model' && values.ai_url" class="btn sm" :disabled="trying" @click="tryAi">{{ trying ? t('正在连接…') : t('试连并选择') }}</button><input v-if="s.type === 'str'" class="input" :style="{ width: k === 'ai_model' ? 'min(200px, 34%)' : 'min(320px, 46%)' }" :type="/_(key|secret)$/.test(String(k)) ? 'password' : 'text'" autocomplete="off" :aria-label="LABEL[k]?.[0]" :value="values[k]" :placeholder="s.default" @change="save(k, ($event.target as HTMLInputElement).value)"><input v-else-if="s.type === 'int'" class="input" style="width: 100px; text-align: right" type="number" :min="s.min ?? undefined" :max="s.max ?? undefined" :value="values[k]" @change="save(k, Number(($event.target as HTMLInputElement).value))"></div></template>
  <h3>{{ t('账号') }}</h3>
  <input v-model="q" class="input" :placeholder="t('搜索姓名或邮箱')" style="margin: 10px 0">
  <table><tbody><tr v-for="u in users" :key="u.id" :style="{ opacity: u.disabled ? .5 : 1 }"><td style="width: 40px"><Avatar :user="u" :size="28" /></td><td><b>{{ u.name }}</b><small>{{ u.email }}</small></td><td><span v-if="u.is_admin" class="tag">{{ t('服务器管理员') }}</span> <span v-if="u.disabled" class="tag" style="background: var(--t-red)">{{ t('已停用') }}</span></td><td class="dimmer">{{ formatDay(new Date(u.created_at)) }}</td><td style="text-align: right"><button v-if="u.id !== session.user!.id" class="icon-btn" :aria-label="t('更多')" @click="menu($event, u)"><MoreHorizontal :size="16" /></button></td></tr></tbody></table>
  <button v-if="!end" class="btn" style="margin-top: 12px" @click="load(true)">{{ t('加载更多') }}</button>
  <Audit server :labels="LABEL" />
</template>

<style scoped>.hd { margin-top: 22px; } .hd small { color: var(--fg-3); } .st { display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; } .st div { background: var(--bg-soft); border-radius: var(--r-3); padding: 12px 14px; } .st b { display: block; font-size: 19px; font-weight: 650; font-variant-numeric: tabular-nums; } .st small { color: var(--fg-3); } td b { display: block; font-weight: 500; } td small { color: var(--fg-3); } @media (max-width: 760px) { .st { grid-template-columns: 1fr 1fr; } }</style>
