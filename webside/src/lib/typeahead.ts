/** 新页面还没画出来时就敲下的字，先收在一个看不见的输入框里，标题或正文一就位再原样补进去。 */
import type { EditorView } from '@tiptap/pm/view'

let box: HTMLTextAreaElement | null = null, timer = 0
export function holdKeys(text = '') {
  releaseKeys()
  box = document.createElement('textarea')
  box.className = 'sr-only'
  box.style.cssText = 'position: fixed; top: 0; left: 0; font-size: 16px'
  box.tabIndex = -1
  box.setAttribute('aria-hidden', 'true')
  box.value = text
  document.body.append(box)
  box.focus({ preventScroll: true })
  // 页面没能打开时不能一直霸占键盘
  timer = window.setTimeout(releaseKeys, 8000)
}
/** 取走已经敲下的字，并交还焦点 */
export function releaseKeys(): string {
  clearTimeout(timer)
  const v = box?.value ?? ''
  box?.remove()
  box = null
  return v
}
/** 像真人一样逐字输入，Markdown 快捷写法和回车规则都照常生效 */
export function typeInto(v: EditorView, text: string) {
  for (const ch of text) {
    if (ch === '\n') { const e = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }); v.someProp('handleKeyDown', (f) => f(v, e)); continue }
    const { from, to } = v.state.selection
    if (!v.someProp('handleTextInput', (f) => f(v, from, to, ch, () => v.state.tr.insertText(ch, from, to)))) v.dispatch(v.state.tr.insertText(ch, from, to).scrollIntoView())
  }
}
