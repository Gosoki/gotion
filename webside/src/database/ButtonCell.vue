<script setup lang="ts">
import { Zap } from '@lucide/vue'
import { ref } from 'vue'
import { post } from '@/lib/api'
import { confetti } from '@/lib/confetti'
import { t } from '@/lib/i18n'
import { isLocked } from '@/store/records'
import { absorb } from '@/store/tx'
import { toast, toastError } from '@/store/ui'
import type { Page, Prop } from '@/types'

const p = defineProps<{ row: Page; prop: Prop }>(), busy = ref(false)
async function run() {
  if (!p.prop.config.actions?.length) { toast(t('这个按钮还没有设置动作')); return }
  busy.value = true
  try { const r = await post('/buttons/run', { page_id: p.row.id, prop_id: p.prop.id }); absorb(r); if (!r.error && p.prop.config.actions.some((a: any) => a.type === 'confetti')) confetti(); if (r.error) toast(t('动作没有全部完成：{e}', { e: r.error }), { kind: 'error' }) } catch (e) { toastError(e) } finally { busy.value = false }
}
</script>

<template><button v-if="!row.from" class="btn sm" :disabled="busy || isLocked(prop)" @click.stop="run"><Zap :size="13" /><span class="ellipsis">{{ prop.config.label || prop.name }}</span></button></template>

<style scoped>.btn { height: 24px; max-width: 100%; }</style>
