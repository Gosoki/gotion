/** 连续打字合并成一步撤销；拖动、粘贴、转换块这类操作前后都断开，撤销时不会连带刚打的字。 */
import { Extension } from '@tiptap/core'
import { Plugin, type Transaction } from '@tiptap/pm/state'
import { ReplaceStep } from '@tiptap/pm/transform'
import { ySyncPluginKey, yUndoPluginKey } from '@tiptap/y-tiptap'

function kindOf(tr: Transaction): 'type' | 'split' | 'edit' {
  if (tr.getMeta('uiEvent')) return 'edit'
  if (tr.getMeta('sug')) return 'type'
  let kind: 'type' | 'split' = 'type'
  for (let i = 0; i < tr.steps.length; i++) {
    const s = tr.steps[i]!
    if (!(s instanceof ReplaceStep)) return 'edit'
    const { content, openStart, openEnd } = s.slice, d = tr.docs[i]!
    if (openStart && openEnd && !content.textBetween(0, content.size)) kind = 'split'
    else if (openStart || openEnd || (content.firstChild && !content.firstChild.isInline) || !d.resolve(s.from).sameParent(d.resolve(s.to))) return 'edit'
  }
  return kind
}
export const UndoSteps = Extension.create({
  name: 'undoSteps',
  addProseMirrorPlugins() {
    let after = false
    return [new Plugin({
      filterTransaction(tr, state) {
        if (!tr.docChanged || tr.getMeta('appendedTransaction') || tr.getMeta(ySyncPluginKey)) return true
        const k = kindOf(tr)
        if (after || k !== 'type') yUndoPluginKey.getState(state)?.undoManager.stopCapturing()
        after = k === 'edit'
        return true
      },
    })]
  },
})
