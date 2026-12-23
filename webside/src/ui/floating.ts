import { autoUpdate, computePosition, flip, offset, shift, size, type Placement } from '@floating-ui/dom'
import { nextTick, onBeforeUnmount, watch, type Directive, type Ref } from 'vue'
import type { Anchor } from '@/store/ui'

const virtual = (a: Anchor) => (a instanceof Element ? a : { getBoundingClientRect: () => (a instanceof DOMRect ? a : new DOMRect(a.x, a.y, 0, 0)) })

/** 把浮层贴到锚点上，并在滚动、缩放、内容变化时保持位置。 */
export function place(anchor: Anchor, el: HTMLElement, placement: Placement = 'bottom-start', gap = 4): () => void {
  const ref = virtual(anchor)
  return autoUpdate(ref as Element, el, async () => {
    const { x, y } = await computePosition(ref as Element, el, {
      strategy: 'fixed', placement,
      middleware: [offset(gap), flip({ padding: 8, crossAxis: false /* 左右贴边由 shift 挪回来，不必换边 */, fallbackAxisSideDirection: 'end' }), shift({ padding: 8, crossAxis: false }), size({ padding: 8, apply: ({ availableHeight }) => { el.style.maxHeight = `${Math.max(160, availableHeight)}px` } })],
    })
    // 用 translate 而非 left/top，避免亚像素模糊；入场动画只用 scale，不与之冲突
    el.style.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`
  })
}

/** 点到浮层外部或按 Esc 时关闭；嵌套浮层（从本浮层里打开的）不算外部。 */
const stack: { el: HTMLElement; close: () => void }[] = []
export const topLayer = () => stack.at(-1)?.el
/** 跟着输入框走的候选菜单（焦点还在输入框里）不算外面；它开着时 Esc 先归它。 */
const HINT = '[data-hint]'
export function useLayer(el: Ref<HTMLElement | null>, close: () => void, opts: { ignore?: () => Element | null | undefined } = {}) {
  let item: (typeof stack)[number] | undefined
  const prev = document.activeElement as HTMLElement | null
  watch(el, (v) => { if (v && !item) stack.push((item = { el: v, close })) }, { immediate: true, flush: 'post' })
  const down = (e: PointerEvent) => {
    const me = stack.indexOf(item!)
    if (me < 0) return
    const t = e.target as Node
    if (stack.slice(me).some((s) => s.el.contains(t)) || (t as Element).closest?.(HINT) || opts.ignore?.()?.contains(t)) return
    close()
  }
  const key = (e: KeyboardEvent) => { if (e.key === 'Escape' && !e.isComposing && stack.at(-1) === item && !document.querySelector(HINT)) { e.preventDefault(); e.stopPropagation(); close() } }
  addEventListener('pointerdown', down, true)
  addEventListener('keydown', key, true)
  onBeforeUnmount(() => {
    removeEventListener('pointerdown', down, true)
    removeEventListener('keydown', key, true)
    const i = stack.indexOf(item!)
    if (i >= 0) stack.splice(i, 1)
    // 焦点还给打开前的位置，键盘操作不会「掉」到页面开头
    if (prev?.isConnected && (!document.activeElement || document.activeElement === document.body)) void nextTick(() => prev.focus({ preventScroll: true }))
  })
}

// ── v-tip ────────────────────────────────────────────────
let tip: HTMLElement | null = null
let stop: (() => void) | null = null
let timer: ReturnType<typeof setTimeout> | undefined
let warm = 0
const hide = () => { clearTimeout(timer); if (tip) warm = Date.now(); tip?.remove(); stop?.(); tip = stop = null }
export const vTip: Directive<HTMLElement & { _tip?: string }, string | undefined> = {
  mounted(el, b) {
    el._tip = b.value ?? ''
    if (b.value && !el.getAttribute('aria-label') && !el.textContent?.trim()) el.setAttribute('aria-label', b.value.split('|')[0]!)
    el.addEventListener('pointerenter', (e) => {
      if (e.pointerType === 'touch' || !el._tip) return
      timer = setTimeout(() => {
        hide()
        const [text, key] = el._tip!.split('|')
        tip = document.createElement('div')
        tip.className = 'tip'
        tip.textContent = text!
        if (key) { const k = document.createElement('span'); k.className = 'kbd'; k.textContent = key; tip.append(k) }
        document.body.append(tip)
        stop = place(el, tip, (b.arg as Placement) ?? 'bottom', 6)
      }, Date.now() - warm < 400 ? 60 : 450)
    })
    el.addEventListener('pointerleave', hide)
    el.addEventListener('pointerdown', hide)
  },
  updated(el, b) { el._tip = b.value ?? '' },
  // 有离场动画的元素卸载后还会在页面上停留一会儿，这期间不能再弹出提示
  beforeUnmount(el) { el._tip = ''; hide() },
}
