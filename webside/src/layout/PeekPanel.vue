<script setup lang="ts">
/** 侧边 / 居中预览。侧边模式下主页面仍可编辑，拉宽即是分屏。 */
import { computed, onMounted, onUnmounted } from 'vue'
import PageView from '@/page/PageView.vue'
import { closePeek } from '@/store/nav'
import { asking, menu, panels, prefs } from '@/store/ui'
import { isInput } from '@/lib/util'
import { topLayer } from '@/ui/floating'

defineProps<{ id: string; as: 'side' | 'center' }>()

const max = () => innerWidth - (prefs.sidebarOpen ? prefs.sidebarWidth : 0) - 360
const width = computed(() => Math.max(420, Math.min(prefs.peekWidth, max())))
function resize(e: PointerEvent) {
  const x0 = e.clientX, w0 = width.value
  const move = (m: PointerEvent) => { prefs.peekWidth = Math.max(420, Math.min(max(), w0 - (m.clientX - x0))) }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up) }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
function key(e: KeyboardEvent) {
  if (e.key !== 'Escape' || e.defaultPrevented || topLayer() || menu.value || asking.value || panels.palette) return
  if (isInput(e.target)) { (e.target as HTMLElement).blur(); return }
  closePeek()
}
onMounted(() => addEventListener('keydown', key))
onUnmounted(() => removeEventListener('keydown', key))
</script>

<template>
  <div v-if="as === 'side'" class="side" :style="{ width: width + 'px' }"><div class="grip" @pointerdown.prevent="resize" /><PageView :key="id" :id="id" peek="side" /></div>
  <div v-else class="scrim" @pointerdown.self="closePeek"><div class="center"><PageView :key="id" :id="id" peek="center" /></div></div>
</template>

<style scoped>
.side { flex: none; height: 100%; position: relative; border-left: 1px solid var(--line); background: var(--bg); animation: in .2s var(--ease); }
@keyframes in { from { transform: translateX(30px); opacity: 0; } }
.grip { position: absolute; left: -3px; top: 0; bottom: 0; width: 6px; cursor: col-resize; z-index: 5; }
.grip:hover { background: linear-gradient(90deg, transparent 2px, var(--accent) 2px 4px, transparent 4px); }
.scrim { z-index: 40; padding: 44px 48px; }
.center { width: min(980px, 100%); height: 100%; background: var(--bg); border-radius: var(--r-4); overflow: hidden; box-shadow: var(--shadow-3); animation: rise .2s var(--ease); }
</style>
