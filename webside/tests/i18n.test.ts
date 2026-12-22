import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import en from '../src/locales/en.json'
import ja from '../src/locales/ja.json'

const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(join(dir, e.name)) : /\.(vue|ts)$/.test(e.name) ? [join(dir, e.name)] : []))
const used = new Map<string, string>()
for (const f of files('src')) {
  for (const m of readFileSync(f, 'utf8').matchAll(/(?<![\w.$])t\(\s*'((?:[^'\\]|\\.)*)'/g)) used.set(m[1]!.replace(/\\'/g, "'").replace(/\\n/g, '\n').replace(/&quot;/g, '"').replace(/&amp;/g, '&'), f)
}
const holes = (s: string) => [...s.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort().join()

describe.each([['ja', ja], ['en', en]] as [string, Record<string, string>][])('%s 译文', (_, dict) => {
  it('界面用到的文案都有译文', () => expect([...used].filter(([k]) => !dict[k]).map(([k, f]) => `${k} ← ${f}`)).toEqual([]))
  it('没有用不到的译文', () => expect(Object.keys(dict).filter((k) => !used.has(k))).toEqual([]))
  it('占位符一致', () => expect(Object.entries(dict).filter(([k, v]) => holes(k) !== holes(v))).toEqual([]))
})
it('英文界面不残留中文', () => expect(Object.entries(en).filter(([, v]) => /[\u4e00-\u9fff]/.test(v))).toEqual([]))
