/** 地点：值的显示与识别。与后端 values.parse_place 的规则一致。 */
export interface Place { name?: string; address?: string; lat?: number; lng?: number }
export type Spot = Place & { lat: number; lng: number }
export const located = (v: Place | null | undefined): v is Spot => typeof v?.lat === 'number' && typeof v?.lng === 'number'
export const coordText = (v: Spot) => `${Number(v.lat.toFixed(5))}, ${Number(v.lng.toFixed(5))}`
export const placeName = (v: Place | null | undefined): string => (v ? v.name || v.address || (located(v) ? coordText(v) : '') : '')
/** 复制、导出用：带上坐标，粘回来不丢 */
export const placeText = (v: Place | null | undefined): string => { const n = v?.name || v?.address || ''; return located(v) ? (n ? `${n} (${v.lat}, ${v.lng})` : `${v.lat}, ${v.lng}`) : n }

const N = String.raw`(-?\d{1,3}(?:\.\d+)?)`
const COORD = new RegExp(String.raw`^([\s\S]*?)\s*[(（]?\s*${N}\s*[,，]\s*${N}\s*[)）]?$`), URL_ = new RegExp(String.raw`^https?://\S*(?:@|[?&](?:q|query|ll|center)=|#map=\d+/)${N}\s*[,/]\s*${N}`)
const spot = (a: string, b: string): { lat: number; lng: number } | null => { const lat = Number(a), lng = Number(b); return Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? { lat, lng } : null }
/** 文字里自带坐标（纯坐标、「名字 (坐标)」、地图网址）就取出来，否则 null */
export function parseCoord(s: string): Spot | null {
  const x = s.trim(), u = URL_.exec(x), a = u && spot(u[1]!, u[2]!)
  if (a) { const n = /\/place\/([^/@?]+)\//.exec(x)?.[1]; let name: string | undefined; try { name = n && decodeURIComponent(n.replace(/\+/g, ' ')) } catch { /* 编码不完整就不要名字 */ } return { ...(name ? { name } : {}), ...a } }
  const m = COORD.exec(x), b = m && (m[2]!.includes('.') || !m[1]) ? spot(m[2]!, m[3]!) : null
  return b ? { ...(m![1] ? { name: m![1] } : {}), ...b } : null
}
export const parsePlace = (s: string): Place | null => parseCoord(s) ?? (s.trim() ? { name: s.trim().slice(0, 300) } : null)
