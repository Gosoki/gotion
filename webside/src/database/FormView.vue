<script setup lang="ts">
/** 表单视图：搭建问卷，发布成公开链接，回答直接成为数据库条目。 */
import { ExternalLink, Eye, EyeOff, Globe, GripVertical, Link2, PencilLine, Plus, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { COLORS, colorName } from '@/lib/colors'
import { copyText } from '@/lib/util'
import { openMenu, toast } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import { propLabel, useDb } from './ctx'
import FormField, { type Question } from './FormField.vue'
import { PROP_ICONS } from './icons'
import { visible, type When } from './questions'

defineProps<{ comments: Record<string, number> }>()
const db = useDb(), c = db.config, FORM = ['title', 'text', 'number', 'select', 'multi_select', 'status', 'date', 'checkbox', 'url', 'email', 'phone']
interface Q { id: string; label?: string; description?: string; required?: boolean; long?: boolean; hidden?: boolean; when?: When }
const qs = computed<Q[]>(() => (c.value.questions as Q[] | undefined) ?? db.props.value.filter((p) => FORM.includes(p.type) && !p.config.restrict).map((p) => ({ id: p.id })))
const live = computed(() => qs.value.filter((q) => db.d.props.get(q.id) && !db.d.props.get(q.id)!.deleted_at)), missing = computed(() => db.props.value.filter((p) => FORM.includes(p.type) && !qs.value.some((q) => q.id === p.id)))
const save = (l: Q[]) => db.set({ questions: l }, t('编辑表单')), upd = (id: string, x: Partial<Q>) => save(qs.value.map((q) => (q.id === id ? { ...q, ...x } : q)))
const cur = ref(''), preview = ref(false), drag = ref(''), over = ref(''), demo = ref<Record<string, any>>({})
function drop() { const l = [...qs.value], i = l.findIndex((q) => q.id === drag.value), j = l.findIndex((q) => q.id === over.value); if (i >= 0 && j >= 0 && i !== j) { const [x] = l.splice(i, 1); l.splice(j, 0, x!); save(l) } drag.value = over.value = '' }
const asQ = (q: Q): Question => { const p = db.d.props.get(q.id)!; return { id: p.id, type: p.type, name: q.label || p.name, description: q.description ?? p.description, required: q.required, long: q.long, when: q.when, options: p.config.options ?? [] } }
/** 只能依赖排在前面的题目 */
const before = (q: Q) => live.value.slice(0, live.value.indexOf(q)).filter((x) => !x.hidden)
const CHOICE = ['select', 'status', 'multi_select']
const nameOf = (q: Q) => q.label || db.d.props.get(q.id)!.name
const choices = (id: string) => { const p = db.d.props.get(id); return p && CHOICE.includes(p.type) ? (p.config.options ?? []) as { id: string; name: string }[] : [] }
const flipAny = (q: Q, o: string) => { const l = q.when!.any ?? []; upd(q.id, { when: { id: q.when!.id, any: l.includes(o) ? l.filter((x) => x !== o) : [...l, o] } }) }
const url = computed(() => `${location.origin}/f/${db.view.value?.id}`)
const copy = async () => { await copyText(url.value); toast(t('链接已复制')) }
const add = (e: MouseEvent) => openMenu(e, [...(missing.value.length ? [{ title: t('已有属性') }, ...missing.value.map((p) => ({ icon: PROP_ICONS[p.type], label: p.name, run: () => save([...qs.value, { id: p.id }]) })), { divider: true }] : []), { title: t('新建问题') }, ...(['text', 'select', 'multi_select', 'number', 'date', 'checkbox', 'email', 'phone', 'url'] as const).map((x) => ({ icon: PROP_ICONS[x], label: propLabel(x), run: () => { const id = db.addProp(x); save([...qs.value, { id }]); cur.value = id } }))])
const val = (e: Event) => (e.target as HTMLInputElement).value
defineExpose({ insertRow: () => db.create({ open: true }) })
</script>

<template>
  <div class="fv" :class="{ inline: !db.full }">
    <div class="bar"><button class="btn sm" @click="preview = !preview"><component :is="preview ? PencilLine : Eye" :size="14" />{{ preview ? t('继续编辑') : t('预览') }}</button><span class="grow" />
      <template v-if="db.structural.value"><button role="switch" :aria-checked="!!(c.public)" class="pub" @click="db.set({ public: c.public ? undefined : true })"><Globe :size="15" />{{ t('公开收集') }}<i class="switch" :class="{ on: c.public }" /></button><template v-if="c.public"><button class="btn sm" @click="copy"><Link2 :size="14" />{{ t('复制链接') }}</button><a class="icon-btn" :href="url" target="_blank" :aria-label="t('打开表单')"><ExternalLink :size="15" /></a></template></template>
    </div>
    <div class="sheet">
      <template v-if="preview || !db.structural.value"><h2>{{ c.title || pageTitle(db.page.value) }}</h2><p v-if="c.description" class="dim ds">{{ c.description }}</p><FormField v-for="q in visible(live.filter((x) => !x.hidden), demo)" :key="q.id" :q="asQ(q)" :model-value="demo[q.id]" @update:model-value="demo[q.id] = $event" /><button class="btn primary lg" disabled style="justify-self: start">{{ c.submit_label || t('提交') }}</button></template>
      <template v-else>
        <input class="tt" :value="c.title" :placeholder="pageTitle(db.page.value)" :aria-label="t('表单标题')" @change="db.set({ title: val($event) || undefined })">
        <textarea class="ds" rows="2" :value="c.description" :placeholder="t('写一段说明（可选）')" @change="db.set({ description: val($event) || undefined })" />
        <div v-for="q in live" :key="q.id" class="q" :class="{ cur: cur === q.id, off: q.hidden, over: over === q.id && drag }" @click="cur = q.id" @dragover.prevent="drag && (over = q.id)" @drop.prevent="drop">
          <span class="grip" draggable="true" @dragstart="drag = q.id" @dragend="drag = over = ''"><GripVertical :size="15" /></span>
          <template v-if="cur === q.id"><div class="col"><input class="input" :value="q.label" :placeholder="db.d.props.get(q.id)!.name" :aria-label="t('问题')" @change="upd(q.id, { label: val($event) || undefined })"><input class="input sm" :value="q.description" :placeholder="t('补充说明（可选）')" @change="upd(q.id, { description: val($event) || undefined })"></div></template>
          <FormField :q="cur === q.id ? { ...asQ(q), name: '', description: '' } : asQ(q)" :model-value="undefined" disabled />
          <div v-if="cur === q.id && before(q).length" class="when" @click.stop>
            <span class="dim">{{ t('何时显示') }}</span><select class="input sm" :value="q.when?.id ?? ''" :aria-label="t('何时显示')" @change="upd(q.id, { when: val($event) ? { id: val($event) } : undefined })"><option value="">{{ t('总是') }}</option><option v-for="x in before(q)" :key="x.id" :value="x.id">{{ choices(x.id).length ? t('「{name}」选了…', { name: nameOf(x) }) : t('填了「{name}」', { name: nameOf(x) }) }}</option></select>
            <button v-for="o in q.when ? choices(q.when.id) : []" :key="o.id" class="chip" :class="{ on: q.when!.any?.includes(o.id) }" :aria-pressed="!!q.when!.any?.includes(o.id)" @click="flipAny(q, o.id)">{{ o.name }}</button>
          </div>
          <small v-else-if="q.when && live.some((x) => x.id === q.when!.id)" class="hint">{{ t('按「{name}」的回答显示', { name: nameOf(live.find((x) => x.id === q.when!.id)!) }) }}</small>
          <div v-if="cur === q.id" class="row acts"><button role="switch" :aria-checked="!!(q.required)" class="sw" @click.stop="upd(q.id, { required: !q.required || undefined })"><i class="switch" :class="{ on: q.required }" />{{ t('必填') }}</button><button role="switch" :aria-checked="!!(q.long)" v-if="db.d.props.get(q.id)!.type === 'text'" class="sw" @click.stop="upd(q.id, { long: !q.long || undefined })"><i class="switch" :class="{ on: q.long }" />{{ t('长回答') }}</button><span class="grow" /><button class="icon-btn sm" :aria-label="t('隐藏')" @click.stop="upd(q.id, { hidden: !q.hidden || undefined })"><component :is="q.hidden ? EyeOff : Eye" :size="15" /></button><button class="icon-btn sm" :aria-label="t('从表单移除')" @click.stop="save(qs.filter((x) => x.id !== q.id))"><X :size="15" /></button></div>
        </div>
        <button class="btn" style="justify-self: start" @click="add"><Plus :size="15" />{{ t('添加问题') }}</button>
        <div v-if="c.public" class="who">
          <button role="switch" :aria-checked="!!c.members_only" class="sw" @click="db.set({ members_only: c.members_only ? undefined : true })"><i class="switch" :class="{ on: c.members_only }" />{{ t('只有空间成员能填') }}</button>
          <button role="switch" :aria-checked="!!c.record_user" class="sw" @click="db.set({ record_user: c.record_user ? undefined : true })"><i class="switch" :class="{ on: c.record_user }" />{{ t('记录是谁填的') }}</button>
          <small class="dim">{{ t('打开后，登录成员提交的条目，创建者记为提交的人；没登录的人提交的，算在表单创建者名下') }}</small>
        </div>
        <div class="foot"><label class="field"><span class="label">{{ t('提交按钮') }}</span><input class="input sm" :value="c.submit_label" :placeholder="t('提交')" @change="db.set({ submit_label: val($event) || undefined })"></label><label class="field"><span class="label">{{ t('按钮颜色') }}</span><select class="input sm" :value="c.submit_color ?? ''" @change="db.set({ submit_color: val($event) || undefined })"><option value="">{{ t('默认') }}</option><option v-for="x in COLORS" :key="x" :value="x">{{ colorName(x) }}</option></select></label><label class="field"><span class="label">{{ t('提交后显示') }}</span><input class="input sm" :value="c.done_message" :placeholder="t('已收到，谢谢！')" @change="db.set({ done_message: val($event) || undefined })"></label></div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.fv { font: 14px/1.5 var(--font); padding: 6px 56px 80px; position: sticky; left: 0; width: 100cqi; } .fv.inline { padding: 6px 0; position: static; width: auto; }
.bar { display: flex; align-items: center; gap: 8px; max-width: 680px; margin: 0 auto 10px; } .pub { display: flex; align-items: center; gap: 8px; color: var(--fg-2); }
.sheet { max-width: 680px; margin: 0 auto; padding: 32px 36px; border-radius: var(--r-4); box-shadow: 0 0 0 1px var(--line), var(--shadow-1); display: grid; gap: 22px; }
h2, .tt { font-size: 26px; font-weight: 700; } .tt, .ds { width: 100%; border: 0; background: none; outline: none; resize: none; display: block; } .ds { white-space: pre-wrap; margin-top: -12px; color: var(--fg-2); }
.q { position: relative; padding: 14px 16px; margin: 0 -16px; border-radius: var(--r-3); display: grid; gap: 10px; cursor: pointer; } .q:hover { background: var(--bg-hover); } .cur { background: var(--bg-soft) !important; cursor: default; } .off { opacity: .5; } .over { box-shadow: 0 -2px 0 var(--accent); }
/* 禁用的控件会吞掉点击，让它落到题目上 */
.q :deep(:disabled) { pointer-events: none; }
.grip { position: absolute; left: -14px; top: 16px; color: var(--fg-4); cursor: grab; opacity: 0; } .q:hover .grip { opacity: 1; }
.acts { gap: 16px; } .sw { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--fg-2); }
.when { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; font-size: 13px; } .when .input { width: auto; max-width: 260px; } .chip { height: 26px; padding: 0 10px; border-radius: 13px; box-shadow: 0 0 0 1px var(--line-2); } .chip.on { background: var(--accent-soft); color: var(--accent-text); box-shadow: 0 0 0 1px var(--accent); }
.who { display: flex; flex-wrap: wrap; gap: 8px 20px; border-top: 1px solid var(--line); padding-top: 18px; } .who small { flex-basis: 100%; } .who + .foot { border-top: 0; padding-top: 0; }
.foot { display: grid; grid-template-columns: 1fr 1.6fr; gap: 14px; border-top: 1px solid var(--line); padding-top: 18px; }
@media (max-width: 760px) { .fv { padding-inline: 12px; } .sheet { padding: 22px 20px; } }
</style>
