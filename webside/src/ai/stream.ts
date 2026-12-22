/** 读取 AI 接口的分段回复。 */
import { ApiError, clientId } from '@/lib/api'
import { t } from '@/lib/i18n'

export interface Source { id: string; title: string; icon?: string | null }
export async function stream(path: '/ai/write' | '/ai/ask', body: unknown, on: (text: string) => void, o: { signal?: AbortSignal; sources?: (l: Source[]) => void } = {}): Promise<string> {
  let res: Response
  try {
    res = await fetch('/api' + path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Gotion': '1', 'X-Client-Id': clientId }, body: JSON.stringify(body), signal: o.signal, credentials: 'same-origin' })
  } catch (e) { if ((e as Error).name === 'AbortError') throw e; throw new ApiError(0, 'network') }
  if (!res.ok) { const b = await res.json().catch(() => ({})); throw new ApiError(res.status, b.code ?? 'network', b.detail, b) }
  const r = res.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buf = '', out = ''
  for (;;) {
    const { done, value } = await r.read()
    buf += value ?? ''
    const parts = buf.split('\n\n')
    buf = done ? '' : parts.pop()!
    for (const x of parts) {
      if (!x.startsWith('data: ')) continue
      const m = JSON.parse(x.slice(6))
      if (m.sources) o.sources?.(m.sources)
      else if (m.error) throw new ApiError(502, 'ai_failed', m.error === 'empty' ? t('模型没有给出内容') : m.error)
      else { out += m.t; on(out) }
    }
    if (done) return out.trim()
  }
}
/** 把一句话拆成可以拿去搜索的词 */
export const termsOf = (s: string): string[] => (typeof Intl.Segmenter === 'function' ? [...new Intl.Segmenter(undefined, { granularity: 'word' }).segment(s)].filter((x) => x.isWordLike).map((x) => x.segment) : s.split(/[\s，。？！、,.?!]+/)).filter(Boolean).slice(0, 64)
export const LANGS = () => [['简体中文', t('中文')], ['日本語', t('日语')], ['English', t('英语')], ['한국어', t('韩语')], ['Français', t('法语')], ['Deutsch', t('德语')], ['Español', t('西班牙语')]] as const
