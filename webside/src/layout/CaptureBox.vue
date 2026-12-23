<script setup lang="ts">
/** 随手记：想到什么敲什么，回车就存。@ 或 [[ 链接任何一条，#标签 和日期自动归到对应的列；Shift+回车写正文。 */
import { CalendarDays, ChevronDown, CornerDownLeft, Hash, Link2, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Draft } from '@/database/links'
import LinkMenu from '@/database/LinkMenu.vue'
import { linkColumn, linkRow, Pool } from '@/database/values'
import { paragraph, split } from '@/lib/capture'
import { formatDate, type DateValue } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import { openPage } from '@/store/nav'
import { dbRows, dbs, dbState, isLocked, liveProps, rec, ws } from '@/store/records'
import { commit, together } from '@/store/tx'
import { toastError, type Anchor } from '@/store/ui'
import { can, createPage, databaseOp, loadDatabase, page, pageTitle } from '@/store/workspace'
import type { Op } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import PagePicker from '@/ui/PagePicker.vue'

/** when：从日历上点进来的，日期已经定了；话里又写了别的日期就以写的为准 */
const p = defineProps<{ focus?: boolean; when?: DateValue }>()
const emit = defineEmits<{ leave: []; saved: [id: string] }>()
const KEY = `gotion:capture-to:${ws.info!.id}`, DRAFT = `gotion:capture:${ws.info!.id}`
const el = ref<HTMLTextAreaElement | null>(null), text = ref(localStorage.getItem(DRAFT) ?? ''), draft = new Draft(), keep = ref(new Set<string>()), at = ref<Anchor | null>(null), busy = ref(false)
const saved = ref<{ id: string; title: string; to: string } | null>(null)
const to = ref(localStorage.getItem(KEY) ?? '')
const target = computed(() => page(to.value)), ok = computed(() => !!target.value && !target.value.trashed_at && !target.value.archived_at && can(to.value, target.value.kind === 'database' ? 'content' : 'edit'))
const isDb = computed(() => ok.value && target.value!.kind === 'database'), cols = computed(() => (isDb.value ? liveProps(dbState(to.value)) : []))
watch(to, (id) => { if (isDb.value) loadDatabase(id).catch(toastError) }, { immediate: true })
watch(isDb, (v) => { if (v) loadDatabase(to.value).catch(toastError) })
// 标签列里没有的选项要能改结构才加得了
const tagCol = computed(() => cols.value.find((x) => x.type === 'multi_select' && !isLocked(x))), dateCol = computed(() => cols.value.find((x) => x.type === 'date' && !isLocked(x)))
const nameOf = (id: string) => pageTitle(rec.get(id) ?? page(id))
/** 还没选过放哪：第一次存的时候建一张「随手记」，标签、日期、链接都有地方放 */
const fresh = computed(() => !ok.value)
const got = computed(() => split(draft.close(text.value), nameOf, { tags: fresh.value || !!tagCol.value, date: fresh.value || !!dateCol.value, keep: keep.value }))
const refuse = (w: string) => { keep.value = new Set([...keep.value, w]); el.value?.focus() }

const grow = () => { const i = el.value; if (i) { i.style.height = '0'; i.style.height = Math.min(i.scrollHeight, 260) + 'px' } }
watch(text, (v) => { grow(); if (v) { localStorage.setItem(DRAFT, v); saved.value = null } else localStorage.removeItem(DRAFT) }, { flush: 'post' })
onMounted(grow)
onBeforeUnmount(() => { if (text.value) localStorage.setItem(DRAFT, draft.close(text.value)) })
if (text.value.includes('[[')) text.value = draft.open(text.value)

function pick(id: string) { to.value = id; at.value = null; localStorage.setItem(KEY, id); requestAnimationFrame(() => el.value?.focus()) }
async function save() {
  const g = got.value
  if (busy.value || !(g.title || g.links.length || g.tags.length || g.date || g.body.length)) return
  busy.value = true
  try {
    if (isDb.value && dbState(to.value).state.status !== 'ready') await loadDatabase(to.value)
    const id = newId(), rest = g.body.map((l) => paragraph(l, nameOf))
    together(t('随手记'), () => {
      if (fresh.value) {
        const op = databaseOp({ title: t('随手记'), icon: '✏️', properties: [
          { id: 'title', name: t('名称'), type: 'title' }, { id: shortId(), name: t('标签'), type: 'multi_select', config: { options: [] } }, { id: shortId(), name: t('日期'), type: 'date' },
          { id: shortId(), name: t('自由链接'), type: 'page_ref' }, { id: shortId(), name: t('创建时间'), type: 'created_time' }] })
        void commit(op)
        to.value = op.id
        localStorage.setItem(KEY, op.id)
      }
      if (!isDb.value) {
        const refs = g.links.length ? [paragraph(g.links.map((i) => `[[${i}]]`).join(' '), nameOf)] : []
        const content = [...refs, ...rest]
        createPage({ id, parent_id: to.value, title: g.title, ...(content.length ? { content: { type: 'doc', content } } : {}) })
        return
      }
      const db = to.value, pool = new Pool(), props: Record<string, unknown> = {}
      let title = g.title
      if (g.tags.length && tagCol.value) {
        // 不能加选项的人，新标签原样留在标题里
        const names = new Set<string>((tagCol.value.config.options ?? []).map((o: { name: string }) => o.name.toLowerCase())), fit = g.tags.filter((x) => can(db, 'edit') || names.has(x.toLowerCase()))
        title = [title, ...g.tags.filter((x) => !fit.includes(x)).map((x) => '#' + x)].filter(Boolean).join(' ')
        if (fit.length) props[tagCol.value.id] = fit.map((x) => pool.id(tagCol.value!, x))
      }
      const when = g.date?.value ?? p.when
      let day = dateCol.value
      if (when && !day && p.when && can(db, 'edit') && !target.value?.settings?.locked) {  // 从日历上记到一张没有日期的表：补一列，不然记完就找不到了
        const col = shortId()
        void commit({ op: 'prop.create', database_id: db, id: col, name: t('日期'), type: 'date', config: {}, position: posBetween(cols.value.at(-1)?.position, null) })
        day = dbs.get(db)!.props.get(col)
      }
      if (when && day) props[day.id] = when
      const hold = !g.links.length || linkColumn(db), content = [...(hold ? [] : [paragraph(g.links.map((i) => `[[${i}]]`).join(' '), nameOf)]), ...rest]
      const last = dbRows(dbState(db)).reduce((m, r) => (r.position > m ? r.position : m), '')
      const ops: Op[] = [...pool.ops(), { op: 'page.create', id, kind: 'page', db_id: db, title, position: posBetween(last || undefined, null), ...(Object.keys(props).length ? { props } : {}), ...(content.length ? { content: { type: 'doc', content } } : {}) }]
      void commit(ops)
      if (hold) for (const x of g.links) linkRow(id, db, x)
    })
    saved.value = { id, title: g.title || t('无标题'), to: pageTitle(target.value) }
    text.value = ''
    keep.value = new Set()
    emit('saved', id)
    el.value?.focus()
  } catch (e) { toastError(e) } finally { busy.value = false }
}
function key(e: KeyboardEvent) {
  if (e.isComposing || e.key !== 'Enter' || e.shiftKey || e.altKey) return
  e.preventDefault()
  void save()
}
const open = () => { const id = saved.value!.id; emit('leave'); openPage(id) }
defineExpose({ focus: () => el.value?.focus() })
</script>

