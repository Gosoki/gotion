<script setup lang="ts">
/** 数据库条目页面顶部的属性列表。 */
import { ChevronDown, ChevronUp, EyeOff, Lock, MessageSquareText, Plus } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, onUnmounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import CommentInput from '@/page/CommentInput.vue'
import Thread from '@/page/Thread.vue'
import { createDiscussion, discussionsOf } from '@/store/discussions'
import { dbState, liveProps, rec } from '@/store/records'
import { session } from '@/store/session'
import { commit } from '@/store/tx'
import { openMenu, type MenuItem } from '@/store/ui'
import { can, defaultOptions, useDatabase } from '@/store/workspace'
import type { CommentSeg, Prop } from '@/types'
import Popover from '@/ui/Popover.vue'
import Cell from './Cell.vue'
import { ADDABLE, propLabel } from './ctx'
import { safeValue } from './engine'
import FormulaEditor from './FormulaEditor.vue'
import { isEmpty } from './formula/run'
import { PROP_ICONS } from './icons'
import LinkMenu from './LinkMenu.vue'
import { Draft } from './links'
import PropPanel from './PropPanel.vue'
import ValueEditor from './ValueEditor.vue'
import { fromText, isEditable, limitText, Pool, rawOf, setValue } from './values'

const p = defineProps<{ id: string; editable: boolean }>()
const row = computed(() => rec.get(p.id)), dbId = rec.get(p.id)?.db_id ?? ''
let off: (() => void) | undefined
onMounted(() => { if (dbId && rec.has(dbId)) off = useDatabase(dbId) })
onUnmounted(() => off?.())
const d = dbState(dbId), all = computed(() => liveProps(d).filter((x) => x.type !== 'title'))
const structural = computed(() => p.editable && can(dbId, 'edit') && !rec.get(dbId)?.settings?.locked)
const more = ref(false)
const isHidden = (x: Prop) => x.config.visibility === 'hide' || (x.config.visibility === 'nonempty' && isEmpty(safeValue(row.value!, x)))
const hidden = computed(() => all.value.filter(isHidden)), shown = computed(() => (more.value ? all.value : all.value.filter((x) => !isHidden(x))))
const editing = ref<{ x: Prop; el: Element } | null>(null), text = ref(''), config = ref<{ x: Prop; el: Element; fresh?: boolean } | null>(null), root = ref<HTMLElement | null>(null)
const TEXTY = ['text', 'number', 'url', 'email', 'phone']
function edit(x: Prop, el: HTMLElement) {
  if (!p.editable) return
  if (x.type === 'checkbox') { setValue(p.id, x, !rawOf(row.value!, x)); return }
  if (TEXTY.includes(x.type)) { if (text.value === x.id) return; text.value = x.id; field.value = null; setTimeout(() => { const i = root.value?.querySelector<HTMLTextAreaElement>('.ti'); if (i) { const old = String(rawOf(row.value!, x) ?? ''); opened = old; i.value = x.type === 'text' ? draft.open(old) : old; field.value = i; grow(i); i.focus(); i.setSelectionRange(9e9, 9e9) } }); return }
  if (isEditable(x) || (x.type === 'formula' && structural.value)) editing.value = { x, el }
}
/** 对某个属性的讨论：就地展开，不用打开评论面板 */
const talk = ref<{ x: Prop; el: Element } | null>(null)
const threads = (k: string) => discussionsOf(p.id).filter((s) => s.anchor?.prop === k && !s.resolved_at), said = (k: string) => threads(k).reduce((n, s) => n + s.comments.length, 0)
const say = async (b: CommentSeg[]) => !!(await createDiscussion(p.id, b, { prop: talk.value!.x.id }))
const grow = (i: HTMLTextAreaElement) => { i.style.height = '0'; i.style.height = i.scrollHeight + 'px' }
const draft = new Draft(), field = ref<HTMLTextAreaElement | null>(null)
let opened = ''  // 打开时的原文。没改过就不写回，免得盖掉别人在这期间的修改
function finish(x: Prop, el: HTMLTextAreaElement) { if (text.value !== x.id) return; const s = x.type === 'text' ? draft.close(el.value) : el.value, v = fromText(x, s, new Pool()); text.value = ''; if (s !== opened && v !== undefined) setValue(p.id, x, v) }
onBeforeUnmount(() => { const x = d.props.get(text.value); if (x && field.value) finish(x, field.value) })
function nextField(x: Prop, dir: number) { const l = shown.value, y = l[l.findIndex((q) => q.id === x.id) + dir]; if (y) setTimeout(() => root.value?.querySelector<HTMLElement>(`[data-p="${y.id}"] .v`)?.focus()) }
const add = (e: MouseEvent) => openMenu(e, ADDABLE.map((k): MenuItem => ({ icon: PROP_ICONS[k], label: propLabel(k), run: () => { const id = shortId(); void commit({ op: 'prop.create', database_id: dbId, id, name: propLabel(k), type: k, config: k === 'status' ? { options: defaultOptions.status() } : ['select', 'multi_select'].includes(k) ? { options: [] } : {}, position: posBetween(all.value.at(-1)?.position, null) }, { label: t('新建属性') }); setTimeout(() => { const el = root.value?.querySelector(`[data-p="${id}"] .k`); if (el) config.value = { x: d.props.get(id)!, el, fresh: true } }, 40) } })), { search: true, width: 220 })
const drag = ref(''), over = ref('')
function drop() { const l = all.value.filter((x) => x.id !== drag.value), i = l.findIndex((x) => x.id === over.value), from = all.value.findIndex((x) => x.id === drag.value), to = all.value.findIndex((x) => x.id === over.value); if (drag.value && i >= 0 && from !== to) { const at = to > from ? i + 1 : i; void commit({ op: 'prop.update', database_id: dbId, id: drag.value, set: { position: posBetween(l[at - 1]?.position, l[at]?.position) } }, { label: t('调整属性顺序') }) } drag.value = over.value = '' }
</script>

