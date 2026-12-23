import { expect, test } from 'vitest'
import { dragBox, fitBox, readCrop, type Box } from '../src/editor/crop'

const near = (a: Box, b: Box) => (['x', 'y', 'w', 'h'] as const).forEach((k) => expect(a[k]).toBeCloseTo(b[k], 6))
const inside = (b: Box) => b.x >= -1e-9 && b.y >= -1e-9 && b.x + b.w <= 1 + 1e-9 && b.y + b.h <= 1 + 1e-9 && b.w > 0 && b.h > 0

test('拖边角：对面那条边不动，拖过头也不会翻过去或跑出图外', () => {
  const b = { x: 0.2, y: 0.2, w: 0.6, h: 0.6 }
  near(dragBox(b, 'e', 0.1, 0.5), { x: 0.2, y: 0.2, w: 0.7, h: 0.6 })
  near(dragBox(b, 'nw', 0.1, 0.2), { x: 0.3, y: 0.4, w: 0.5, h: 0.4 })
  near(dragBox(b, 'w', 5, 0), { x: 0.76, y: 0.2, w: 0.04, h: 0.6 })
  near(dragBox(b, 'move', 9, -9), { x: 0.4, y: 0, w: 0.6, h: 0.6 })
})
test('锁定比例：怎么拖都保持比例并留在图里', () => {
  for (const ratio of [0.3, 1, 2.5]) for (const at of ['nw', 'ne', 'sw', 'se']) for (const dx of [-2, -0.1, 0, 0.13, 2]) for (const dy of [-2, -0.07, 0, 0.2, 2]) {
    const b = dragBox(fitBox({ x: 0.1, y: 0.3, w: 0.5, h: 0.2 }, ratio), at, dx, dy, ratio)
    expect(b.w / b.h).toBeCloseTo(ratio, 6)
    expect(inside(b)).toBe(true)
  }
})
test('文档里的裁剪值不对就当没裁', () => {
  const ok = { x: 0.1, y: 0, w: 0.5, h: 1, r: 1.2, px: 300 }
  expect(readCrop(ok)).toEqual(ok)
  for (const bad of [null, {}, { ...ok, w: 0 }, { ...ok, x: 0.8 }, { ...ok, r: NaN }, { ...ok, px: 'x' }, { ...ok, x: 0, w: 1 }]) expect(readCrop(bad)).toBeNull()
})
