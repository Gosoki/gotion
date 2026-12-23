<script setup lang="ts">
/** 同步块：内容是独立的协作文档，任意多处引用，改一处处处变。 */
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { Copy, RefreshCw, Unlink } from '@lucide/vue'
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { openPage } from '@/store/nav'
import { page, pageTitle } from '@/store/workspace'
import { toast } from '@/store/ui'
import { copyText } from '@/lib/util'
import { useCtx } from '../context'
import { freshIds } from '../schema'
import { justInserted } from '../slash'

const Editor = defineAsyncComponent(() => import('../Editor.vue'))
const p = defineProps(nodeViewProps), ctx = useCtx(), inner = ref<any>(null)
const home = computed(() => (p.node.attrs.pageId === ctx.pageId ? null : page(p.node.attrs.pageId)))
// 刚插入时把光标放进去
if (justInserted.delete(p.node.attrs.id)) { const off = watch(inner, (e) => { if (e?.focus) { off(); e.focus('start') } }, { flush: 'post' }) }
async function copy() {
  const { docId, pageId } = p.node.attrs
  const html = `<div data-pm-slice="0 0 []"><div data-type="syncedBlock" data-doc-id="${docId}" data-page-id="${pageId}"></div></div>`
  try { await navigator.clipboard.write([new ClipboardItem({ 'text/html': new Blob([html], { type: 'text/html' }), 'text/plain': new Blob([' '], { type: 'text/plain' }) })]) } catch { await copyText(html) }
  toast(t('已复制，粘贴到任意页面即可同步显示'))
}
function unsync() {
  const json = inner.value?.editor?.getJSON?.()?.content ?? []
  if (!json.length) { toast(t('内容还没加载出来，稍后再试'), { kind: 'error' }); return }  // 没加载出来就替换，等于把内容删了
  const pos = p.getPos()!
  p.editor.chain().focus().insertContentAt({ from: pos, to: pos + p.node.nodeSize }, freshIds(json)).run()
}
</script>

<template>
  <NodeViewWrapper class="synced" :class="{ sel: selected }" :data-id="node.attrs.id" contenteditable="false">
    <div class="sy-bar"><span><RefreshCw :size="12" />{{ t('同步块') }}</span><button v-if="home" @click="openPage(home.id)">{{ t('来自「{name}」', { name: pageTitle(home) }) }}</button><button @click="copy"><Copy :size="12" />{{ t('复制并同步') }}</button><button v-if="editor.isEditable" @click="unsync"><Unlink :size="12" />{{ t('取消同步') }}</button></div>
    <Editor v-if="!ctx.nested" :id="node.attrs.docId" ref="inner" :page-id="ctx.pageId" :editable="editor.isEditable" nested :placeholder="t('在这里写的内容会同步到每一处')" @keydown.stop @paste.stop @copy.stop @cut.stop />
    <p v-else class="dimmer">{{ t('同步块里不能再放同步块') }}</p>
  </NodeViewWrapper>
</template>
