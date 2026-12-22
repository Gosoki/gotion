<script setup lang="ts">
/** 演示：把页面直接当幻灯片放。有分割线就按分割线翻页，否则按一、二级标题翻页。内容是打开那一刻的快照。 */
import { ChevronLeft, ChevronRight, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { coverStyle } from '@/page/covers'
import { rec } from '@/store/records'
import { isMobile } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import PageIcon from '@/ui/PageIcon.vue'
import { useLayer } from '@/ui/floating'

const p = defineProps<{ id: string }>()
const emit = defineEmits<{ close: [] }>()
const page = computed(() => rec.get(p.id)), root = ref<HTMLElement | null>(null), body = ref<HTMLElement | null>(null), fit = ref<HTMLElement | null>(null)
const at = ref(0), scale = ref(1), idle = ref(false)

function split(): Element[][] {
  const src = document.querySelector(`[data-page="${p.id}"] .ProseMirror`)
  if (!src) return []
  const all = [...src.children].filter((x) => !x.matches('.ProseMirror-gapcursor, .ProseMirror-widget')), byLine = all.some((x) => x.matches('hr'))
  const out: Element[][] = [[]]
  for (const x of all) {
    if (byLine ? x.matches('hr') : x.matches('h1, h2') && out.at(-1)!.length) out.push([])
    if (!x.matches('hr')) out.at(-1)!.push(x)
  }
  return out.filter((s) => s.some((x) => x.textContent?.trim() || x.querySelector('img, video, svg, canvas, iframe')))
}
/** 复制成静态内容：去掉可编辑状态和占位提示 */
function still(x: Element) {
  const n = x.cloneNode(true) as HTMLElement
  for (const e of [n, ...n.querySelectorAll<HTMLElement>('*')]) { e.removeAttribute('contenteditable'); e.classList.remove('is-empty', 'bsel', 'sel', 'ProseMirror-selectednode'); e.removeAttribute('data-placeholder') }
  n.querySelectorAll('.ProseMirror-yjs-cursor, .ProseMirror-trailingBreak').forEach((e) => e.remove())
  const from = x.querySelectorAll('canvas'); n.querySelectorAll('canvas').forEach((c, i) => c.getContext('2d')?.drawImage(from[i]!, 0, 0))
  return n
}
const slides = split(), total = slides.length + 1
const go = (n: number) => { at.value = Math.min(total - 1, Math.max(0, n)) }
async function draw() {
  await nextTick()
  if (!body.value) return
  body.value.replaceChildren(...(at.value ? slides[at.value - 1]!.map(still) : []))
  body.value.parentElement!.scrollTop = 0
  resize()
}
/** 字号随屏幕走；一屏放不下就缩小，缩到六成还放不下才滚动 */
function resize() {
  if (!root.value || !fit.value) return
  const w = root.value.clientWidth, h = root.value.clientHeight, base = Math.min(2.4, Math.max(.9, w / 1000))
  scale.value = base
  void nextTick(() => { const need = fit.value!.getBoundingClientRect().height, room = h * .86; if (at.value && need > room) scale.value = Math.max(base * .6, base * (room / need)) })
}
watch(at, draw)
useLayer(root, () => emit('close'))
function key(e: KeyboardEvent) {
  const k = e.key
  if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].includes(k) && !e.shiftKey) go(at.value + 1)
  else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace', ' '].includes(k)) go(at.value - 1)
  else if (k === 'Home') go(0)
  else if (k === 'End') go(total - 1)
  else return
  e.preventDefault()
  e.stopPropagation()
}
let timer = 0, x0 = 0
const wake = () => { idle.value = false; clearTimeout(timer); timer = window.setTimeout(() => { idle.value = true }, 2200) }
const tap = (e: MouseEvent) => { if ((e.target as Element).closest('a, button, video, audio, iframe') || getSelection()?.toString()) return; go(at.value + (e.clientX < innerWidth * .3 ? -1 : 1)) }
const swipe = (e: TouchEvent) => { const d = e.changedTouches[0]!.clientX - x0; if (Math.abs(d) > 50) go(at.value + (d < 0 ? 1 : -1)) }
// 按 Esc 时浏览器先退出全屏，这时演示也一起结束
const left = () => { if (!document.fullscreenElement) emit('close') }
onMounted(async () => {
  root.value!.focus()
  addEventListener('resize', resize)
  void draw()
  wake()
  if (!isMobile.value) await root.value!.requestFullscreen?.().then(() => document.addEventListener('fullscreenchange', left), () => {})
})
onBeforeUnmount(() => { document.removeEventListener('fullscreenchange', left); removeEventListener('resize', resize); clearTimeout(timer); if (document.fullscreenElement) void document.exitFullscreen() })
const font = computed(() => ({ serif: page.value?.settings?.font === 'serif', mono: page.value?.settings?.font === 'mono' }))
</script>

