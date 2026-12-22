<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { get, post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { loadSession, session } from '@/store/session'
import { toastError } from '@/store/ui'
import PageIcon from '@/ui/PageIcon.vue'
import AuthFrame from './AuthFrame.vue'

const p = defineProps<{ token: string }>()
const router = useRouter(), info = ref<any>(null), error = ref(''), busy = ref(false)
onMounted(async () => { try { info.value = await get(`/invites/${p.token}`) } catch (e) { error.value = (e as Error).message } })
const title = computed(() => (error.value ? t('邀请链接已失效') : info.value ? t('加入「{name}」', { name: info.value.workspace.name }) : ''))
async function accept() {
  busy.value = true
  try {
    const r = await post(`/invites/${p.token}/accept`)
    localStorage.setItem('gotion:last-ws', r.workspace_id)
    session.ready = false
    await loadSession()
    await router.push('/')
  } catch (e) { toastError(e) } finally { busy.value = false }
}
</script>

<template>
  <AuthFrame :title="title" :sub="info && info.invited_by ? t('{name} 邀请你一起协作', { name: info.invited_by }) : ''">
    <div v-if="info" class="col" style="gap: 12px; margin-top: 24px">
      <div class="card row"><PageIcon v-if="info.workspace.icon" :icon="info.workspace.icon" :size="22" /><b>{{ info.workspace.name }}</b></div>
      <button v-if="session.user" class="btn primary lg" :disabled="busy" @click="accept">{{ info.already_member ? t('打开工作区') : t('加入') }}</button>
      <template v-else><RouterLink class="btn primary lg" :to="{ path: '/signup', query: { invite: token } }">{{ t('注册并加入') }}</RouterLink><RouterLink class="btn lg" :to="{ path: '/login', query: { invite: token } }">{{ t('已有账号，登录') }}</RouterLink></template>
      <p v-if="session.user" class="hint">{{ t('当前登录：{email}', { email: session.user.email }) }}</p>
    </div>
    <p v-if="error" class="dim">{{ t('请向邀请你的人要一个新链接。') }} <RouterLink to="/">{{ t('回到首页') }}</RouterLink></p>
  </AuthFrame>
</template>

<style scoped>.card { padding: 14px; border: 1px solid var(--line); border-radius: var(--r-3); }</style>
