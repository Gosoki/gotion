<script setup lang="ts">
import { Monitor, Smartphone } from '@lucide/vue'
import { renderSVG } from 'uqr'
import { onMounted, ref } from 'vue'
import { del, get, post } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { pickFiles } from '@/lib/util'
import { uploadFile } from '@/store/files'
import { saveMe, session } from '@/store/session'
import { promptBox, toast, toastError } from '@/store/ui'
import Avatar from '@/ui/Avatar.vue'

defineOptions({ inheritAttrs: false })

const name = ref(session.user!.name), sessions = ref<any[]>([]), pw = ref<{ current: string; next: string } | null>(null), totp = ref<{ secret: string; uri: string } | null>(null), code = ref('')
const safe = async (f: () => Promise<unknown>) => { try { await f() } catch (e) { toastError(e) } }
const load = () => safe(async () => { sessions.value = await get('/me/sessions') })
onMounted(load)
const rename = () => { if (name.value.trim() && name.value !== session.user!.name) void safe(() => saveMe({ name: name.value.trim() })) }
const avatar = () => safe(async () => { const [f] = await pickFiles('image/*'); if (f) await saveMe({ avatar: (await uploadFile(f)).url }) })
const savePw = () => safe(async () => { await post('/me/password', { current: pw.value!.current, new: pw.value!.next }); pw.value = null; toast(t('密码已更新，其他设备需要重新登录'), { kind: 'success' }); void load() })
const setup = () => safe(async () => { totp.value = await post('/me/totp/setup') })
const enable = () => safe(async () => { session.user = await post('/me/totp/enable', { secret: totp.value!.secret, code: code.value.replace(/\s/g, '') }); totp.value = null; code.value = ''; toast(t('两步验证已开启'), { kind: 'success' }) })
async function disable() { const password = await promptBox({ title: t('关闭两步验证'), text: t('请输入密码确认。'), input: { value: '', type: 'password' }, danger: true }); if (password) await safe(async () => { session.user = await post('/me/totp/disable', { password }) }) }
const revoke = (k: string) => safe(async () => { await del(`/me/sessions/${k}`); void load() })
const device = (ua: string) => { const os = /iPhone|iPad/.test(ua) ? 'iOS' : /Android/.test(ua) ? 'Android' : /Mac/.test(ua) ? 'macOS' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : t('未知设备'), b = /Edg\//.test(ua) ? 'Edge' : /Firefox/.test(ua) ? 'Firefox' : /Chrome/.test(ua) ? 'Chrome' : /Safari/.test(ua) ? 'Safari' : ''; return [b, os].filter(Boolean).join(' · ') }
</script>

<template>
  <h2>{{ t('我的账号') }}</h2>
  <div class="row" style="gap: 18px"><button v-tip="t('更换头像')" @click="avatar"><Avatar :user="session.user" :size="64" /></button><div class="field grow" style="max-width: 300px"><label for="nm">{{ t('名称') }}</label><input id="nm" v-model="name" class="input" @blur="rename" @keydown.enter="rename"></div><button v-if="session.user!.avatar" class="btn sm ghost" style="align-self: flex-end" @click="safe(() => saveMe({ avatar: null }))">{{ t('移除头像') }}</button></div>
  <h3>{{ t('登录与安全') }}</h3>
  <div class="set"><div class="grow"><b>{{ t('邮箱') }}</b><small>{{ session.user!.email }}</small></div></div>
  <div class="set"><div class="grow"><b>{{ t('密码') }}</b><small>{{ t('至少 8 位') }}</small></div><button v-if="!pw" class="btn" @click="pw = { current: '', next: '' }">{{ t('修改密码') }}</button></div>
  <form v-if="pw" class="box" @submit.prevent="savePw"><input v-model="pw.current" class="input" type="password" autocomplete="current-password" :placeholder="t('当前密码')" autofocus><input v-model="pw.next" class="input" type="password" autocomplete="new-password" minlength="8" :placeholder="t('新密码')"><div class="row"><button class="btn primary">{{ t('更新密码') }}</button><button type="button" class="btn" @click="pw = null">{{ t('取消') }}</button></div></form>
  <div class="set"><div class="grow"><b>{{ t('两步验证') }}</b><small>{{ session.user!.totp ? t('已开启，登录时需要验证器里的 6 位数字') : t('登录时额外输入验证器 App 里的 6 位数字') }}</small></div><button v-if="session.user!.totp" class="btn danger" @click="disable">{{ t('关闭') }}</button><button v-else-if="!totp" class="btn" @click="setup">{{ t('开启') }}</button></div>
  <form v-if="totp" class="box qr" @submit.prevent="enable"><!-- eslint-disable-next-line vue/no-v-html --><div class="code" v-html="renderSVG(totp.uri, { border: 1 })" /><div class="col"><p class="dim">{{ t('用验证器 App 扫描二维码，再输入它显示的 6 位数字。') }}</p><p class="hint">{{ t('不能扫码？手动输入密钥：') }}<code>{{ totp.secret }}</code></p><input v-model="code" class="input" inputmode="numeric" autocomplete="one-time-code" placeholder="000000" maxlength="7" autofocus style="width: 140px; letter-spacing: .2em"><div class="row"><button class="btn primary" :disabled="code.replace(/\s/g, '').length !== 6">{{ t('开启') }}</button><button type="button" class="btn" @click="totp = null">{{ t('取消') }}</button></div></div></form>
  <h3>{{ t('已登录的设备') }}</h3>
  <div v-for="s in sessions" :key="s.key" class="set"><component :is="/Mobile|iPhone|Android/.test(s.user_agent ?? '') ? Smartphone : Monitor" :size="20" class="dimmer" /><div class="grow"><b>{{ device(s.user_agent ?? '') }}<span v-if="s.current" class="tag" style="margin-left: 8px; background: var(--t-green)">{{ t('当前设备') }}</span></b><small>{{ s.ip }} · {{ ago(s.last_seen_at) }}</small></div><button v-if="!s.current" class="btn sm" @click="revoke(s.key)">{{ t('退出') }}</button></div>
  <button v-if="sessions.length > 1" class="btn danger" @click="revoke('others')">{{ t('退出其他所有设备') }}</button>
</template>

<style scoped>
.box { display: grid; gap: 10px; max-width: 320px; padding: 6px 0 14px; } .qr { max-width: none; grid-template-columns: 168px 1fr; gap: 22px; } .code { background: #fff; padding: 6px; border-radius: var(--r-2); height: 168px; } .code :deep(svg) { width: 100%; height: 100%; display: block; } code { font-family: var(--mono); user-select: all; word-break: break-all; }
@media (max-width: 760px) { .qr { grid-template-columns: 1fr; } .code { width: 168px; } }
</style>
