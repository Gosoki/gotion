/** 随手记：把一段话拆成标题、标签、日期、链接和正文。第一行是标题，其余是正文。 */
import { parseNatural, type DateValue } from './dates'

const LINK = /\[\[([0-9a-f]{32})\]\]/g
/** 夹在一句话里的词，只认明摆着是日期的写法：「住 3天」「1/2」这类不算 */
const WHEN = /^(今天|今日|明天|明日|后天|明後日|today|tomorrow|きょう|あした|あさって|\d{1,4}(天|日|周|週間|个月|ヶ月)(后|後)|下?(周|星期|週)[一二三四五六日天]|[月火水木金土日]曜日?|(mon|tues|wednes|thurs|fri|satur|sun)day|\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|\d{1,2}月\d{1,2}日)$/i
export interface Captured { title: string; tags: string[]; date?: { word: string; value: DateValue }; links: string[]; body: string[] }

/** s 里的链接已经换成 [[编号]]。tags / date：目标表有没有地方放；没有就原样留在标题里。keep：用户说不是标签、不是日期的词。 */
export function split(s: string, name: (id: string) => string, o: { tags?: boolean; date?: boolean; keep?: ReadonlySet<string> } = {}): Captured {
  const lines = s.replace(/\r/g, '').split('\n'), at = lines.findIndex((l) => l.trim()), head = at < 0 ? '' : lines[at]!.trim()
  const links = [...new Set([...head.matchAll(LINK)].map((m) => m[1]!))], tags: string[] = []
  let date: Captured['date']
  const words = head.replace(LINK, (_, id: string) => `\0${id}\0`).split(/(\s+)/).filter((w) => {
    if (!w.trim() || w.includes('\0') || o.keep?.has(w)) return true
    const tag = /^[#＃]([^#＃\s]{1,50})$/.exec(w)
    if (tag && o.tags) { if (!tags.some((x) => x.toLowerCase() === tag[1]!.toLowerCase())) tags.push(tag[1]!); return false }
    const value = o.date && !date && WHEN.test(w) ? parseNatural(w) : null
    if (value) { date = { word: w, value }; return false }
    return true
  })
  const title = words.join('').replace(/\0([0-9a-f]{32})\0/g, (_, id: string) => name(id)).replace(/\s+/g, ' ').trim()
  const body = at < 0 ? [] : lines.slice(at + 1).join('\n').replace(/^\n+|\s+$/g, '').split('\n')
  return { title, tags, ...(date ? { date } : {}), links, body: body.length === 1 && !body[0] ? [] : body }
}

/** 正文里的一行 → 一段，链接变成会跟着对方改名的提及 */
export function paragraph(line: string, name: (id: string) => string) {
  const content: unknown[] = []
  let at = 0
  for (const m of line.matchAll(LINK)) {
    if (m.index > at) content.push({ type: 'text', text: line.slice(at, m.index) })
    content.push({ type: 'mention', attrs: { kind: 'page', id: m[1], label: name(m[1]!) } })
    at = m.index + m[0].length
  }
  if (at < line.length) content.push({ type: 'text', text: line.slice(at) })
  return { type: 'paragraph', ...(content.length ? { content } : {}) }
}
