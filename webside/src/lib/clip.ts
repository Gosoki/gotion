/** 网页剪藏：书签按钮把网页内容递过来，这里挑出正文，换成编辑器认识的内容。 */
export interface ClipSource { url: string; title: string; text: string }
/** 对面网页递来的内容。来源不可信：只用来填对话框，存不存由人决定，而且一定经过编辑器的结构过滤 */
export interface ClipBody { html: string; part: boolean }

/** 放进书签栏的脚本。选中了内容就只取选中的，否则把整页交给我们去挑正文 */
export const bookmarklet = () => `javascript:(()=>{const o=${JSON.stringify(location.origin)},s=getSelection(),d=document.createElement('div');if(s.rangeCount&&!s.isCollapsed)d.append(s.getRangeAt(0).cloneContents());const p=!!d.innerHTML,m={gotionClip:1,part:p,html:p?d.innerHTML:document.documentElement.outerHTML.slice(0,4e6)},w=open(o+'/clip?url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title.slice(0,300)),'gotion-clip','width=540,height=640');addEventListener('message',e=>{if(e.source===w&&e.origin===o&&e.data==='gotion-clip')w.postMessage(m,o)})})()`

/** 从系统「分享」来的：安卓常把网址塞在 text 里，和标题混在一起 */
export function source(q: Record<string, unknown>): ClipSource {
  const s = (k: string) => (typeof q[k] === 'string' ? (q[k] as string).trim() : '')
  let url = s('url'), text = s('text')
  if (!url) { url = text.match(/https?:\/\/[^\s<>"'）】」]+/)?.[0] ?? ''; if (url) text = text.replace(url, '').trim() }
  if (!/^https?:\/\//i.test(url)) url = ''
  const title = s('title') || (url && text.length <= 200 ? text : '')
  return { url, title, text: text === title ? '' : text }
}

/** 向打开本窗口的网页要内容。对方断开了联系（有的网站禁止）就只存网址 */
export function receive(): Promise<ClipBody | null> {
  const from = window.opener as Window | null
  if (!from) return Promise.resolve(null)
  return new Promise((done) => {
    const end = (v: ClipBody | null) => { removeEventListener('message', got); clearTimeout(timer); done(v) }
    const got = (e: MessageEvent) => { if (e.source === from && e.data?.gotionClip === 1 && typeof e.data.html === 'string') end({ html: e.data.html, part: !!e.data.part }) }
    const timer = setTimeout(end, 2500, null)
    addEventListener('message', got)
    from.postMessage('gotion-clip', '*')
  })
}

/** 挑出正文，换成编辑器的内容；挑不出来返回 null */
export async function toContent({ html, part }: ClipBody, url: string): Promise<{ title: string; excerpt: string; content: any[] } | null> {
  const [{ Readability }, { generateJSON }, { schemaExtensions }] = await Promise.all([import('@mozilla/readability'), import('@tiptap/core'), import('@/editor/schema')])
  const doc = new DOMParser().parseFromString(html, 'text/html')  // 这样解析出来的文档不会执行脚本，也不会加载图片
  // 先把相对地址换成完整的（安全策略不许用 <base> 指到别的网站），图片取延迟加载时藏着的真地址
  const root = (() => { try { return new URL(doc.querySelector('base[href]')?.getAttribute('href') ?? '', url || undefined).href } catch { return url } })()
  const abs = (s: string | null) => { try { return s ? new URL(s, root || undefined).href : '' } catch { return '' } }
  for (const a of doc.querySelectorAll('a[href]')) { const h = abs(a.getAttribute('href')); if (/^(https?|mailto):/.test(h)) a.setAttribute('href', h); else a.removeAttribute('href') }
  for (const i of doc.querySelectorAll('img')) { const h = abs(i.getAttribute('data-src') || i.getAttribute('src')); if (/^https?:/.test(h)) i.setAttribute('src', h); else i.remove() }
  let body: Element = doc.body, title = '', excerpt = ''
  if (!part) {
    const r = new Readability(doc, { serializer: (n) => n as Element }).parse()
    if (!r?.content) return null
    body = r.content as unknown as Element; title = r.title ?? ''; excerpt = r.excerpt ?? ''
    const h = body.querySelector('h1,h2'), head = h?.textContent?.trim()  // 文章自己的大标题已经当页面标题了，正文里不再重复
    if (head && title.includes(head)) h!.remove()
  }
  const text = body.textContent?.trim() ?? ''
  if (!text && !body.querySelector('img')) return null
  return { title, excerpt: excerpt || text.slice(0, 200), content: generateJSON(body.innerHTML, schemaExtensions({ editable: false })).content ?? [] }
}
