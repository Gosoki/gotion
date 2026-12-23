<script setup lang="ts">
/** 裁剪图片：拖边角或整体移动，可锁定比例，也能用方向键微调。 */
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import Dialog from '@/ui/Dialog.vue'
import { dragBox, fitBox, FULL, readCrop, type Box, type Crop } from './crop'

const p = defineProps<{ src: string; crop: unknown }>()
const emit = defineEmits<{ close: []; done: [Crop | null] }>()
const old = readCrop(p.crop), box = ref<Box>(old ? { x: old.x, y: old.y, w: old.w, h: old.h } : { ...FULL }), size = ref<{ w: number; h: number } | null>(null), failed = ref(false), stage = ref<HTMLElement | null>(null)
const ratios = computed(() => [{ k: 0, label: t('自由') }, { k: size.value ? size.value.w / size.value.h : 1, label: t('原比例') }, { k: 1, label: '1:1' }, { k: 4 / 3, label: '4:3' }, { k: 3 / 2, label: '3:2' }, { k: 16 / 9, label: '16:9' }])
const picked = ref(0), ratio = computed(() => { const k = ratios.value[picked.value]!.k; return k && size.value ? (k * size.value.h) / size.value.w : null })
function pick(i: number) { picked.value = i; if (ratio.value) box.value = fitBox(box.value, ratio.value) }
const handles = computed(() => (ratio.value ? ['nw', 'ne', 'sw', 'se'] : ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']))
function drag(e: PointerEvent, at: string) {
  const r = stage.value!.getBoundingClientRect(), b = { ...box.value }, x0 = e.clientX, y0 = e.clientY, id = e.pointerId
  const move = (m: PointerEvent) => { if (m.pointerId === id) box.value = dragBox(b, at, (m.clientX - x0) / r.width, (m.clientY - y0) / r.height, ratio.value) }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', up) }
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', up)
}
/** 方向键移动，按住 Shift 改大小 */
function key(e: KeyboardEvent) {
  const d = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, number[]>)[e.key]
  if (e.key === 'Enter') { e.preventDefault(); return done() }
  if (!d) return
  e.preventDefault()
  box.value = dragBox(box.value, e.shiftKey ? 'se' : 'move', d[0]! * 0.01, d[1]! * 0.01, e.shiftKey ? ratio.value : null)
}
const place = computed(() => ({ left: box.value.x * 100 + '%', top: box.value.y * 100 + '%', width: box.value.w * 100 + '%', height: box.value.h * 100 + '%' }))
const px = computed(() => size.value && { w: Math.max(1, Math.round(size.value.w * box.value.w)), h: Math.max(1, Math.round(size.value.h * box.value.h)) })
const whole = computed(() => box.value.w > 0.999 && box.value.h > 0.999)
function done() {
  if (!px.value) return
  const n = (v: number) => +v.toFixed(5), b = box.value
  emit('done', whole.value ? null : { x: n(b.x), y: n(b.y), w: n(b.w), h: n(b.h), r: n(px.value.w / px.value.h), px: px.value.w })
}
</script>

<template>
  <Dialog :title="t('裁剪图片')" width="min(760px, 94vw)" @close="emit('close')">
    <div class="area">
      <div v-if="failed" class="empty">{{ t('图片无法显示') }}</div>
      <div v-else ref="stage" class="stage">
        <img :src="src" alt="" draggable="false" @load="size = { w: ($event.target as HTMLImageElement).naturalWidth || 1, h: ($event.target as HTMLImageElement).naturalHeight || 1 }" @error="failed = true">
        <div v-if="size" class="shade"><i :style="place" /></div>
        <div v-if="size" class="box" role="group" tabindex="0" autofocus :aria-label="t('裁剪范围')" :style="place" @keydown="key" @pointerdown.prevent="($event.currentTarget as HTMLElement).focus(); drag($event, 'move')">
          <i v-for="h in handles" :key="h" :class="'h ' + h" @pointerdown.prevent.stop="drag($event, h)" />
        </div>
      </div>
    </div>
    <div class="bar">
      <div class="rs" role="radiogroup" :aria-label="t('比例')"><button v-for="(r, i) in ratios" :key="i" class="btn sm" role="radio" :aria-checked="picked === i" :class="{ on: picked === i }" @click="pick(i)">{{ r.label }}</button></div>
      <span v-if="px" class="px">{{ px.w }} × {{ px.h }}</span>
    </div>
    <footer>
      <small>{{ t('原图会保留，随时可以重新裁；能看到这一页的人也能打开原图。') }}</small>
      <button class="btn" :disabled="whole" @click="picked = 0; box = { ...FULL }">{{ t('还原整张') }}</button><button class="btn primary" :disabled="!px" @click="done">{{ t('完成') }}</button>
    </footer>
  </Dialog>
</template>

<style scoped>
.area { display: grid; place-items: center; margin: 8px 22px 0; padding: 14px; min-height: 180px; background: var(--bg-soft); border-radius: var(--r-3); overflow: hidden; }
.stage { position: relative; line-height: 0; user-select: none; touch-action: none; } .stage img { display: block; max-width: 100%; max-height: 54vh; -webkit-user-drag: none; }
.box { position: absolute; cursor: move; touch-action: none; outline: none; border: 1.5px solid #fff; }
.shade { position: absolute; inset: 0; overflow: hidden; } .shade i { position: absolute; box-shadow: 0 0 0 9999px rgba(16, 15, 12, .55); }
.box:focus-visible { border-color: var(--accent); }
.h { position: absolute; width: 28px; height: 28px; translate: -50% -50%; touch-action: none; } .h::after { content: ""; position: absolute; inset: 8px; border-radius: 3px; background: #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, .35); }
.nw { left: 0; top: 0; cursor: nwse-resize; } .n { left: 50%; top: 0; cursor: ns-resize; } .ne { left: 100%; top: 0; cursor: nesw-resize; } .e { left: 100%; top: 50%; cursor: ew-resize; }
.se { left: 100%; top: 100%; cursor: nwse-resize; } .s { left: 50%; top: 100%; cursor: ns-resize; } .sw { left: 0; top: 100%; cursor: nesw-resize; } .w { left: 0; top: 50%; cursor: ew-resize; }
.bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 12px 22px 0; } .rs { display: flex; gap: 6px; flex-wrap: wrap; } .rs .on { background: var(--accent-soft); color: var(--accent-text); border-color: transparent; }
.px { color: var(--fg-2); font-size: 14px; font-variant-numeric: tabular-nums; }
footer { display: flex; align-items: center; gap: 8px; padding: 14px 22px 18px; } footer small { flex: 1; color: var(--fg-3); font-size: 14px; line-height: 1.5; }
@media (max-width: 760px) { footer { flex-wrap: wrap; justify-content: flex-end; } footer small { flex: 1 0 100%; } .area { margin-inline: 14px; } }
</style>