<template>
  <Teleport to="body">
    <div ref="root" class="ps" :class="{ idle }" role="dialog" aria-modal="true" tabindex="-1" :aria-label="t('演示')" @keydown="key" @pointermove="wake" @click="tap" @touchstart.passive="x0 = $event.changedTouches[0]!.clientX" @touchend.passive="swipe">
      <div v-if="at === 0 && page?.cover" class="cv" :style="coverStyle(page.cover, page.settings?.cover_pos)" />
      <div class="stage"><div ref="fit" :key="at" class="fit" :class="font" :style="{ fontSize: 16 * scale + 'px' }">
        <div v-if="at === 0" class="first"><PageIcon v-if="page?.icon" :icon="page.icon" :size="64 * scale" /><h1>{{ pageTitle(page) }}</h1></div>
        <div v-show="at" ref="body" class="doc" />
      </div></div>
      <div class="ctl"><button class="icon-btn" :aria-label="t('上一页')" :disabled="!at" @click="go(at - 1)"><ChevronLeft :size="18" /></button><span class="num">{{ at + 1 }} / {{ total }}</span><button class="icon-btn" :aria-label="t('下一页')" :disabled="at === total - 1" @click="go(at + 1)"><ChevronRight :size="18" /></button><button class="icon-btn" :aria-label="t('结束演示')" @click="emit('close')"><X :size="17" /></button></div>
      <i class="pg" :style="{ width: ((at + 1) / total) * 100 + '%' }" />
    </div>
  </Teleport>
</template>

<style scoped>
.ps { position: fixed; inset: 0; z-index: 200; background: var(--bg); outline: none; cursor: default; user-select: text; }
.idle { cursor: none; } .idle .ctl { opacity: 0; }
.cv { position: absolute; inset: 0 0 auto; height: 34%; background-size: cover; }
.stage { position: absolute; inset: 0; overflow: auto; display: grid; padding: 6vh 7vw; }
.fit { margin: auto; width: min(100%, 52em); animation: in .22s var(--ease); }
.first { display: grid; gap: .4em; } .first h1 { font-size: 3.6em; line-height: 1.15; font-weight: 720; letter-spacing: -.025em; text-wrap: balance; }
.fit :deep(.doc > :is(h1, h2):first-child) { font-size: 2.1em; margin-bottom: .35em; }
.fit :deep(pre) { font-size: .82em; }
.serif { font-family: var(--serif); } .mono { font-family: var(--mono); }
.ctl { position: absolute; right: 18px; bottom: 16px; display: flex; align-items: center; gap: 2px; padding: 4px; border-radius: var(--r-3); background: var(--bg-raise); box-shadow: var(--shadow-2); transition: opacity .25s; font-size: 13px; color: var(--fg-2); } .num { padding: 0 6px; font-variant-numeric: tabular-nums; }
.pg { position: absolute; left: 0; bottom: 0; height: 3px; background: var(--accent); transition: width .2s var(--ease); }
@keyframes in { from { opacity: 0; transform: translateY(8px); } }
@media (prefers-reduced-motion: reduce) { .fit { animation: none; } }
</style>