<template>
  <div v-if="row" ref="root" class="rowprops">
    <div v-for="x in shown" :key="x.id" class="p" :data-p="x.id" :class="{ over: over === x.id && drag }" @dragover="drag && ($event.preventDefault(), over = x.id)" @drop.prevent="drop">
      <button class="k" :title="[x.description, limitText(x)].filter(Boolean).join('\n')" :draggable="structural" @click="structural && (config = { x, el: $event.currentTarget as Element })" @dragstart="drag = x.id" @dragend="drag = over = ''"><component :is="PROP_ICONS[x.type]" :size="16" /><span class="ellipsis">{{ x.name }}</span><component :is="x.config.restrict === 'hidden' ? EyeOff : Lock" v-if="x.config.restrict" :size="12" class="lk" :aria-label="limitText(x)" /></button>
      <textarea v-if="text === x.id" class="ti" rows="1" :inputmode="x.type === 'number' ? 'decimal' : undefined" @input="grow($event.target as HTMLTextAreaElement)" @blur="finish(x, $event.target as HTMLTextAreaElement)" @keydown.enter.exact="!$event.isComposing && ($event.preventDefault(), ($event.target as HTMLElement).blur())" @keydown.esc.stop="($event.target as HTMLElement).blur()" />
      <div v-else class="v" :class="{ off: !editable || (!isEditable(x) && x.type !== 'formula') }" tabindex="0" role="button" @click="edit(x, $event.currentTarget as HTMLElement)" @keydown.enter.self.prevent="edit(x, $event.currentTarget as HTMLElement)" @keydown.space.self.prevent="edit(x, $event.currentTarget as HTMLElement)" @keydown.down.self.prevent="nextField(x, 1)" @keydown.up.self.prevent="nextField(x, -1)"><Cell v-if="!isEmpty(safeValue(row, x)) || ['checkbox', 'button', 'formula', 'status'].includes(x.type)" :row="row" :prop="x" wrap links big :writable="editable" @toggle="setValue(id, x, !rawOf(row!, x))" /><span v-else class="em">{{ t('空') }}</span></div>
      <button v-if="session.user && (said(x.id) || can(id, 'comment'))" class="say" :class="{ on: said(x.id) }" :aria-label="t('评论「{name}」', { name: x.name })" @click="talk = { x, el: $event.currentTarget as Element }"><MessageSquareText :size="15" /><small v-if="said(x.id)">{{ said(x.id) }}</small></button>
    </div>
    <div class="acts"><button v-if="hidden.length" @click="more = !more"><component :is="more ? ChevronUp : ChevronDown" :size="15" />{{ more ? t('收起') : t('还有 {n} 个属性', { n: hidden.length }) }}</button><button v-if="structural" class="ad" @click="add"><Plus :size="15" />{{ t('添加属性') }}</button></div>
    <LinkMenu v-if="text && field && d.props.get(text)?.type === 'text'" :key="text" :input="field" :draft="draft" :self="id" />
    <Popover v-if="editing" :key="editing.x.id" :anchor="editing.el" :width="['date', 'formula'].includes(editing.x.type) ? 'auto' : 300" @close="editing = null"><FormulaEditor v-if="editing.x.type === 'formula'" :prop="editing.x" :row="row" @close="editing = null" /><ValueEditor v-else :prop="d.props.get(editing.x.id)!" :value="rawOf(row, editing.x)" :row-id="id" @change="setValue(id, editing!.x, $event)" @done="editing = null" /></Popover>
    <Popover v-if="talk" :anchor="talk.el" placement="bottom-end" :width="340" pad @close="talk = null"><div class="talk"><b>{{ talk.x.name }}</b><Thread v-for="s in threads(talk.x.id)" :key="s.id" :d="s" :page-id="id" inline /><CommentInput v-if="!said(talk.x.id) && can(id, 'comment')" :page-id="id" focus :placeholder="t('评论这个属性…')" :send="say" /></div></Popover>
    <Popover v-if="config" :anchor="config.el" :width="296" @close="config = null"><PropPanel :prop="config.x" :row="row" :focus-name="config.fresh" @close="config = null" /></Popover>
  </div>
