/** 图片裁剪：只记下要显示的那一块，原图不动。x / y / w / h 是占原图的比例，r 是那一块的宽高比，px 是它的原始宽度。 */
import { clamp } from '@/lib/util'

export interface Box { x: number; y: number; w: number; h: number }
export interface Crop extends Box { r: number; px: number }
export const FULL: Box = { x: 0, y: 0, w: 1, h: 1 }
const MIN = 0.04

/** 文档里的值可能来自别的客户端，用之前核对一遍；等于整张图时当作没裁 */
export function readCrop(v: unknown): Crop | null {
  const c = v as Crop | null
  if (!c || ![c.x, c.y, c.w, c.h, c.r, c.px].every((n) => Number.isFinite(n))) return null
  if (c.x < 0 || c.y < 0 || c.w <= 0 || c.h <= 0 || c.x + c.w > 1.001 || c.y + c.h > 1.001 || c.r <= 0 || c.px <= 0) return null
  return c.w > 0.999 && c.h > 0.999 ? null : c
}
const pct = (n: number) => +(n * 100).toFixed(3) + '%'
export const cropStyle = (c: Crop) => ({ position: 'absolute', maxWidth: 'none', width: pct(1 / c.w), height: pct(1 / c.h), left: pct(-c.x / c.w), top: pct(-c.y / c.h) } as const)

/** 拖动裁剪框。at：move 整体移动，或 n / s / w / e 的组合；ratio：框的 w ÷ h（占比之比），给了就锁定比例 */
export function dragBox(b: Box, at: string, dx: number, dy: number, ratio: number | null = null): Box {
  if (at === 'move') return { ...b, x: clamp(b.x + dx, 0, 1 - b.w), y: clamp(b.y + dy, 0, 1 - b.h) }
  const west = at.includes('w'), north = at.includes('n'), right = b.x + b.w, bottom = b.y + b.h
  const roomW = west ? right : 1 - b.x, roomH = north ? bottom : 1 - b.y
  let w = west ? b.w - dx : at.includes('e') ? b.w + dx : b.w, h = north ? b.h - dy : at.includes('s') ? b.h + dy : b.h
  if (ratio) {
    // 跟着移动得多的那个方向走
    if (Math.abs(dy) * ratio > Math.abs(dx)) w = h * ratio
    w = Math.min(Math.max(w, MIN, MIN * ratio), roomW, roomH * ratio)
    h = w / ratio
  } else { w = clamp(w, MIN, roomW); h = clamp(h, MIN, roomH) }
  return { x: west ? right - w : b.x, y: north ? bottom - h : b.y, w, h }
}
/** 换比例：以原来的框为中心，取图里放得下的最大一块 */
export function fitBox(b: Box, ratio: number): Box {
  const w = Math.min(1, ratio), h = w / ratio
  return { x: clamp(b.x + b.w / 2 - w / 2, 0, 1 - w), y: clamp(b.y + b.h / 2 - h / 2, 0, 1 - h), w, h }
}
