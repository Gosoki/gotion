<script setup lang="ts">
import { BadgeCheck } from '@lucide/vue'
import { computed } from 'vue'
import { formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { member } from '@/store/records'
import type { PageSettings } from '@/types'
import { vTip } from './floating'

const p = withDefaults(defineProps<{ of?: PageSettings; size?: number }>(), { size: 16 })
const v = computed(() => p.of?.verified), stale = computed(() => !!v.value?.until && v.value.until < Date.now())
const tip = computed(() => (!v.value ? '' : stale.value ? t('验证已过期，内容可能不再准确') : v.value.until ? t('{name} 已验证，有效至 {time}', { name: member(v.value.by)?.name ?? '—', time: formatStamp(v.value.until) }) : t('{name} 已验证', { name: member(v.value.by)?.name ?? '—' })))
</script>

<template><span v-if="v" v-tip="tip" class="vb" :class="{ stale }" role="img" :aria-label="tip"><BadgeCheck :size="size" /></span></template>

<style scoped>.vb { display: inline-grid; flex: none; color: var(--accent); } .stale { color: var(--fg-4); }</style>