<template>
  <div class="cap">
    <textarea ref="el" v-model="text" rows="1" :autofocus="focus" :aria-label="t('随手记')" :placeholder="t('随手记一条…… @ 链接，#标签，写上「明天」自动填日期')" @keydown="key" />
    <LinkMenu v-if="el" :input="el" :draft="draft" />
    <div class="foot">
      <button type="button" class="to" :aria-label="t('记到哪里')" @click="at = $event.currentTarget as Element"><PageIcon :icon="ok ? target!.icon : '✏️'" :kind="ok ? target!.kind : 'database'" :size="16" /><span class="ellipsis">{{ ok ? pageTitle(target) : t('随手记') }}</span><ChevronDown :size="13" /></button>
      <div class="got" aria-live="polite">
        <span v-if="saved" class="ok">{{ t('已记到「{name}」', { name: saved.to }) }}<button type="button" @click="open">{{ t('打开') }}</button></span>
        <template v-else>
          <span v-for="x in got.tags" :key="'t' + x" class="k"><Hash :size="12" />{{ x }}<button type="button" :aria-label="t('不是标签：{name}', { name: x })" @click="refuse('#' + x)"><X :size="11" /></button></span>
          <span v-if="when && isDb && !dateCol && !can(to, 'edit')" class="dimmer">{{ t('这里没有日期列，日历上看不到') }}</span>
          <span v-if="got.date" class="k"><CalendarDays :size="12" />{{ formatDate(got.date.value) }}<button type="button" :aria-label="t('不是日期：{name}', { name: got.date.word })" @click="refuse(got.date.word)"><X :size="11" /></button></span>
          <span v-for="i in got.links" :key="i" class="k"><Link2 :size="12" />{{ nameOf(i) }}</span>
        </template>
      </div>
      <button type="button" class="btn primary sm" :disabled="busy || !text.trim()" @click="save">{{ t('记下') }}<CornerDownLeft :size="13" /></button>
    </div>
    <PagePicker v-if="at" :anchor="at" :placeholder="t('搜索表格或页面…')" @pick="pick" @close="at = null" />
  </div>
</template>

<style scoped>
.cap { border: 1px solid var(--line-2); border-radius: var(--r-3); background: var(--bg-raise); transition: border-color .12s, box-shadow .12s; }
.cap:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
textarea { display: block; width: 100%; padding: 13px 15px 4px; border: 0; outline: none; background: none; resize: none; font: 15.5px/1.55 var(--font); color: var(--fg); }
.foot { display: flex; align-items: center; gap: 8px; padding: 6px 8px 8px; min-width: 0; }
.to { display: flex; align-items: center; gap: 6px; flex: none; max-width: 200px; height: 28px; padding: 0 8px; border-radius: var(--r-2); color: var(--fg-2); font-size: 13px; } .to:hover { background: var(--bg-hover); }
.got { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; gap: 5px; font-size: 12.5px; }
.k { display: inline-flex; align-items: center; gap: 4px; max-width: 180px; height: 24px; padding: 0 7px; border-radius: 12px; background: var(--accent-soft); color: var(--accent-text); white-space: nowrap; overflow: hidden; } .k button { display: grid; place-items: center; width: 16px; height: 16px; border-radius: 50%; } .k button:hover { background: var(--bg-active); }
.ok { color: var(--fg-3); line-height: 24px; } .ok button { margin-left: 8px; color: var(--accent-text); font-weight: 500; } .ok button:hover { text-decoration: underline; }
.btn.primary { flex: none; display: inline-flex; align-items: center; gap: 6px; }
@media (max-width: 760px) { .to { max-width: 130px; } textarea { font-size: 16px; } }
@media (pointer: coarse) { .to { height: 36px; } .k { height: 30px; } .k button { width: 26px; height: 26px; } }
</style>
