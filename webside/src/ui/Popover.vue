<script setup lang="ts">
import type { Placement } from '@floating-ui/dom'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Anchor } from '@/store/ui'
import { place, useLayer } from './floating'

const p = withDefaults(defineProps<{ anchor: Anchor; placement?: Placement; width?: number | string; gap?: number; autofocus?: boolean; matchWidth?: boolean; pad?: boolean }>(), { placement: 'bottom-start', gap: 4, autofocus: true })
const emit = defineEmits<{ close: [] }>()
const el = ref<HTMLElement | null>(null)
let stop: (() => void) | undefined
const attach = () => { stop?.(); if (el.value) stop = place(p.anchor, el.value, p.placement, p.gap) }
useLayer(el, () => emit('close'), { ignore: () => (p.anchor instanceof Element ? p.anchor : null) })
onMounted(() => {
  if (p.matchWidth && p.anchor instanceof Element) el.value!.style.minWidth = `${p.anchor.getBoundingClientRect().width}px`
  attach()
  if (p.autofocus) (el.value!.querySelector<HTMLElement>('[autofocus],input,textarea') ?? el.value!).focus({ preventScroll: true })
})
watch(() => p.anchor, attach)
onBeforeUnmount(() => stop?.())
</script>

<template>
  <Teleport to="body">
    <div ref="el" class="pop" :class="{ pad }" tabindex="-1" role="dialog" :style="{ width: typeof width === 'number' ? width + 'px' : width }" @contextmenu.stop><slot /></div>
  </Teleport>
</template>

<style scoped>
.pop { outline: none; }
.pop.pad { padding: 12px; }
</style>
