<script setup lang="ts">
import { Fingerprint, Monitor, Smartphone } from '@lucide/vue'
import { renderSVG } from 'uqr'
import { onMounted, ref } from 'vue'
import { del, get, post } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { addPasskey, passkeyReady } from '@/lib/passkey'
import { pickFiles } from '@/lib/util'
import { uploadFile } from '@/store/files'
import { saveMe, session } from '@/store/session'
import { confirmBox, promptBox, toast, toastError } from '@/store/ui'
import Avatar from '@/ui/Avatar.vue'

defineOptions({ inheritAttrs: false })

const name = ref(session.user!.name), sessions = ref<any[]>([]), pw = ref<{ current: string; next: string } | null>(null), totp = ref<{ secret: string; uri: string } | null>(null), code = ref('')
const safe = async (f: () => Promise<unknown>) => { try { await f() } catch (e) { toastError(e) } }
const keys = ref<any[]>([]), linked = ref<any[]>([])
const load = () => safe(async () => { [sessions.value, keys.value, linked.value] = await Promise.all([get('/me/sessions'), get('/me/passkeys'), get('/me/identities')]) })
onMounted(load)
const rename = () => { if (name.value.trim() && name.value !== session.user!.name) void safe(() => saveMe({ name: name.value.trim() })) }
const avatar = () => safe(async () => { const [f] = await pickFiles('image/*'); if (f) await saveMe({ avatar: (await uploadFile(f)).url }) })
const savePw = () => safe(async () => { await post('/me/password', { current: pw.value!.current, new: pw.value!.next }); pw.value = null; session.user!.has_password = true; toast(t('密码已更新，其他设备需要重新登录'), { kind: 'success' }); void load() })
/** 改登录方式之前确认是本人。没有密码的账号由服务端检查是不是刚登录 */
const confirmPw = async (title: string, danger = false) => (session.user!.has_password ? promptBox({ title, text: t('请输入密码确认。'), input: { value: '', type: 'password' }, danger }) : '')
const setup = () => safe(async () => { totp.value = await post('/me/totp/setup') })
const enable = () => safe(async () => { session.user = await post('/me/totp/enable', { secret: totp.value!.secret, code: code.value.replace(/\s/g, '') }); totp.value = null; code.value = ''; toast(t('两步验证已开启'), { kind: 'success' }) })
async function addKey() { const password = await confirmPw(t('添加通行密钥')); if (password === null) return; await safe(async () => { if (await addPasskey(password, device(navigator.userAgent))) { toast(t('已添加，下次可以直接用它登录'), { kind: 'success' }); await load() } }) }
async function dropKey(k: any) { if (await confirmBox({ title: t('删除通行密钥「{name}」？', { name: k.name }), text: t('这台设备将不能再用它登录。'), ok: t('删除'), danger: true })) await safe(async () => { await del(`/me/passkeys/${k.id}`); await load() }) }
async function link() { const password = await confirmPw(t('绑定 {name}', { name: session.sso })); if (password !== null) await safe(async () => { location.href = (await post('/me/identities', { password })).url }) }
async function unlink(i: any) { if (await confirmBox({ title: t('解除绑定？'), text: t('之后不能再用它登录这个账号。'), ok: t('解除'), danger: true })) await safe(async () => { await del(`/me/identities/${i.id}`); await load() }) }
async function disable() { const password = await confirmPw(t('关闭两步验证'), true); if (password !== null) await safe(async () => { session.user = await post('/me/totp/disable', { password }) }) }
const revoke = (k: string) => safe(async () => { await del(`/me/sessions/${k}`); void load() })
const device = (ua: string) => { const os = /iPhone|iPad/.test(ua) ? 'iOS' : /Android/.test(ua) ? 'Android' : /Mac/.test(ua) ? 'macOS' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : t('未知设备'), b = /Edg\//.test(ua) ? 'Edge' : /Firefox/.test(ua) ? 'Firefox' : /Chrome/.test(ua) ? 'Chrome' : /Safari/.test(ua) ? 'Safari' : ''; return [b, os].filter(Boolean).join(' · ') }
</script>

<template>
  <h2>{{ t('我的账号') }}</h2>
  <div class="row" style="gap: 18px"><button v-tip="t('更换头像')" @click="avatar"><Avatar :user="session.user" :size="64" /></button><div class="field grow" style="max-width: 300px"><label for="nm">{{ t('名称') }}</label><input id="nm" v-model="name" class="input" @blur="rename" @keydown.enter="rename"></div><button v-if="session.user!.avatar" class="btn sm ghost" style="align-self: flex-end" @click="safe(() => saveMe({ avatar: null }))">{{ t('移除头像') }}</button></div>
  <h3>{{ t('登录与安全') }}</h3>
  <div class="set"><div class="grow"><b>{{ t('邮箱') }}</b><small>{{ session.user!.email }}</small></div></div>
  <div class="set"><div class="grow"><b>{{ t('密码') }}</b><small>{{ session.user!.has_password ? t('至少 8 位') : t('还没有设置。设置后也能用邮箱和密码登录') }}</small></div><button v-if="!pw" class="btn" @click="pw = { current: '', next: '' }">{{ session.user!.has_password ? t('修改密码') : t('设置密码') }}</button></div>
  <form v-if="pw" class="box" @submit.prevent="savePw"><input v-if="session.user!.has_password" v-model="pw.current" class="input" type="password" autocomplete="current-password" :placeholder="t('当前密码')" autofocus><input v-model="pw.next" class="input" type="password" autocomplete="new-password" minlength="8" :placeholder="t('新密码')"><div class="row"><button class="btn primary">{{ t('更新密码') }}</button><button type="button" class="btn" @click="pw = null">{{ t('取消') }}</button></div></form>
  <div class="set"><div class="grow"><b>{{ t('两步验证') }}</b><small>{{ session.user!.totp ? t('已开启，登录时需要验证器里的 6 位数字') : t('登录时额外输入验证器 App 里的 6 位数字') }}</small></div><button v-if="session.user!.totp" class="btn danger" @click="disable">{{ t('关闭') }}</button><button v-else-if="!totp" class="btn" @click="setup">{{ t('开启') }}</button></div>
  <form v-if="totp" class="box qr" @submit.prevent="enable"><!-- eslint-disable-next-line vue/no-v-html --><div class="code" v-html="renderSVG(totp.uri, { border: 1 })" /><div class="col"><p class="dim">{{ t('用验证器 App 扫描二维码，再输入它显示的 6 位数字。') }}</p><p class="hint">{{ t('不能扫码？手动输入密钥：') }}<code>{{ totp.secret }}</code></p><input v-model="code" class="input" inputmode="numeric" autocomplete="one-time-code" placeholder="000000" maxlength="7" autofocus style="width: 140px; letter-spacing: .2em"><div class="row"><button class="btn primary" :disabled="code.replace(/\s/g, '').length !== 6">{{ t('开启') }}</button><button type="button" class="btn" @click="totp = null">{{ t('取消') }}</button></div></div></form>
  <div class="set"><div class="grow"><b>{{ t('通行密钥') }}</b><small>{{ passkeyReady() ? t('用指纹、面容或安全密钥登录，不用输密码，也不怕仿冒网站') : t('需要通过 https 和域名打开这个网站才能使用') }}</small></div><button v-if="passkeyReady()" class="btn" @click="addKey">{{ t('添加') }}</button></div>
  <div v-for="k in keys" :key="k.id" class="set sub"><Fingerprint :size="20" class="dimmer" /><div class="grow"><b>{{ k.name }}</b><small>{{ k.last_used_at ? t('上次使用：{when}', { when: ago(k.last_used_at) }) : t('还没用过') }}</small></div><button class="btn sm" @click="dropKey(k)">{{ t('删除') }}</button></div>
  <div v-if="session.sso || linked.length" class="set"><div class="grow"><b>{{ session.sso || t('单点登录') }}</b><small>{{ linked.length ? t('已绑定 {who}', { who: linked.map((i) => i.email || i.issuer).join('、') }) : t('绑定后可以用它登录这个账号') }}</small></div><button v-if="linked.length" class="btn" @click="unlink(linked[0])">{{ t('解除绑定') }}</button><button v-else class="btn" @click="link">{{ t('绑定') }}</button></div>
  <h3>{{ t('已登录的设备') }}</h3>
  <div v-for="s in sessions" :key="s.key" class="set"><component :is="/Mobile|iPhone|Android/.test(s.user_agent ?? '') ? Smartphone : Monitor" :size="20" class="dimmer" /><div class="grow"><b>{{ device(s.user_agent ?? '') }}<span v-if="s.current" class="tag" style="margin-left: 8px; background: var(--t-green)">{{ t('当前设备') }}</span></b><small>{{ s.ip }} · {{ ago(s.last_seen_at) }}</small></div><button v-if="!s.current" class="btn sm" @click="revoke(s.key)">{{ t('退出') }}</button></div>
  <button v-if="sessions.length > 1" class="btn danger" @click="revoke('others')">{{ t('退出其他所有设备') }}</button>
</template>

<style scoped>
.box { display: grid; gap: 10px; max-width: 320px; padding: 6px 0 14px; } .qr { max-width: none; grid-template-columns: 168px 1fr; gap: 22px; } .code { background: #fff; padding: 6px; border-radius: var(--r-2); height: 168px; } .code :deep(svg) { width: 100%; height: 100%; display: block; } code { font-family: var(--mono); user-select: all; word-break: break-all; }
.sub { padding-left: 14px !important; }
@media (max-width: 760px) { .qr { grid-template-columns: 1fr; } .code { width: 168px; } }
</style>
