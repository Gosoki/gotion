/** Markdown ↔ 编辑器内容。粘贴走 HTML 中转，直接复用各节点的 parseHTML 规则。 */
import MarkdownIt from 'markdown-it'
import { member, rec } from '@/store/records'
import { pageTitle } from '@/store/workspace'
import { formatDate } from '@/lib/dates'
import { pageUrl } from '@/store/nav'

const md = new MarkdownIt({ html: true, linkify: true, breaks: true })
/** 不认识的标签其实是文字（`List<String>`、`<你的名字>`），照原样显示，不能当标签吞掉 */
const TAGS = new Set('a abbr address article aside audio b big blockquote br caption center cite code col colgroup dd del details dfn div dl dt em embed figcaption figure font footer h1 h2 h3 h4 h5 h6 head header hr html i iframe img input ins kbd label li link main mark meta nav object ol p picture pre q rp rt ruby s samp script section small source span strike strong style sub summary sup svg table tbody td tfoot th thead time title tr tt u ul var video wbr body'.split(' '))
const known = (s: string) => s.replace(/<\/?([a-z][\w:-]*)[^<>]*>/gi, (all, n: string) => (TAGS.has(n.toLowerCase()) ? all : all.replace(/</g, '&lt;').replace(/>/g, '&gt;')))
md.renderer.rules.html_inline = md.renderer.rules.html_block = (x, i) => known(x[i]!.content)
/** 模型写的内容不可信：不认 HTML，也不加载图片（图片网址可以把内容带出去） */
const plain = new MarkdownIt({ linkify: true, breaks: true })
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;')

