<script setup lang="ts">
/** 按钮：点一下依次执行若干动作（插入内容、新建条目、打开页面、复制文本、打开网址）。 */
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { Plus, Settings2, Trash2, Zap } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { newId } from '@/lib/ids'
import { copyText } from '@/lib/util'
import { openPage } from '@/store/nav'
import { rec } from '@/store/records'
import { commit } from '@/store/tx'
import { confirmBox, openMenu, toast } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import Popover from '@/ui/Popover.vue'
import PagePicker from '@/ui/PagePicker.vue'
import { useCtx } from '../context'
import { mdToHtml } from '../markdown'
import { justInserted } from '../slash'

interface Act { type: 'insert' | 'create' | 'open' | 'copy' | 'url' | 'confirm'; text?: string; id?: string; title?: string; at?: 'above' | 'below' }
const p = defineProps(nodeViewProps), ctx = useCtx()
const at = ref<Element | null>(null), wrap = ref<any>(null), busy = ref(false), picking = ref<{ i: number; el: Element } | null>(null)
const acts = computed<Act[]>(() => p.node.attrs.actions ?? [])
const LABEL: Record<Act['type'], string> = { insert: t('插入内容'), create: t('在数据库中新建条目'), open: t('打开页面'), copy: t('复制文本'), url: t('打开网址'), confirm: t('先询问确认') }
const save = (l: Act[]) => p.updateAttributes({ actions: l })
const upd = (i: number, x: Partial<Act>) => save(acts.value.map((a, j) => (j === i ? { ...a, ...x } : a)))
onMounted(() => { if (justInserted.delete(p.node.attrs.id)) setTimeout(() => { at.value = wrap.value?.$el }, 30) })
async function run() {
  if (!acts.value.length) { if (p.editor.isEditable) at.value = wrap.value.$el; return }
  busy.value = true
  try {
    for (const a of acts.value) {
      if (a.type === 'confirm' && !(await confirmBox({ title: a.text || t('继续执行？') }))) return
      if (a.type === 'insert' && a.text && p.editor.isEditable) { const pos = p.getPos()!; p.editor.commands.insertContentAt(a.at === 'above' ? pos : pos + p.node.nodeSize, mdToHtml(vars(a.text))) }
      if (a.type === 'create' && a.id) { const id = newId(); await commit({ op: 'page.create', id, db_id: a.id, title: vars(a.title ?? ''), template_id: rec.get(a.id)?.settings?.default_template }, { label: t('新建条目') }); toast(t('已新建'), { kind: 'success', action: { label: t('打开'), run: () => openPage(id, 'side') } }) }
      if (a.type === 'open' && a.id) openPage(a.id, ctx.openMode.value)
      if (a.type === 'copy' && a.text) { await copyText(vars(a.text)); toast(t('已复制')) }
      if (a.type === 'url' && /^https?:\/\//.test(a.text ?? '')) window.open(a.text, '_blank', 'noopener')
    }
  } finally { busy.value = false }
}
const vars = (s: string) => s.replace(/\{\{today\}\}/g, new Date().toLocaleDateString('sv')).replace(/\{\{now\}\}/g, new Date().toLocaleString('sv').slice(0, 16))
const add = (e: MouseEvent) => openMenu(e, (Object.keys(LABEL) as Act['type'][]).map((k) => ({ label: LABEL[k], run: () => save([...acts.value, { type: k, ...(k === 'insert' ? { at: 'below' as const, text: '- [ ] ' } : {}) }]) })))
</script>

<template>
  <NodeViewWrapper ref="wrap" class="btnb" :class="{ sel: selected }" :data-id="node.attrs.id" contenteditable="false">
    <button class="btn" :disabled="busy" @click="run"><Zap :size="15" />{{ node.attrs.label || t('按钮') }}</button><button v-if="editor.isEditable" class="icon-btn sm cfg" :aria-label="t('设置')" @click="at = wrap.$el"><Settings2 :size="14" /></button>
    <Popover v-if="at" :anchor="at" :width="360" pad @close="at = null">
      <div class="col" @keydown.stop>
        <input class="input" :value="node.attrs.label" :placeholder="t('按钮文字')" autofocus @change="updateAttributes({ label: ($event.target as HTMLInputElement).value })">
        <div v-for="(a, i) in acts" :key="i" class="act">
          <div class="row"><b class="grow">{{ i + 1 }}. {{ LABEL[a.type] }}</b><select v-if="a.type === 'insert'" class="input sm" style="width: 96px" :value="a.at" @change="upd(i, { at: ($event.target as HTMLSelectElement).value as any })"><option value="below">{{ t('按钮下方') }}</option><option value="above">{{ t('按钮上方') }}</option></select><button class="icon-btn sm" :aria-label="t('删除')" @click="save(acts.filter((_, j) => j !== i))"><Trash2 :size="14" /></button></div>
          <textarea v-if="a.type === 'insert' || a.type === 'copy'" class="input" rows="3" :value="a.text" :placeholder="t('支持 Markdown，可用 {{today}} {{now}}')" @change="upd(i, { text: ($event.target as HTMLTextAreaElement).value })" />
          <input v-else-if="a.type === 'url' || a.type === 'confirm'" class="input sm" :value="a.text" :placeholder="a.type === 'url' ? 'https://' : t('要问的问题')" @change="upd(i, { text: ($event.target as HTMLInputElement).value })">
          <template v-else><button class="btn sm" @click="picking = { i, el: $event.currentTarget as Element }">{{ a.id ? pageTitle(page(a.id)) : a.type === 'create' ? t('选择数据库') : t('选择页面') }}</button><input v-if="a.type === 'create'" class="input sm" :value="a.title" :placeholder="t('标题，可用 {{today}}')" @change="upd(i, { title: ($event.target as HTMLInputElement).value })"></template>
        </div>
        <button class="btn sm ghost" @click="add"><Plus :size="14" />{{ t('添加动作') }}</button>
        <PagePicker v-if="picking" :anchor="picking.el" :kind="acts[picking.i]?.type === 'create' ? 'database' : undefined" @close="picking = null" @pick="upd(picking!.i, { id: $event }); picking = null" />
      </div>
    </Popover>
  </NodeViewWrapper>
</template>

<style scoped>.act { display: grid; gap: 6px; padding: 9px; border-radius: var(--r-2); background: var(--bg-soft); } .act b { font-weight: 500; font-size: 13px; }</style>
