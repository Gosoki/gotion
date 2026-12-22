/** 两个版本之间的差别，画成装饰：新增标绿，删掉的内容以划线显示在原来的位置。 */
import { DOMSerializer, type Node as PMNode } from '@tiptap/pm/model'
import { Decoration } from '@tiptap/pm/view'
import { t } from '@/lib/i18n'

export interface Diff { decorations: Decoration[]; added: number; removed: number }
type Step = [a: number, b: number]  // -1 表示那一边没有对应
/** 子项位置固定，不能在中间插入「已删除」的块 */
const FIXED = new Set(['table', 'tableRow', 'columns', 'toggle'])
const LIMIT = 4_000_000

/** 最长公共子序列，返回按顺序对上的下标。先去掉相同的头尾，再做动态规划；太大时当作没有公共部分。 */
export function lcs(a: string[], b: string[]): Step[] {
  let s = 0, ea = a.length, eb = b.length
  while (s < ea && s < eb && a[s] === b[s]) s++
  while (ea > s && eb > s && a[ea - 1] === b[eb - 1]) { ea--; eb-- }
  const n = ea - s, m = eb - s, mid: Step[] = []
  if (n && m && n * m <= LIMIT) {
    const w = m + 1, f = new Uint32Array((n + 1) * w)
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) f[i * w + j] = a[s + i] === b[s + j] ? f[(i + 1) * w + j + 1]! + 1 : Math.max(f[(i + 1) * w + j]!, f[i * w + j + 1]!)
    for (let i = 0, j = 0; i < n && j < m;) if (a[s + i] === b[s + j]) mid.push([s + i++, s + j++]); else if (f[(i + 1) * w + j]! >= f[i * w + j + 1]!) i++; else j++
  }
  return [...Array.from({ length: s }, (_, i): Step => [i, i]), ...mid, ...Array.from({ length: a.length - ea }, (_, i): Step => [ea + i, eb + i])]
}

const seg = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter(undefined, { granularity: 'word' }) : null
export const words = (s: string): string[] => (seg ? Array.from(seg.segment(s), (x) => x.segment) : s.match(/\s+|\w+|[^\s\w]/gu) ?? [])
const json = (n: PMNode) => JSON.stringify(n.toJSON())
const attrs = (n: PMNode) => { const { id: _, ...r } = n.attrs; return JSON.stringify(r) }

/** 两块有多像：共有的词占较长一方的比例 */
function alike(a: PMNode, b: PMNode): number {
  const x = words(a.textContent), y = words(b.textContent), max = Math.max(x.length, y.length)
  if (!max) return a.childCount || b.childCount ? 0 : 1
  const bag = new Map<string, number>()
  for (const w of x) bag.set(w, (bag.get(w) ?? 0) + 1)
  let hit = 0
  for (const w of y) { const c = bag.get(w); if (c) { hit++; bag.set(w, c - 1) } }
  return hit / max
}

