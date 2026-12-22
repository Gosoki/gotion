<script setup lang="ts">
/** 存网页：来自书签按钮或系统「分享」。记住上次存到哪里，平时直接回车就行。 */
import { ChevronDown, Globe, LoaderCircle } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import { receive, toContent, type ClipSource } from '@/lib/clip'
import { t } from '@/lib/i18n'
import { openPage } from '@/store/nav'
import { dbRows, dbState, liveProps, ws } from '@/store/records'
import { unsaved } from '@/store/tx'
import { toast, toastError, type Anchor } from '@/store/ui'
import { posBetween } from '@/lib/ids'
import { can, createPage, loadDatabase, page, pageTitle } from '@/store/workspace'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'
import PagePicker from '@/ui/PagePicker.vue'

const p = defineProps<{ from: ClipSource }>()
const emit = defineEmits<{ close: [] }>()
const KEY = `gotion:clip-to:${ws.info!.id}`
const popup = !!window.opener  // 书签按钮开的小窗口，存完就关
const title = ref(p.from.title), note = ref(p.from.text), found = ref<Awaited<ReturnType<typeof toContent>>>(null), whole = ref(true), waiting = ref(popup), busy = ref(false), at = ref<Anchor | null>(null)
const to = ref(localStorage.getItem(KEY) ?? ''), host = computed(() => (p.from.url ? new URL(p.from.url).host : ''))
const target = computed(() => page(to.value)), ok = computed(() => !!target.value && !target.value.trashed_at && can(to.value, 'content'))
let meta: Record<string, string> = {}, looked: Promise<unknown> = Promise.resolve()
onMounted(async () => {
  if (p.from.url) looked = get(`/unfurl?url=${encodeURIComponent(p.from.url)}`).then((m) => { meta = m; if (!title.value) title.value = m.title ?? '' }).catch(() => {})
  if (popup) {
    try { const b = await receive(); if (b) found.value = await toContent(b, p.from.url); if (found.value?.title && title.value === p.from.title) title.value = found.value.title } catch { /* 挑不出正文：只存网址 */ }
    waiting.value = false
  }
})
const leave = () => (popup ? window.close() : emit('close'))
const pick = (id: string) => { to.value = id; at.value = null; localStorage.setItem(KEY, id) }
async function save() {
  if (busy.value || waiting.value) return
  busy.value = true
  try {
    await Promise.race([looked, new Promise((r) => setTimeout(r, 3000))])
    const db = ok.value && target.value!.kind === 'database' ? to.value : ''
    let props: Record<string, unknown> | undefined
    if (db) { await loadDatabase(db); const u = liveProps(dbState(db)).find((x) => x.type === 'url'); if (u && p.from.url) props = { [u.id]: p.from.url } }
    const content = [
      ...note.value.split('\n').filter((x) => x.trim()).map((x) => ({ type: 'paragraph', content: [{ type: 'text', text: x }] })),
      ...(p.from.url ? [{ type: 'bookmark', attrs: { url: p.from.url, title: meta.title || title.value || null, description: meta.description || found.value?.excerpt || null, image: meta.image || null, icon: meta.icon || null } }] : []),
      ...(found.value && whole.value ? found.value.content : []),
    ]
    const id = createPage({ ...(db ? { db_id: db, position: posBetween(dbRows(dbState(db)).reduce((m, r) => (r.position > m ? r.position : m), '') || undefined, null) } : ok.value ? { parent_id: to.value } : {}), title: title.value.trim() || host.value, ...(props ? { props } : {}), ...(content.length ? { content: { type: 'doc', content } } : {}) })
    const saved = await Promise.race([unsaved(id)?.settled ?? true, new Promise<'later'>((r) => setTimeout(r, 8000, 'later'))])
    if (!saved) return  // 原因已经提示过了
    if (saved === 'later') { toast(t('现在连不上服务器，联网后会自动保存')); emit('close'); return }
    if (popup) { leave(); return }
    toast(t('已存到「{name}」', { name: ok.value ? pageTitle(target.value) : t('私人') }), { kind: 'success', action: { label: t('打开'), run: () => openPage(id) } })
    emit('close')
  } catch (e) { toastError(e) } finally { busy.value = false }
}
</script>

<template>
  <Dialog :title="t('存网页')" :width="500" @close="leave">
    <form class="col" @submit.prevent="save">
      <input v-model="title" class="input" autofocus :placeholder="t('标题')" :aria-label="t('标题')">
      <div v-if="host" class="src"><Globe :size="14" /><span class="ellipsis">{{ host }}</span></div>
      <textarea v-model="note" class="input" rows="2" :placeholder="t('记一句为什么存它（可不填）')" :aria-label="t('备注')" />
      <div v-if="waiting" class="src"><LoaderCircle :size="14" class="spin" />{{ t('正在挑出正文…') }}</div>
      <button v-else-if="found" type="button" role="switch" :aria-checked="whole" class="body" @click="whole = !whole"><span><b>{{ t('保存正文') }}</b><small>{{ found.excerpt }}</small></span><i class="switch" :class="{ on: whole }" /></button>
      <div v-else-if="popup" class="src">{{ t('没有挑出正文，只保存网址。也可以先选中要存的内容再点书签。') }}</div>
      <div class="foot">
        <button type="button" class="btn to" @click="at = $event.currentTarget as Element"><span class="dimmer">{{ t('存到') }}</span><template v-if="ok"><PageIcon :icon="target!.icon" :kind="target!.kind" :size="16" /><span class="ellipsis">{{ pageTitle(target) }}</span></template><span v-else>{{ t('私人') }}</span><ChevronDown :size="13" /></button>
        <button class="btn primary" :disabled="busy || waiting">{{ busy ? t('正在保存…') : t('保存') }}</button>
      </div>
    </form>
    <PagePicker v-if="at" :anchor="at" :placeholder="t('搜索表格或页面…')" @pick="pick" @close="at = null" />
  </Dialog>
</template>

<style scoped>
.col { display: grid; gap: 12px; padding: 6px 22px 20px; }
textarea { height: auto; padding: 7px 10px; resize: vertical; }
.src { display: flex; align-items: center; gap: 7px; color: var(--fg-3); font-size: 14px; min-width: 0; }
.body { display: flex; align-items: center; gap: 14px; padding: 11px 13px; border-radius: var(--r-2); background: var(--bg-soft); text-align: left; } .body > span { flex: 1; min-width: 0; } .body b { display: block; font-weight: 550; }
.body small { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; color: var(--fg-3); font-size: 13px; line-height: 1.5; }
.foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; } .to { min-width: 0; max-width: 70%; } .to svg { flex: none; }
</style>
