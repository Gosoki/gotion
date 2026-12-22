<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { post } from '@/lib/api'
import { locale, LOCALES, t } from '@/lib/i18n'
import { loadSession, session } from '@/store/session'
import { changeLocale, toastError } from '@/store/ui'
import AuthFrame from './AuthFrame.vue'

const p = defineProps<{ mode: 'login' | 'signup' }>()
const route = useRoute(), router = useRouter()
const email = ref(''), password = ref(''), name = ref(''), code = ref(''), workspace = ref(''), needCode = ref(false), busy = ref(false), forgot = ref(false)
const invite = computed(() => String(route.query.invite ?? '') || null)
const next = computed(() => { const n = String(route.query.next ?? '/'); return n.startsWith('/') && !n.startsWith('//') ? n : '/' })

async function submit() {
  busy.value = true
  try {
    if (p.mode === 'signup') {
      const r = await post('/auth/register', { email: email.value, name: name.value, password: password.value, workspace_name: workspace.value, invite: invite.value, locale: locale.value, tz_offset: -new Date().getTimezoneOffset() })
      localStorage.setItem('gotion:last-ws', r.workspace_id)
    } else {
      const r = await post('/auth/login', { email: email.value, password: password.value, code: code.value || undefined })
      if (r.totp_required) { needCode.value = true; return }
    }
    session.ready = false
    await loadSession()
    await router.push(invite.value && p.mode === 'login' ? `/invite/${invite.value}` : next.value)
  } catch (e) { toastError(e) } finally { busy.value = false }
}
</script>

<template>
  <AuthFrame :title="mode === 'login' ? t('欢迎回来') : session.firstRun ? t('创建管理员账号') : t('创建账号')" :sub="mode === 'signup' && session.firstRun ? (session.hasLegacy ? t('注册后会自动导入旧版 gotion 的全部数据库。') : t('第一个注册的人将成为这个实例的管理员。')) : ''">
    <form class="col form" @submit.prevent="submit">
      <template v-if="!needCode">
        <div v-if="mode === 'signup'" class="field"><label for="n">{{ t('你的名字') }}</label><input id="n" v-model="name" class="input" autocomplete="name" required autofocus></div>
        <div class="field"><label for="e">{{ t('邮箱') }}</label><input id="e" v-model="email" class="input" type="email" autocomplete="username" required :autofocus="mode === 'login'"></div>
        <div class="field"><label for="p">{{ t('密码') }}</label><input id="p" v-model="password" class="input" type="password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" required :minlength="mode === 'signup' ? 8 : undefined" :placeholder="mode === 'signup' ? t('至少 8 位') : ''"></div>
        <div v-if="mode === 'signup' && !invite" class="field"><label for="w">{{ t('工作区名称') }}</label><input id="w" v-model="workspace" class="input" :placeholder="name ? t('{name} 的工作区', { name }) : t('可以留空')"></div>
      </template>
      <div v-else class="field"><label for="c">{{ t('两步验证码') }}</label><input id="c" v-model="code" class="input num" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required autofocus placeholder="000000"></div>
      <button class="btn primary lg" :disabled="busy"><span v-if="busy" class="spinner" />{{ mode === 'login' ? t('登录') : t('开始使用') }}</button>
    </form>
    <p v-if="mode === 'login'" class="foot">
      <RouterLink v-if="session.allowSignup || invite" :to="{ path: '/signup', query: route.query }">{{ t('还没有账号？注册') }}</RouterLink>
      <button @click="forgot = !forgot">{{ t('忘记密码？') }}</button>
    </p>
    <p v-else-if="!session.firstRun" class="foot"><RouterLink :to="{ path: '/login', query: route.query }">{{ t('已有账号？登录') }}</RouterLink></p>
    <p v-if="forgot" class="hint">{{ t('请联系管理员，在「设置 → 实例管理」里为你生成一次性重设链接。') }}</p>
    <div class="langs"><button v-for="l in LOCALES" :key="l.id" :class="{ on: locale === l.id }" @click="changeLocale(l.id)">{{ l.name }}</button></div>
  </AuthFrame>
</template>

<style scoped>
.form { gap: 14px; }
.form .btn { margin-top: 4px; }
.foot { display: flex; justify-content: space-between; margin-top: 16px; font-size: 13px; color: var(--fg-2); }
.foot a:hover, .foot button:hover { color: var(--accent-text); }
.hint { margin-top: 12px; padding: 10px 12px; background: var(--bg-soft); border-radius: var(--r-2); }
.langs { display: flex; gap: 14px; margin-top: 40px; font-size: 13px; color: var(--fg-3); }
.langs .on { color: var(--fg); font-weight: 500; }
</style>
