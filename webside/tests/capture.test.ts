import { describe, expect, it } from 'vitest'
import { paragraph, split } from '@/lib/capture'
import { parseNatural, ymd } from '@/lib/dates'

const id = '0123456789abcdef0123456789abcdef', name = () => '张三', all = { tags: true, date: true }

describe('随手记', () => {
  it('标签、日期、链接各归各位，标题只剩要说的话', () => {
    const r = split(`明天 和 [[${id}]] 吃饭 #朋友 #饭局 #朋友`, name, all), d = new Date()
    d.setDate(d.getDate() + 1)
    expect(r).toMatchObject({ title: '和 张三 吃饭', tags: ['朋友', '饭局'], links: [id], body: [] })
    expect(r.date).toEqual({ word: '明天', value: { start: ymd(d) } })
  })
  it('没有地方放的、用户说不是的，原样留在标题里', () => {
    expect(split('明天 #朋友 见', name).title).toBe('明天 #朋友 见')
    expect(split('明天 #朋友 见', name, { ...all, keep: new Set(['明天', '#朋友']) }).title).toBe('明天 #朋友 见')
  })
  it('拿不准的词不当成日期', () => {
    for (const s of ['住 3天', '喝了 1/2 杯', 'meet a friend', 'the sun rises', 'C# 笔记', '第 5 章', '今天天气不错']) expect(split(s, name, all)).toMatchObject({ title: s, tags: [] })
    expect(split('住 3天', name, all).date).toBeUndefined()
  })
  it('第一行是标题，其余是正文，空行保留', () => {
    expect(split('\n标题\n\n第一段\n\n第二段\n', name, all)).toMatchObject({ title: '标题', body: ['第一段', '', '第二段'] })
    expect(split('  \n ', name, all)).toMatchObject({ title: '', body: [] })
  })
  it('正文里的链接变成提及', () => {
    expect(paragraph(`找[[${id}]]要`, name).content).toEqual([{ type: 'text', text: '找' }, { type: 'mention', attrs: { kind: 'page', id, label: '张三' } }, { type: 'text', text: '要' }])
    expect(paragraph('', name)).toEqual({ type: 'paragraph' })
  })
  it('英文星期只认星期，friend、monkey 不是', () => {
    for (const s of ['friend', 'monkey', 'sunshine', 'wedding', 'saturn']) expect(parseNatural(s)).toBeNull()
    for (const s of ['fri', 'friday', 'next mon', 'wednesday', 'thurs', 'tues', '周五', '下周一', '金曜日']) expect(parseNatural(s)).not.toBeNull()
  })
})
