import { Extension } from '@tiptap/core'
import { Plugin } from '@tiptap/pm/state'
import type { EditorView } from '@tiptap/pm/view'

const SAFARI = /AppleWebKit/.test(navigator.userAgent) && !/Chrom(e|ium)|Android/.test(navigator.userAgent)

/** Safari：别人的光标正好在我打字的地方时，重画后选区会落在「段落的第 n 个子节点之后」，Safari 有时把它当成那段文字的前面，
 *  接着打的字就插反了。把光标改放进文字节点的末尾，位置相同但没有歧义。 */
function settle(view: EditorView) {
  if (!view.hasFocus() || view.composing || !view.state.selection.empty) return
  const s = (view.root as Document).getSelection?.(), n = s?.focusNode, prev = n?.nodeType === 1 && s!.isCollapsed ? n.childNodes[s!.focusOffset - 1] : null
  if (prev?.nodeType === 3 && view.dom.contains(prev)) s!.collapse(prev, prev.nodeValue!.length)
}

export const SafariCaret = Extension.create({
  name: 'safariCaret',
  addProseMirrorPlugins: () => (SAFARI ? [new Plugin({ view: () => ({ update: settle }) })] : []),
})