</template>

<style scoped>
.rowprops { font: 14px/1.5 var(--font); padding-top: 10px; }
.p { display: grid; grid-template-columns: 164px minmax(0, 1fr) auto; align-items: start; gap: 4px; margin: 1px 0; }
.say { display: flex; align-items: center; gap: 4px; height: 34px; min-width: 34px; justify-content: center; padding: 0 7px; border-radius: var(--r-2); color: var(--fg-3); opacity: 0; } .p:hover .say, .say:focus-visible, .say.on { opacity: 1; } .say:hover { background: var(--bg-hover); color: var(--fg); } .say.on { color: var(--accent-text); } .say small { font-weight: 600; } @media (hover: none) { .say { opacity: .55; } }
.talk { display: grid; gap: 8px; font: 14px/1.5 var(--font); }
.over { box-shadow: 0 -2px 0 var(--accent); }
.k { display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 8px; margin-left: -8px; border-radius: var(--r-2); color: var(--fg-3); } .k:hover { background: var(--bg-hover); }
.v { min-height: 34px; display: flex; align-items: center; padding: 5px 9px; border-radius: var(--r-2); cursor: pointer; min-width: 0; } .v:hover:not(.off) { background: var(--bg-hover); } .off { cursor: default; } .v :deep(.right) { justify-content: flex-start; } .v :deep(.meter) { justify-content: flex-start; }
.em { color: var(--fg-4); }
.ti { width: 100%; border: 0; outline: none; resize: none; padding: 6px 9px; min-height: 34px; background: var(--bg-raise); border-radius: var(--r-2); box-shadow: 0 0 0 2px var(--accent); display: block; overflow: hidden; }
.acts { display: flex; gap: 4px; margin-left: -8px; } .acts button { display: flex; align-items: center; gap: 7px; height: 30px; padding: 0 8px; border-radius: var(--r-2); color: var(--fg-3); } .acts button:hover { background: var(--bg-hover); } .ad { opacity: 0; } .rowprops:hover .ad, .ad:focus-visible { opacity: 1; }
@media (max-width: 760px) { .p { grid-template-columns: 116px minmax(0, 1fr) auto; } .ad { opacity: 1; } .ti { font-size: 16px; } }
</style>
