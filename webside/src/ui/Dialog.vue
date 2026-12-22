<script setup lang="ts">
import { X } from '@lucide/vue'
import { onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { useLayer } from './floating'

defineProps<{ title?: string; width?: number | string; height?: string; bare?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const el = ref<HTMLElement | null>(null)
useLayer(el, () => emit('close'))
onMounted(() => (el.value!.querySelector<HTMLElement>('[autofocus]') ?? el.value!).focus({ preventScroll: true }))
/** Tab 不跑出对话框 */
function trap(e: KeyboardEvent) {
  if (e.key !== 'Tab') return
  const f = [...el.value!.querySelectorAll<HTMLElement>('button,a[href],input,textarea,select,[tabindex="0"]')].filter((x) => x.offsetParent && !(x as HTMLButtonElement).disabled)
  const first = f[0], last = f.at(-1)
  if (!first || !last) return
  if (e.shiftKey && (document.activeElement === first || document.activeElement === el.value)) { e.preventDefault(); last.focus() }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
}
</script>

<template>
  <Teleport to="body">
    <div class="scrim">
      <div ref="el" class="dialog" role="dialog" aria-modal="true" tabindex="-1" :aria-label="title" :style="{ width: typeof width === 'number' ? width + 'px' : (width ?? '460px'), height }" @keydown="trap">
        <header v-if="title && !bare"><h2>{{ title }}</h2><button class="icon-btn" :aria-label="t('关闭')" @click="emit('close')"><X :size="17" /></button></header>
        <slot />
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.dialog { outline: none; }
header { display: flex; align-items: center; justify-content: space-between; padding: 16px 16px 6px 22px; }
h2 { font-size: 16px; font-weight: 600; }
</style>
