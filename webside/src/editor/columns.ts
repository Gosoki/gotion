import { Plugin } from '@tiptap/pm/state'
import type { EditorView } from '@tiptap/pm/view'

/** 分栏：按住两栏之间的空隙左右拖动调宽，双击恢复等宽。拖动时只改样式，松手才写入一次，撤销一步到位。 */
export function columnResize() {
  /** 指针落在哪条空隙上：返回它左右两栏 */
  const gap = (view: EditorView, e: MouseEvent) => {
    const box = e.target as HTMLElement
    if (!view.editable || !box.classList?.contains('columns') || !view.dom.contains(box)) return null
    const cols = [...box.children] as HTMLElement[], i = cols.findIndex((c) => c.getBoundingClientRect().left > e.clientX)
    return i > 0 ? { box, cols, l: cols[i - 1]!, r: cols[i]! } : null
  }
  const write = (view: EditorView, cols: HTMLElement[], widths: (number | null)[]) => {
    const tr = view.state.tr
    cols.forEach((c, i) => {
      const pos = view.posAtDOM(c, 0) - 1, n = view.state.doc.nodeAt(pos)
      if (n?.type.name === 'column' && n.attrs.width !== widths[i]) tr.setNodeAttribute(pos, 'width', widths[i])
    })
    if (tr.docChanged) view.dispatch(tr)
  }
  return new Plugin({
    props: {
      handleDOMEvents: {
        pointerdown(view, e) {
          const g = e.button === 0 ? gap(view, e) : null
          if (!g) return false
          e.preventDefault()
          const w = g.cols.map((c) => c.getBoundingClientRect().width), li = g.cols.indexOf(g.l), sum = w[li]! + w[li + 1]!, MIN = 80
          let now = w
          const move = (m: PointerEvent) => {
            const a = Math.max(MIN, Math.min(sum - MIN, w[li]! + m.clientX - e.clientX))
            now = w.map((x, i) => (i === li ? a : i === li + 1 ? sum - a : x))
            g.cols.forEach((c, i) => { c.style.flexGrow = String(now[i]) })
          }
          const up = () => {
            removeEventListener('pointermove', move)
            removeEventListener('pointerup', up)
            document.documentElement.classList.remove('col-resizing')
            const total = now.reduce((x, y) => x + y, 0)
            if (now !== w) write(view, g.cols, now.map((x) => Math.round((x / total) * g.cols.length * 1000) / 1000))
          }
          document.documentElement.classList.add('col-resizing')
          addEventListener('pointermove', move)
          addEventListener('pointerup', up)
          return true
        },
        dblclick(view, e) {
          const g = gap(view, e)
          if (g) write(view, g.cols, g.cols.map(() => null))
          return !!g
        },
      },
    },
  })
}
