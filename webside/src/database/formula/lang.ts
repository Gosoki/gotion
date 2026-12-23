/** 公式语言：词法、语法分析。语法对齐 Notion 公式 2.0：运算符、三元、列表、点调用、current / index。 */
export type Node =
  | { k: 'lit'; v: number | string | boolean | null }
  | { k: 'id'; n: string; p: number }
  | { k: 'call'; fn: string; args: Node[]; p: number; dot?: boolean }
  | { k: 'list'; items: Node[] }
  | { k: 'un'; op: string; a: Node }
  | { k: 'bin'; op: string; a: Node; b: Node }
  | { k: 'cond'; c: Node; a: Node; b: Node }

export class FormulaError extends Error { constructor(m: string, public pos = 0) { super(m) } }
interface Tok { t: 'num' | 'str' | 'id' | 'op' | 'end'; v: string; p: number }
const OPS = ['==', '!=', '>=', '<=', '&&', '||', '+', '-', '*', '/', '%', '^', '>', '<', '!', '?', ':', '(', ')', '[', ']', ',', '.', '=']

export function tokenize(s: string): Tok[] {
  const out: Tok[] = []
  let i = 0
  while (i < s.length) {
    const c = s[i]!
    if (/\s/.test(c)) { i++; continue }
    if (s.startsWith('/*', i)) { const e = s.indexOf('*/', i + 2); i = e < 0 ? s.length : e + 2; continue }
    const p = i
    if (/\d/.test(c) || (c === '.' && /\d/.test(s[i + 1] ?? ''))) {
      const m = /^\d*\.?\d+(?:e[+-]?\d+)?|^\d+/i.exec(s.slice(i))!
      out.push({ t: 'num', v: m[0], p }); i += m[0].length; continue
    }
    if (c === '"' || c === '“' || c === '”') {
      let v = ''
      const end = c === '"' ? /"/ : /["“”]/  // 直引号开头的只认直引号结束，里面才写得了“这样的话”
      i++
      while (i < s.length && !end.test(s[i]!)) { if (s[i] === '\\' && i + 1 < s.length) { const n = s[++i]!; v += n === 'n' ? '\n' : n === 't' ? '\t' : n; i++ } else v += s[i++] }
      if (i >= s.length) throw new FormulaError('unterminated_string', p)
      i++
      out.push({ t: 'str', v, p }); continue
    }
    const id = /^[\p{L}_][\p{L}\p{N}_]*/u.exec(s.slice(i))
    if (id) { out.push({ t: 'id', v: id[0], p }); i += id[0].length; continue }
    const fw = ({ '（': '(', '）': ')', '，': ',', '：': ':', '？': '?', '×': '*', '÷': '/', '≥': '>=', '≤': '<=', '≠': '!=' } as Record<string, string>)[c]
    if (fw) { out.push({ t: 'op', v: fw, p }); i++; continue }
    const op = OPS.find((o) => s.startsWith(o, i))
    if (!op) throw new FormulaError(`unexpected:${c}`, p)
    out.push({ t: 'op', v: op, p }); i += op.length
  }
  out.push({ t: 'end', v: '', p: s.length })
  return out
}

const BIN: Record<string, [number, boolean]> = { '||': [1, false], or: [1, false], '&&': [2, false], and: [2, false], '==': [3, false], '=': [3, false], '!=': [3, false], '>': [4, false], '<': [4, false], '>=': [4, false], '<=': [4, false], '+': [5, false], '-': [5, false], '*': [6, false], '/': [6, false], '%': [6, false], mod: [6, false], '^': [8, true] }

export function parse(src: string): Node {
  const toks = tokenize(src)
  let i = 0
  const cur = () => toks[i]!, is = (v: string) => cur().v === v && cur().t !== 'str', eat = (v: string) => { if (!is(v)) throw new FormulaError(cur().t === 'end' ? `expected_end:${v}` : `expected:${v}`, cur().p); i++ }
  function expr(): Node {
    const c = bin(0)
    if (!is('?')) return c
    i++
    const a = expr()
    eat(':')
    return { k: 'cond', c, a, b: expr() }
  }
  function bin(min: number): Node {
    let a = unary()
    for (;;) {
      const t = cur(), o = (t.t === 'op' || t.t === 'id') && !(t.t === 'id' && toks[i + 1]?.v === '(' && t.v !== 'and' && t.v !== 'or') ? BIN[t.v] : undefined
      if (!o || o[0] < min) return a
      i++
      const b = bin(o[1] ? o[0] : o[0] + 1)
      a = { k: 'bin', op: ({ and: '&&', or: '||', '=': '==', mod: '%' } as Record<string, string>)[t.v] ?? t.v, a, b }
    }
  }
  function unary(): Node {
    if (is('-') || is('!') || (is('not') && toks[i + 1]?.v !== '(')) { const op = cur().v === 'not' ? '!' : cur().v; i++; return { k: 'un', op, a: op === '-' ? bin(7) : unary() } }
    return post(atom())
  }
  function args(end: string): Node[] {
    const out: Node[] = []
    while (!is(end)) { out.push(expr()); if (is(',')) i++; else break }
    eat(end)
    return out
  }
  function post(a: Node): Node {
    while (is('.')) {
      i++
      const t = cur()
      if (t.t !== 'id') throw new FormulaError('expected_function', t.p)
      i++
      if (is('(')) { i++; a = { k: 'call', fn: t.v, args: [a, ...args(')')], p: t.p, dot: true } } else a = { k: 'call', fn: t.v, args: [a], p: t.p, dot: true }
    }
    return a
  }
  function atom(): Node {
    const t = cur()
    i++
    if (t.t === 'num') return { k: 'lit', v: Number(t.v) }
    if (t.t === 'str') return { k: 'lit', v: t.v }
    if (t.t === 'id') {
      if (t.v === 'true' || t.v === 'false') return { k: 'lit', v: t.v === 'true' }
      if (is('(')) { i++; return { k: 'call', fn: t.v, args: args(')'), p: t.p } }
      return { k: 'id', n: t.v, p: t.p }
    }
    if (t.v === '(') { const e = expr(); eat(')'); return e }
    if (t.v === '[') return { k: 'list', items: args(']') }
    throw new FormulaError(t.t === 'end' ? 'unexpected_end' : `unexpected:${t.v}`, t.p)
  }
  if (cur().t === 'end') return { k: 'lit', v: null }
  const e = expr()
  if (cur().t !== 'end') throw new FormulaError(`unexpected:${cur().v}`, cur().p)
  return e
}

/** prop("名称") ↔ prop("id")：存 id，改属性名不会弄坏公式；编辑时显示名称。 */
export function mapProps(src: string, fn: (s: string) => string | undefined): string {
  return src.replace(/(\bprop\(\s*)(?:"((?:\\.|[^"\\])*)"|[“”]((?:\\.|[^"“”\\])*)["“”])(\s*\))/g, (all, a, s1, s2, b) => { const s: string = s1 ?? s2; const r = fn(s.replace(/\\(.)/g, '$1')); return r === undefined ? all : `${a}"${r.replace(/["\\]/g, '\\$&')}"${b}` })
}
