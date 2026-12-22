import type { Editor } from '@tiptap/core'
import { shallowRef } from 'vue'
import type { Range } from './blocks'

/** 正在拖动的块；跨编辑器（同步块、侧边预览）拖放时靠它找到来源。 */
export const dragging = shallowRef<{ editor: Editor; range: Range; json: any[] } | null>(null)
