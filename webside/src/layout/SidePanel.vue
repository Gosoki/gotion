<script setup lang="ts">
/** 从侧边栏旁滑出的面板：收件箱、回收站共用。 */
import { X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { isMobile, prefs } from '@/store/ui'
import { useLayer } from '@/ui/floating'

const p = defineProps<{ title: string; name: string }>()
const emit = defineEmits<{ close: [] }>()
const el = ref<HTMLElement | null>(null), left = computed(() => (prefs.sidebarOpen && !isMobile.value ? prefs.sidebarWidth : 0))
// 再点一次侧边栏上的同名按钮是「收起」，不能被当作点到外部
useLayer(el, () => emit('close'), { ignore: () => document.querySelector(`[data-panel="${p.name}"]`) })
</script>

<template>
  <aside ref="el" class="sp" :style="{ left: left + 'px' }" :aria-label="title"><header><h2 class="grow">{{ title }}</h2><slot name="tools" /><button class="icon-btn" :aria-label="t('关闭')" @click="emit('close')"><X :size="17" /></button></header><slot /></aside>
</template>

<style scoped>
.sp { position: fixed; top: 0; bottom: 0; width: 420px; max-width: 100vw; z-index: 43; background: var(--bg-raise); border-right: 1px solid var(--line); box-shadow: var(--shadow-2); display: flex; flex-direction: column; animation: in .18s var(--ease); } @keyframes in { from { transform: translateX(-24px); opacity: 0; } }
header { display: flex; align-items: center; gap: 2px; padding: 11px 10px 8px 18px; } h2 { font-size: 15px; font-weight: 650; }
@media (max-width: 760px) { .sp { width: 100vw; } }
</style>
