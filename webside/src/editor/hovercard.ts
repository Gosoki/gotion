import { ref } from 'vue'

/** 页面链接的悬停预览：停留片刻才出现，移到卡片上不消失。 */
export const card = ref<{ id: string; x: number; y: number; bottom: number } | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined
export function hoverCard(id: string, e?: PointerEvent) {
  clearTimeout(timer)
  if (e?.pointerType === 'touch') return
  if (!id) { timer = setTimeout(() => { card.value = null }, 180); return }
  const el = e!.currentTarget as Element
  timer = setTimeout(() => {
    if (!el.isConnected || !el.matches(':hover')) return // 链接已随换页消失，收不到 pointerleave
    const r = el.getBoundingClientRect()
    card.value = { id, x: r.left, y: r.top, bottom: r.bottom }
  }, 480)
}
export const holdCard = () => clearTimeout(timer)
