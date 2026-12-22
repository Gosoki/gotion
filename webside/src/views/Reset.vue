<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { toast, toastError } from '@/store/ui'
import AuthFrame from './AuthFrame.vue'

const p = defineProps<{ token: string }>()
const router = useRouter(), pw = ref(''), busy = ref(false)
async function submit() {
  busy.value = true
  try { await post('/auth/reset', { token: p.token, password: pw.value }); toast(t('密码已更新，请重新登录'), { kind: 'success' }); await router.push('/login') } catch (e) { toastError(e) } finally { busy.value = false }
}
</script>

<template>
  <AuthFrame :title="t('重设密码')">
    <form class="col" style="gap: 14px" @submit.prevent="submit"><div class="field"><label for="p">{{ t('新密码') }}</label><input id="p" v-model="pw" class="input" type="password" autocomplete="new-password" minlength="8" required autofocus :placeholder="t('至少 8 位')"></div><button class="btn primary lg" :disabled="busy">{{ t('更新密码') }}</button></form>
  </AuthFrame>
</template>
