<script setup lang="ts">
import { CircleCheckBig, FileQuestion } from '@lucide/vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { ApiError, get, post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { coverStyle } from '@/page/covers'
import { session } from '@/store/session'
import { toastError } from '@/store/ui'
import FormField, { type Question } from '@/database/FormField.vue'
import { visible } from '@/database/questions'
import PageIcon from '@/ui/PageIcon.vue'

const p = defineProps<{ id: string }>()
const form = ref<{ title: string; description: string; icon?: string; cover?: string; submit_label?: string; submit_color?: string; done_message?: string; record_user?: boolean; questions: Question[] } | null>(null), missing = ref(false), done = ref(false), busy = ref(false)
const vals = reactive<Record<string, any>>({}), errors = reactive<Record<string, string>>({})
onMounted(async () => { try { form.value = await get(`/forms/${p.id}`, { quiet401: true }); document.title = form.value!.title } catch (e) { if ((e as ApiError).code === 'login_required') location.href = `/login?next=${encodeURIComponent(location.pathname)}`; else missing.value = true } })
const asked = computed(() => visible(form.value?.questions ?? [], vals))
async function submit() {
  for (const k of Object.keys(errors)) delete errors[k]
  for (const q of asked.value) { const v = vals[q.id]; if (q.required && (v === undefined || v === null || v === '' || v === false || (Array.isArray(v) && !v.length))) errors[q.id] = t('请填写这一项') }
  const first = Object.keys(errors)[0]
  if (first) { document.getElementById('f-' + first)?.scrollIntoView({ block: 'center', behavior: 'smooth' }); return }
  busy.value = true
  try { await post(`/forms/${p.id}`, { values: Object.fromEntries(asked.value.map((q) => [q.id, vals[q.id]])) }); done.value = true } catch (e) { const x = e as ApiError; if (x.detail && ['field_required', 'invalid_value'].includes(x.code)) errors[x.detail] = x.message; else toastError(e) } finally { busy.value = false }
}
function again() { for (const k of Object.keys(vals)) delete vals[k]; done.value = false }
</script>

<template>
  <div class="fp scroll">
    <div v-if="missing" class="empty" style="height: 100%"><FileQuestion :size="40" :stroke-width="1.4" /><b>{{ t('这个表单不存在，或已停止收集') }}</b></div>
    <template v-else-if="form">
      <div class="cover" :style="form.cover ? coverStyle(form.cover) : undefined" />
      <form class="sheet" @submit.prevent="submit">
        <div v-if="done" class="empty"><CircleCheckBig :size="44" :stroke-width="1.4" style="color: var(--ok); opacity: 1" /><b style="font-size: 18px; color: var(--fg)">{{ form.done_message || t('已收到，谢谢！') }}</b><button type="button" class="btn" @click="again">{{ t('再填一份') }}</button></div>
        <template v-else>
          <header><PageIcon v-if="form.icon" :icon="form.icon" :size="52" /><h1>{{ form.title }}</h1><p v-if="form.description" class="dim">{{ form.description }}</p></header>
          <div v-for="q in asked" :id="'f-' + q.id" :key="q.id"><FormField :q="q" :model-value="vals[q.id]" :error="errors[q.id]" @update:model-value="vals[q.id] = $event; delete errors[q.id]" /></div>
          <button class="btn primary lg" :disabled="busy" :style="{ justifySelf: 'start', ...(form.submit_color ? { background: `var(--c-${form.submit_color})`, borderColor: 'transparent', color: 'var(--bg)' } : {}) }">{{ form.submit_label || t('提交') }}</button>
          <small v-if="form.record_user && session.user" class="dim">{{ t('以 {name} 的身份提交', { name: session.user.name }) }}</small>
        </template>
      </form>
      <footer>{{ t('由 Gotion 提供 · 请不要在表单里填写密码') }}</footer>
    </template>
  </div>
</template>

<style scoped>
.fp { height: 100dvh; background: var(--bg-side); }
.cover { height: 170px; background: linear-gradient(120deg, var(--b-green), var(--b-yellow) 60%, var(--b-orange)); }
.sheet { max-width: 660px; margin: -60px auto 0; padding: 36px 40px 40px; background: var(--bg); border-radius: var(--r-4); box-shadow: var(--shadow-2); display: grid; gap: 26px; position: relative; }
h1 { font-size: 28px; font-weight: 700; line-height: 1.25; margin-top: 8px; } header p { white-space: pre-wrap; margin-top: 8px; }
footer { text-align: center; padding: 24px; font-size: 12px; color: var(--fg-3); }
@media (max-width: 760px) { .sheet { margin: -40px 10px 0; padding: 24px 20px; } }
</style>
