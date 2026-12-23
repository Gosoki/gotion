import { locale, localeTag, t } from './i18n'

export interface DateValue { start: string; end?: string; remind?: string }
export const DAY = 86_400_000
const pad = (n: number) => String(n).padStart(2, '0')

export const hasTime = (s?: string | null) => !!s && s.includes('T')
/** 「仅日期」按本地零点解析（new Date('2026-01-01') 会按 UTC，跨时区差一天）。 */
export function parseDate(s: string): Date {
  if (hasTime(s)) return new Date(s)
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y!, (m ?? 1) - 1, d ?? 1)
}
export const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
export const hm = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`
export const today = () => ymd(new Date())
export const dayOf = (s: string) => ymd(parseDate(s))
export const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, d.getHours(), d.getMinutes())
export const addMonths = (d: Date, n: number) => {
  const x = new Date(d.getFullYear(), d.getMonth() + n, 1)
  x.setDate(Math.min(d.getDate(), new Date(x.getFullYear(), x.getMonth() + 1, 0).getDate()))
  return x
}
export const diffDays = (a: Date, b: Date) => Math.round((Date.UTC(b.getFullYear(), b.getMonth(), b.getDate()) - Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())) / DAY)
export const startOfWeek = (d: Date, weekStart = 1) => addDays(new Date(d.getFullYear(), d.getMonth(), d.getDate()), -((d.getDay() - weekStart + 7) % 7))

const fmts = new Map<string, Intl.DateTimeFormat>()
export function fmt(d: Date, opts: Intl.DateTimeFormatOptions): string {
  const k = locale.value + JSON.stringify(opts)
  let f = fmts.get(k)
  if (!f) fmts.set(k, (f = new Intl.DateTimeFormat(localeTag(), opts)))
  return f.format(d)
}

export type DateFormat = 'auto' | 'full' | 'ymd' | 'slash' | 'relative'
export function formatDay(d: Date, format: DateFormat = 'auto'): string {
  if (format === 'ymd') return ymd(d)
  if (format === 'slash') return ymd(d).replaceAll('-', '/')
  if (format === 'full') return fmt(d, { year: 'numeric', month: 'long', day: 'numeric', weekday: 'short' })
  if (format === 'relative') {
    const n = diffDays(new Date(), d)
    if (n === 0) return t('今天')
    if (n === 1) return t('明天')
    if (n === -1) return t('昨天')
    if (Math.abs(n) < 7) return n > 0 ? t('{n} 天后', { n }) : t('{n} 天前', { n: -n })
  }
  return fmt(d, { year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric', month: locale.value === 'en' ? 'short' : 'long', day: 'numeric' })
}
export function formatPoint(s: string, format: DateFormat = 'auto'): string {
  const d = parseDate(s)
  if (Number.isNaN(d.getTime())) return s
  return formatDay(d, format) + (hasTime(s) ? ' ' + hm(d) : '')
}
export function formatDate(v: DateValue | null | undefined, format: DateFormat = 'auto'): string {
  if (!v?.start) return ''
  // 同一天里的起止只写一次日期
  const same = !!v.end && hasTime(v.start) && hasTime(v.end) && ymd(parseDate(v.start)) === ymd(parseDate(v.end))
  return formatPoint(v.start, format) + (v.end ? ' → ' + (same ? hm(parseDate(v.end)) : formatPoint(v.end, format)) : '')
}
export function ago(ms: number): string {
  const s = (Date.now() - ms) / 1000
  if (s < 60) return t('刚刚')
  if (s < 3600) return t('{n} 分钟前', { n: Math.floor(s / 60) })
  if (s < 86400) return t('{n} 小时前', { n: Math.floor(s / 3600) })
  if (s < 7 * 86400) return t('{n} 天前', { n: Math.floor(s / 86400) })
  return formatDay(new Date(ms))
}
export const formatStamp = (ms: number) => { const d = new Date(ms); return `${formatDay(d)} ${hm(d)}` }

export const REMIND = ['at', '5m', '15m', '30m', '1h', '1d', '2d', '1w'] as const
export const remindLabel = (r?: string): string => ({
  at: t('准时'), '5m': t('提前 5 分钟'), '15m': t('提前 15 分钟'), '30m': t('提前 30 分钟'), '1h': t('提前 1 小时'), '1d': t('提前 1 天'), '2d': t('提前 2 天'), '1w': t('提前 1 周'),
} as Record<string, string>)[r ?? ''] ?? t('不提醒')

/** 自然语言日期：今天 / 明日 / next fri / 3天后 / 3-15 / 2026/3/5 14:30 … 用于 @ 提及和单元格直接输入。 */
export function parseNatural(input: string): DateValue | null {
  const s = input.trim().toLowerCase()
  if (!s) return null
  const now = new Date()
  let time = ''
  let body = s
  const tm = s.match(/(?:^|\s|t)(\d{1,2}):(\d{2})\s*(am|pm)?$/) ?? s.match(/(?:^|\s)(\d{1,2})\s*(am|pm)$/)
  if (tm) {
    const ap = tm[3] ?? (/(am|pm)/.test(tm[2]!) ? tm[2] : undefined)
    let h = Number(tm[1])
    if (ap) h = (h % 12) + (ap === 'pm' ? 12 : 0)
    const m = /^\d+$/.test(tm[2]!) ? Number(tm[2]) : 0
    if (h < 24 && m < 60) { time = `${pad(h)}:${pad(m)}`; body = s.slice(0, tm.index).trim() }
  }
  const out = (d: Date): DateValue => ({ start: time ? new Date(`${ymd(d)}T${time}:00`).toISOString() : ymd(d) })
  if (!body) return time ? out(now) : null
  const fixed: [RegExp, number][] = [[/^(今天|今日|today|now|现在|きょう)$/, 0], [/^(明天|明日|tomorrow|tmr|あした)$/, 1], [/^(后天|明後日|あさって)$/, 2], [/^(昨天|昨日|yesterday|きのう)$/, -1]]
  for (const [re, n] of fixed) if (re.test(body)) return out(addDays(now, n))
  let m = body.match(/^(?:in\s+)?(\d{1,4})\s*(天|日|days?|d|周|週間|weeks?|w|个月|ヶ月|months?|m)\s*(后|後|前|ago)?$/)
  if (m) {
    const n = Number(m[1]) * (m[3] === '前' || m[3] === 'ago' ? -1 : 1), u = m[2]!
    return out(/^(天|日|d)/.test(u) ? addDays(now, n) : /^(周|週|w)/.test(u) ? addDays(now, n * 7) : addMonths(now, n))
  }
  const days = ['日天sun日曜', '一mon月', '二tue火', '三wed水', '四thu木', '五fri金', '六sat土']
  m = body.match(/^(下|next\s+|来週)?(?:周|星期|週)?([日天一二三四五六]|(?:sun|mon|tue|wed|thu|fri|sat)(?=(?:s|day|sday|nesday|r|rs|rsday|urday)?$)|[月火水木金土](?=曜))[a-z]*(曜日?)?$/)
  if (m && (body.length > 1)) {
    const i = days.findIndex((x) => x.includes(m![2]!))
    if (i >= 0) return out(m[1] ? addDays(startOfWeek(now), 7 + ((i + 6) % 7)) : addDays(now, ((i - now.getDay() + 6) % 7) + 1))
  }
  m = body.match(/^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?$/)
  if (m) return valid(+m[1]!, +m[2]!, +m[3]!) ? out(new Date(+m[1]!, +m[2]! - 1, +m[3]!)) : null
  m = body.match(/^(\d{1,2})[-/.月](\d{1,2})日?$/)
  if (m) return valid(now.getFullYear(), +m[1]!, +m[2]!) ? out(new Date(now.getFullYear(), +m[1]! - 1, +m[2]!)) : null
  const months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
  m = body.match(/^([a-z]{3})[a-z]*\s+(\d{1,2})(?:,?\s*(\d{4}))?$/)
  if (m && months.includes(m[1]!)) return out(new Date(m[3] ? +m[3] : now.getFullYear(), months.indexOf(m[1]!), +m[2]!))
  return null
}
const valid = (y: number, m: number, d: number) => m >= 1 && m <= 12 && d >= 1 && d <= new Date(y, m, 0).getDate()