export function diffDocs(before: PMNode, after: PMNode): Diff {
  const out: Decoration[] = [], sum = { added: 0, removed: 0 }, dom = DOMSerializer.fromSchema(after.type.schema)
  const size = (n: PMNode) => n.textContent.length

  function gone(n: PMNode, pos: number) {
    if (n.isTextblock && !n.childCount) return
    sum.removed += size(n)
    out.push(Decoration.widget(pos, () => {
      const el = document.createElement('div'), body = dom.serializeNode(n) as HTMLElement
      el.className = 'sug-b-del'
      el.contentEditable = 'false'
      body.querySelectorAll?.('[id]').forEach((x) => x.removeAttribute('id'))
      if (n.textContent || body.matches?.('img, hr') || body.querySelector?.('img')) el.append(body); else el.textContent = t('（这里原来有一块嵌入内容）')
      return el
    }, { side: -1, ignoreSelection: true }))
  }
  function fresh(n: PMNode, pos: number) {
    if (n.isTextblock && !n.childCount) return
    sum.added += size(n)
    out.push(Decoration.node(pos, pos + n.nodeSize, { class: 'sug-b-ins' }))
  }

  function inline(a: PMNode, b: PMNode, start: number) {
    interface Tok { k: string; m: string; at: number; n: number; text: string }
    const toks = (x: PMNode) => { const l: Tok[] = []; x.forEach((c, off) => { let at = off; const m = c.marks.map((k) => JSON.stringify(k.toJSON())).join(); if (c.isText) for (const w of words(c.text!)) { l.push({ k: w, m, at, n: w.length, text: w }); at += w.length } else l.push({ k: json(c.mark([])), m, at, n: c.nodeSize, text: c.type.name === 'hardBreak' ? '↵' : '◇' }) }); return l }
    const x = toks(a), y = toks(b), same = lcs(x.map((w) => w.k), y.map((w) => w.k))
    let i = 0, j = 0
    for (const [p, q] of [...same, [x.length, y.length] as Step]) {
      const del = x.slice(i, p), ins = y.slice(j, q)
      if (del.length) {
        const text = del.map((w) => w.text).join('')
        sum.removed += text.length
        out.push(Decoration.widget(start + (ins[0]?.at ?? y[q]?.at ?? b.content.size), () => { const s = document.createElement('span'); s.className = 'sug-del'; s.contentEditable = 'false'; s.textContent = text; return s }, { side: -1, ignoreSelection: true }))
      }
      if (ins.length) { const e = ins.at(-1)!; sum.added += ins.reduce((n, w) => n + w.text.length, 0); out.push(Decoration.inline(start + ins[0]!.at, start + e.at + e.n, { class: 'sug-ins' })) }
      if (p < x.length && q < y.length && x[p]!.m !== y[q]!.m) out.push(Decoration.inline(start + y[q]!.at, start + y[q]!.at + y[q]!.n, { class: 'dif-fmt' }))
      i = p + 1; j = q + 1
    }
  }

  function pair(a: PMNode, b: PMNode, pos: number) {
    if (attrs(a) !== attrs(b)) out.push(Decoration.node(pos, pos + b.nodeSize, { class: 'dif-b-fmt' }))
    if (b.isTextblock) inline(a, b, pos + 1); else if (!b.isAtom) children(a, b, pos + 1)
  }
  /** 能不能逐处对比：类型相同，并且（对表格、分栏）格数相同 */
  const fits = (a: PMNode, b: PMNode): boolean => a.type === b.type && (!FIXED.has(b.type.name) || (a.childCount === b.childCount && (b.type.name !== 'table' || a.children.every((r, i) => r.childCount === b.child(i).childCount))))

  function children(a: PMNode, b: PMNode, start: number) {
    const at: number[] = []
    b.forEach((_, off) => { at.push(start + off) })
    if (FIXED.has(b.type.name)) { b.forEach((n, _o, i) => { if (json(n) !== json(a.child(i))) pair(a.child(i), n, at[i]!) }); return }
    const x = a.children, y = b.children, same = lcs(x.map(json), y.map(json))
    let i = 0, j = 0
    for (const [p, q] of [...same, [x.length, y.length] as Step]) {
      for (; j < q; j++) {
        const n = y[j]!
        let hit = -1
        for (let k = i; k < Math.min(p, i + 30) && hit < 0; k++) if (fits(x[k]!, n) && ((n.attrs.id && x[k]!.attrs.id === n.attrs.id && (alike(x[k]!, n) > .15 || n.isAtom)) || (!n.isAtom && alike(x[k]!, n) >= .45))) hit = k
        if (hit < 0) { fresh(n, at[j]!); continue }
        for (; i < hit; i++) gone(x[i]!, at[j]!)
        pair(x[hit]!, n, at[j]!)
        i = hit + 1
      }
      for (; i < p; i++) gone(x[i]!, at[q] ?? start + b.content.size)
      i = p + 1; j = q + 1
    }
  }
  children(before, after, 0)
  return { decorations: out, ...sum }
}
