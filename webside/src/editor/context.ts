import type { Editor } from '@tiptap/core'
import { inject, type ComputedRef, type InjectionKey } from 'vue'
import type { OpenMode } from '@/store/nav'

/** 节点视图里需要的页面信息。 */
export interface EditorCtx { pageId: string; docId: string; nested: boolean; openMode: ComputedRef<OpenMode>; editor: () => Editor | undefined; publicMode: boolean }
export const CTX: InjectionKey<EditorCtx> = Symbol('editor')
export const useCtx = () => inject(CTX)!
