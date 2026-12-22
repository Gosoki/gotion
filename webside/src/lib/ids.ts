const HEX = Array.from({ length: 256 }, (_, i) => i.toString(16).padStart(2, '0'))

/** UUIDv7（32 位 hex），与后端 new_id() 同格式：本地即可生成，按时间有序。 */
export function newId(): string {
  const b = crypto.getRandomValues(new Uint8Array(16))
  let ms = Date.now()
  for (let i = 5; i >= 0; i--) { b[i] = ms % 256; ms = Math.floor(ms / 256) }
  b[6] = (b[6]! & 0x0f) | 0x70
  b[8] = (b[8]! & 0x3f) | 0x80
  let s = ''
  for (const x of b) s += HEX[x]
  return s
}

export const shortId = () => newId().slice(-12)
export const isId = (s: unknown): s is string => typeof s === 'string' && /^[0-9a-f]{32}$/.test(s)

const B62 = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'

/** 返回严格位于 a、b 之间的排序键；插入任意位置只需改动一条记录。算法与后端一致。 */
export function posBetween(a?: string | null, b?: string | null): string {
  const lo = a ?? ''
  let hi: string | null = b != null && lo < b ? b : null
  let out = ''
  for (let i = 0; ; i++) {
    const l = i < lo.length ? B62.indexOf(lo[i]!) : 0
    const h = hi !== null && i < hi.length ? B62.indexOf(hi[i]!) : 62
    if (l === h) out += B62[l]
    else if (h - l > 1) return out + B62[(l + h) >> 1]
    else { out += B62[l]; hi = null }
  }
}

export function posSequence(n: number, a?: string | null, b?: string | null): string[] {
  const out: string[] = []
  const fill = (lo: string | null | undefined, hi: string | null | undefined, k: number) => {
    if (k <= 0) return
    const mid = posBetween(lo, hi), left = (k - 1) >> 1
    fill(lo, mid, left)
    out.push(mid)
    fill(mid, hi, k - 1 - left)
  }
  fill(a, b, n)
  return out
}

export const byPosition = <T extends { position: string; id: string }>(x: T, y: T) =>
  x.position < y.position ? -1 : x.position > y.position ? 1 : x.id < y.id ? -1 : x.id > y.id ? 1 : 0
