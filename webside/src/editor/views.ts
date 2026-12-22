import type { NodeViewRenderer } from '@tiptap/core'
import { VueNodeViewRenderer } from '@tiptap/vue-3'
import BreadcrumbView from './nodes/BreadcrumbView.vue'
import ButtonView from './nodes/ButtonView.vue'
import CalloutView from './nodes/CalloutView.vue'
import CodeView from './nodes/CodeView.vue'
import DatabaseNode from './nodes/DatabaseNode.vue'
import EmbedView from './nodes/EmbedView.vue'
import MathView from './nodes/MathView.vue'
import MediaView from './nodes/MediaView.vue'
import MentionView from './nodes/MentionView.vue'
import PageLinkView from './nodes/PageLinkView.vue'
import SyncedView from './nodes/SyncedView.vue'
import TabsView from './nodes/TabsView.vue'
import TocView from './nodes/TocView.vue'
import { toggleView } from './toggles'

/** 自带交互、内部事件不能冒泡给编辑器的块（内嵌数据库、同步块、嵌入网页…） */
const own = { stopEvent: ({ event }: { event: Event }) => !/^drag|^drop$/.test(event.type), ignoreMutation: () => true }
const v = (c: any, o: any = {}) => VueNodeViewRenderer(c, o) as NodeViewRenderer
export const nodeViews: Record<string, NodeViewRenderer> = {
  toggle: toggleView, callout: v(CalloutView), codeBlock: v(CodeView), image: v(MediaView), video: v(MediaView), audio: v(MediaView), file: v(MediaView), embed: v(EmbedView, own), bookmark: v(EmbedView, own),
  mathBlock: v(MathView), mathInline: v(MathView), mention: v(MentionView), pageLink: v(PageLinkView), database: v(DatabaseNode, own), syncedBlock: v(SyncedView, own), toc: v(TocView), breadcrumb: v(BreadcrumbView), button: v(ButtonView, own), tabs: v(TabsView),
}
