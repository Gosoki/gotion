/** 斜杠命令、@ 提及、[[ 链接、: 表情共用的触发器。只负责「何时弹出、查询词是什么」，列表由 SuggestMenu.vue 呈现。 */
import { Extension, type Editor, type Range } from '@tiptap/core'
import { PluginKey } from '@tiptap/pm/state'
import { exitSuggestion, Suggestion } from '@tiptap/suggestion'
import { reactive } from 'vue'

export type SuggestKind = 'slash' | 'mention' | 'link' | 'emoji'
export interface SuggestState { kind: SuggestKind | ''; query: string; range: Range | null; rect: (() => DOMRect | null) | null; editor: Editor | null; onKey: ((e: KeyboardEvent) => boolean) | null }
export const suggest = reactive<SuggestState>({ kind: '', query: '', range: null, rect: null, editor: null, onKey: null })
const KEYS: Record<SuggestKind, PluginKey> = { slash: new PluginKey('slash'), mention: new PluginKey('mention'), link: new PluginKey('pagelink'), emoji: new PluginKey('emoji') }
const TRIGGER: Record<SuggestKind, RegExp> = {
  // 紧跟在汉字、假名后面时只认字母：「图片/视频」「中文／英文」是普通的斜杠
  slash: /(?:(?:^|[\s\u2018-\u2026\u3000-\u303f\uff00-\uffef(])(?=[/／])|(?<=[\u3040-\u9fff])(?=[/／][a-z0-9 ]*$))([/／])([^/／\s]{0,24}(?: [^/／\s]{0,16})?)$/iu,
  mention: /(?:^|[\s\u2018-\u2026\u3000-\u9fff\uff00-\uffef(])([@＠])([^@＠\n]{0,40})$/u,
  link: /(\[\[|【【)([^\]】\n]{0,60})$/,
  // 只在行首、空白和左括号后：「时间：下午」里的冒号不该弹出来，回车时会把字换成表情
  emoji: /(?:^|[\s(\[（「『【《])([:：])([a-z0-9_\u3040-\u9fff]{2,24})$/iu,
}
export const closeSuggest = (e: Editor, kind: SuggestKind) => exitSuggestion(e.view, KEYS[kind])

export const Suggest = Extension.create({
  name: 'gotionSuggest',
  priority: 1100,  // 菜单开着时 Esc、回车、Tab 先归菜单，再轮到 keys.ts
  addProseMirrorPlugins() {
    const editor = this.editor
    return (Object.keys(KEYS) as SuggestKind[]).map((kind) => Suggestion({
      editor, pluginKey: KEYS[kind], char: { slash: '/', mention: '@', link: '[[', emoji: ':' }[kind], items: () => [],
      allow: ({ state, range }) => { const $f = state.doc.resolve(range.from); return !$f.parent.type.spec.code && !$f.marks().some((m) => m.type.name === 'code') },
      findSuggestionMatch: ({ $position }) => {
        const before = $position.parent.textBetween(0, $position.parentOffset, undefined, '\ufffc')
        const m = TRIGGER[kind].exec(before)
        if (!m) return null
        const len = m[1]!.length + m[2]!.length, to = $position.pos
        return { range: { from: to - len, to }, query: m[2]!, text: m[1]! + m[2]! }
      },
      command: () => {},
      render: () => ({
        onStart: (p) => Object.assign(suggest, { kind, query: p.query, range: p.range, rect: p.clientRect ?? null, editor }),
        onUpdate: (p) => { if (suggest.kind === kind) Object.assign(suggest, { query: p.query, range: p.range, rect: p.clientRect ?? null }) },
        onKeyDown: ({ event }) => {
          if (event.key === 'Escape') { closeSuggest(editor, kind); return true }
          return suggest.onKey?.(event) ?? false
        },
        onExit: () => { if (suggest.kind === kind) Object.assign(suggest, { kind: '', query: '', range: null, rect: null, editor: null }) },
      }),
    }))
  },
})
