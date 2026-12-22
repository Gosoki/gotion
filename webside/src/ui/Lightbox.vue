<script setup lang="ts">
/** 图片灯箱：滚轮/双击缩放、拖动、左右切换。 */
import { ChevronLeft, ChevronRight, Download, X } from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { lightbox } from '@/editor/lightbox'
import { t } from '@/lib/i18n'
import { clamp } from '@/lib/util'

const z = ref(1), x = ref(0), y = ref(0)
const list = computed(() => lightbox.value?.list ?? []), at = computed(() => list.value.findIndex((i) => i.src === lightbox.value?.src))
const reset = () => { z.value = 1; x.value = y.value = 0 }
watch(() => lightbox.value?.src, reset)
const close = () => { lightbox.value = null }
function go(d: number) { const n = list.value[(at.value + d + list.value.length) % list.value.length]; if (n) lightbox.value = { ...n, list: list.value } }
function key(e: KeyboardEvent) {
  if (e.key === 'Escape') close(); else if (e.key === 'ArrowLeft' && list.value.length > 1) go(-1); else if (e.key === 'ArrowRight' && list.value.length > 1) go(1); else return
  e.preventDefault(); e.stopPropagation()
}
function wheel(e: WheelEvent) { const k = clamp(z.value * Math.exp(-e.deltaY / 300), 1, 8), cx = e.clientX - innerWidth / 2, cy = e.clientY - innerHeight / 2; x.value = cx - (cx - x.value) * (k / z.value); y.value = cy - (cy - y.value) * (k / z.value); z.value = k; if (k === 1) reset() }
function drag(e: PointerEvent) {
  if (z.value === 1) return
  const x0 = e.clientX - x.value, y0 = e.clientY - y.value, move = (m: PointerEvent) => { x.value = m.clientX - x0; y.value = m.clientY - y0 }, up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up) }
  addEventListener('pointermove', move); addEventListener('pointerup', up)
}
onMounted(() => addEventListener('keydown', key, true))
onUnmounted(() => removeEventListener('keydown', key, true))
</script>

<template>
  <Teleport to="body"><div v-if="lightbox" class="lb" role="dialog" :aria-label="t('查看图片')" @click.self="close" @wheel.prevent="wheel">
    <img :src="lightbox.src" :alt="lightbox.name" :style="{ transform: `translate(${x}px,${y}px) scale(${z})`, cursor: z > 1 ? 'grab' : 'zoom-in' }" draggable="false" @pointerdown.prevent="drag" @dblclick="z > 1 ? reset() : (z = 2.5)">
    <header><span class="ellipsis">{{ lightbox.name }}</span><small v-if="list.length > 1">{{ at + 1 }} / {{ list.length }}</small><span class="grow" /><a :href="lightbox.src + (lightbox.src.startsWith('/api/') ? '?download=1' : '')" target="_blank" :aria-label="t('下载')"><Download :size="18" /></a><button :aria-label="t('关闭')" @click="close"><X :size="20" /></button></header>
    <template v-if="list.length > 1"><button class="nav" style="left: 16px" :aria-label="t('上一张')" @click="go(-1)"><ChevronLeft :size="24" /></button><button class="nav" style="right: 16px" :aria-label="t('下一张')" @click="go(1)"><ChevronRight :size="24" /></button></template>
  </div></Teleport>
</template>

<style scoped>
.lb { position: fixed; inset: 0; z-index: 95; background: rgba(16, 15, 12, .9); display: grid; place-items: center; animation: fade .15s; overflow: hidden; color: #f1efe8; touch-action: none; }
img { max-width: 92vw; max-height: 86vh; border-radius: 4px; user-select: none; }
header { position: absolute; inset: 0 0 auto; display: flex; align-items: center; gap: 14px; padding: 12px 18px; background: linear-gradient(rgba(0, 0, 0, .5), transparent); } header a, header button { display: grid; padding: 6px; opacity: .8; } header :is(a, button):hover { opacity: 1; }
.nav { position: absolute; top: 50%; translate: 0 -50%; width: 44px; height: 44px; border-radius: 50%; background: rgba(255, 255, 255, .12); display: grid; place-items: center; } .nav:hover { background: rgba(255, 255, 255, .22); }
</style>