/** 文本里是否有值得按 Markdown 解析的结构 */
export const looksMarkdown = (s: string) => /^(#{1,6}\s|[-*+]\s|\d+[.)]\s|>\s|```|\|.+\||\$\$|- \[[ x]\]|---\s*$)/m.test(s) || /\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^)\s]+\)|`[^`\n]+`|~~[^~\n]+~~/.test(s)

const noImage = (s: string) => s.replace(/!\[/g, '[')
export const mdPreview = (src: string) => mdToHtml(noImage(src), plain).replace(/<a href="(?!\/|#)/g, '<a target="_blank" rel="noopener noreferrer" href="')
export const aiToHtml = (src: string) => mdToHtml(noImage(src), plain)
export function mdToHtml(src: string, engine = md): string {
  const math: string[] = []
  const keep = (tag: string) => { math.push(tag); return `\u0002${math.length - 1}\u0003` }
  // 代码块之外才处理公式
  const text = src.replace(/\r\n?/g, '\n').split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/).map((seg, i) => (i % 2 ? seg : seg
    .replace(/\$\$([\s\S]+?)\$\$/g, (_, x) => `\n\n${keep(`<div data-type="mathBlock" data-latex="${esc(x.trim())}"></div>`)}\n\n`)
    .replace(/(^|[^\\$\w])\$([^\s$][^$\n]*?)\$(?!\d)/g, (_, p, x) => p + keep(`<span data-type="mathInline" data-latex="${esc(x)}"></span>`))
    .replace(/(?<![\w=])==(?=[^\s=])([^=\n]*[^\s=])==(?![\w=])/g, (_, x) => keep('<mark>') + x + keep('</mark>')))).join('')
  const box = document.createElement('div')
  box.innerHTML = safe(engine.render(text)).replace(/<p>\s*\u0002(\d+)\u0003\s*<\/p>/g, (_, i) => math[+i]!).replace(/\u0002(\d+)\u0003/g, (_, i) => math[+i]!)
  for (const li of box.querySelectorAll('li')) {
    const first = li.firstElementChild?.tagName === 'P' ? li.firstElementChild : li, tx = first.firstChild
    const m = tx?.nodeType === 3 ? /^\s*\[([ xX])\]\s*/.exec(tx.textContent ?? '') : null
    if (!m) continue
    tx!.textContent = tx!.textContent!.slice(m[0].length)
    li.dataset.type = 'taskItem'
    li.dataset.checked = String(m[1] !== ' ')
  }
  // 勾选项和普通项混在一个清单里：按连续的同类拆开，否则普通项会带上勾选框或者丢掉
  for (const list of box.querySelectorAll('ul, ol')) {
    const all = [...list.children] as HTMLElement[]
    if (!all.some((x) => x.dataset.type === 'taskItem')) continue
    let run: HTMLElement | null = null
    all.forEach((li, i) => {
      const task = li.dataset.type === 'taskItem'
      if (!run || (run.dataset.type === 'taskList') !== task) {
        run = document.createElement(task ? 'ul' : list.tagName)
        if (task) run.dataset.type = 'taskList'
        else if (list instanceof HTMLOListElement) (run as HTMLOListElement).start = list.start + i
        list.before(run)
      }
      run.append(li)
    })
    list.remove()
  }
  // > [!NOTE] 风格的提示块
  for (const q of box.querySelectorAll('blockquote')) {
    const p = q.firstElementChild, m = /^\s*\[!(\w+)\]\s*/.exec(p?.textContent ?? '')
    if (!p || !m) continue
    const c = document.createElement('div')
    c.dataset.type = 'callout'
    c.dataset.icon = ({ tip: '💡', warning: '⚠️', caution: '🛑', important: '❗️' } as Record<string, string>)[m[1]!.toLowerCase()] ?? '💡'
    p.innerHTML = p.innerHTML.replace(/^\s*\[!\w+\]\s*(<br>)?\s*/, '')
    if (!p.textContent && q.children.length > 1) p.remove()
    c.append(...q.childNodes)
    q.replaceWith(c)
  }
  for (const im of box.querySelectorAll('p > img')) { const p = im.parentElement!; if (p.childNodes.length === 1) p.replaceWith(im) }
  // 源码里的换行不是内容：留着的话，换行后的每一行前面会多出一个空格
  const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), texts: Text[] = []
  while (walk.nextNode()) texts.push(walk.currentNode as Text)
  for (const x of texts) {
    if (x.parentElement!.closest('pre')) continue
    if ((x.previousSibling as Element | null)?.tagName === 'BR') x.data = x.data.replace(/^\n/, '')
    if (/^\n\s*$/.test(x.data) && /^(DIV|UL|OL|LI|BLOCKQUOTE|DETAILS|TABLE|THEAD|TBODY|TR)$/.test(x.parentElement!.tagName)) x.remove()
  }
  return box.innerHTML
}
/** 粘贴用：只有一段文字时不带段落，直接接在光标处，不把当前行断开 */
export function mdToPaste(src: string): string {
  const box = document.createElement('div')
  box.innerHTML = mdToHtml(src)
  return box.childNodes.length === 1 && box.firstElementChild?.tagName === 'P' ? box.firstElementChild.innerHTML : box.innerHTML
}
/** 只去掉脚本与事件属性；真正的过滤由编辑器 schema 完成（不认识的标签一律丢弃）。 */
function safe(html: string): string {
  const d = new DOMParser().parseFromString(html, 'text/html')
  d.querySelectorAll('script,style,object,meta,link').forEach((e) => e.remove())
  d.querySelectorAll('*').forEach((e) => { for (const a of [...e.attributes]) if (/^on/i.test(a.name) || /^\s*javascript:/i.test(a.value)) e.removeAttribute(a.name) })
  return d.body.innerHTML
}

// ── 导出 ─────────────────────────────────────────────────
type J = { type?: string; attrs?: Record<string, any>; content?: J[]; text?: string; marks?: { type: string; attrs?: any }[] }
function inline(nodes: J[] = []): string {
  return nodes.map((n) => {
    const a = n.attrs ?? {}
    if (n.type === 'text') {
      const m = new Map((n.marks ?? []).map((x) => [x.type, x.attrs ?? {}]))
      const [, lead = '', core = '', tail = ''] = /^(\s*)([\s\S]*?)(\s*)$/.exec(n.text!) ?? []
      let s = m.has('code') ? `\`${n.text}\`` : core.replace(/([\\`*_[\]])/g, '\\$1')
      if (!m.has('code')) {
        if (s) { if (m.has('bold')) s = `**${s}**`; if (m.has('italic')) s = `*${s}*`; if (m.has('strike')) s = `~~${s}~~`; if (m.has('underline')) s = `<u>${s}</u>`; if (m.has('highlight')) s = `==${s}==` }
        s = lead + s + tail
      }
      return m.has('link') ? `[${s}](${m.get('link').href})` : s
    }
    if (n.type === 'hardBreak') return '  \n'
    if (n.type === 'mathInline') return `$${a.latex}$`
    if (n.type === 'mention') return a.kind === 'page' ? `[${pageTitle(rec.get(a.id))}](${pageUrl(a.id)})` : a.kind === 'user' ? `@${member(a.id)?.name ?? a.label ?? ''}` : a.kind === 'emoji' ? `:${a.label ?? ''}:` : `@${formatDate({ start: a.start, end: a.end })}`
    return ''
  }).join('')
}
export function toMarkdown(doc: J): string {
  const ind = (s: string) => s.split('\n').map((l) => (l ? '    ' + l : l)).join('\n')
  const many = (c: J[] = [], sep = '\n\n'): string => c.map(block).filter((x): x is string => x !== null).join(sep)
  const items = (n: J, mark: (i: number, li: J) => string) => (n.content ?? []).map((li, i) => {
    const [h, ...rest] = li.content ?? []
    const head = h?.type === 'paragraph' ? inline(h.content) : '', body = h?.type === 'paragraph' ? rest : (li.content ?? [])
    return mark(i, li) + head + (body.length ? '\n' + ind(many(body, '\n')) : '')
  }).join('\n')
  function block(n: J): string | null {
    const a = n.attrs ?? {}, c = n.content ?? []
    switch (n.type) {
      case 'paragraph': return inline(c)
      case 'heading': return '#'.repeat(a.level ?? 1) + ' ' + inline(c)
      case 'bulletList': return items(n, () => '- ')
      case 'orderedList': return items(n, (i) => `${(a.start ?? 1) + i}. `)
      case 'taskList': return items(n, (_, li) => (li.attrs?.checked ? '- [x] ' : '- [ ] '))
      case 'listItem': return items({ content: [n] }, () => '- ')
      case 'taskItem': return items({ content: [n] }, (_, li) => (li.attrs?.checked ? '- [x] ' : '- [ ] '))
      case 'blockquote': return many(c).split('\n').map((l) => '> ' + l).join('\n')
      case 'callout': return '> [!NOTE]\n' + ((/^(lucide:|\/)/.test(a.icon ?? '') ? '' : (a.icon ?? '💡') + ' ') + many(c)).split('\n').map((l) => '> ' + l).join('\n')
      case 'toggle': return `<details>\n<summary>${a.level ? `<h${a.level}>${inline(c[0]?.content)}</h${a.level}>` : inline(c[0]?.content)}</summary>\n\n${many(c[1]?.content)}\n\n</details>`
      case 'codeBlock': return `\`\`\`${a.language ?? ''}\n${c.map((x) => x.text ?? '').join('')}\n\`\`\``
      case 'horizontalRule': return '---'
      case 'mathBlock': return `$$\n${a.latex}\n$$`
      case 'image': return `![${a.caption ?? a.name ?? ''}](${abs(a.src)})`
      case 'video': case 'audio': case 'file': return `[${a.name ?? n.type}](${abs(a.src)})`
      case 'bookmark': case 'embed': return `[${a.title ?? a.url}](${a.url})`
      case 'pageLink': case 'database': { const id = a.pageId ?? a.databaseId; return `[${pageTitle(rec.get(id))}](${pageUrl(id)})` }
      case 'table': {
        const rows = c.map((r) => (r.content ?? []).map((x) => (x.content ?? []).map((p) => inline(p.content)).join(' ').replace(/\|/g, '\\|').replace(/\n/g, ' ')))
        const w = Math.max(...rows.map((r) => r.length))
        const line = (r: string[]) => `| ${[...r, ...Array(w - r.length).fill('')].join(' | ')} |`
        return [line(rows[0]!), `|${' --- |'.repeat(w)}`, ...rows.slice(1).map(line)].join('\n')
      }
      case 'tab': return `**${a.label ?? ''}**\n\n${many(c)}`
      case 'toc': case 'breadcrumb': case 'button': case 'syncedBlock': return null
      default: return c.length ? many(c) : null
    }
  }
  return many(doc.content).replace(/\n{3,}/g, '\n\n').trim()
}
const abs = (s?: string) => (s?.startsWith('/') ? location.origin + s : (s ?? ''))
