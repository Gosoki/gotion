<script setup lang="ts">
import { LayoutTemplate, MoreHorizontal, PencilLine, Search, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { newId, posBetween } from '@/lib/ids'
import { TEMPLATES, type Template } from '@/lib/templates'
import { fuzzy } from '@/lib/util'
import { closePeek, currentPageId, openPage, peek } from '@/store/nav'
import { kids, rec, treeIds } from '@/store/records'
import { commit } from '@/store/tx'
import { openMenu } from '@/store/ui'
import { can, pageTitle, placeKey, trashPages } from '@/store/workspace'
import type { Op, Page } from '@/types'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'

const p = defineProps<{ place: { parent_id?: string; teamspace_id?: string; replace?: string } }>()
const emit = defineEmits<{ close: [] }>()
const q = ref(''), group = ref(''), all = TEMPLATES()
const mine = computed(() => [...treeIds].map((i) => rec.get(i)).filter((x): x is Page => !!x?.is_template && !x.trashed_at && !(x.parent_id && rec.get(x.parent_id)?.is_template)).sort((a, b) => b.updated_at - a.updated_at))
const groups = computed(() => [...new Set(all.map((x) => x.group))])
const shown = computed(() => (group.value === 'mine' ? [] : all.filter((x) => (!group.value || x.group === group.value) && (!q.value || fuzzy(q.value, x.name) > 0 || fuzzy(q.value, x.desc) > 20)))), own = computed(() => (group.value && group.value !== 'mine' ? [] : mine.value.filter((x) => !q.value || fuzzy(q.value, x.title) > 0)))
/** 从空白页打开模板库时，用模板顶替那张空白页 */
function place(): Record<string, unknown> {
  const r = p.place.replace ? rec.get(p.place.replace) : undefined
  if (r) return { parent_id: r.parent_id, teamspace_id: r.teamspace_id, position: r.position }
  const at = { parent_id: p.place.parent_id, teamspace_id: p.place.teamspace_id }
  return { ...at, position: posBetween(kids(placeKey(at)).at(-1)?.position, null) }
}
function use(ops: Op[], id: string) {
  const old = p.place.replace
  void commit([...ops, ...(old ? [{ op: 'page.trash', id: old }] : [])], { label: t('从模板新建') })
  emit('close')
  if (peek.value && peek.value.id === old && currentPageId.value !== old) closePeek()
  openPage(id)
}
const pick = (x: Template) => { const b = x.build(place()); use(b.ops, b.id) }
function pickMine(x: Page) { const id = newId(), at = place(); use([{ op: 'page.duplicate', id: x.id, new_id: id, title: x.title }, { op: 'page.update', id, set: { is_template: false } }, { op: 'page.move', id, parent_id: at.parent_id ?? null, teamspace_id: at.teamspace_id ?? null, position: at.position }], id) }
const menu = (e: Event, x: Page) => openMenu(e, [{ icon: PencilLine, label: t('编辑模板'), run: () => { emit('close'); openPage(x.id) } }, { icon: Trash2, label: t('删除'), danger: true, disabled: !can(x.id, 'edit'), run: () => trashPages([x.id]) }])
</script>

<template>
  <Dialog bare :title="t('模板')" width="min(980px, 94vw)" height="min(680px, 88vh)" @close="emit('close')">
    <div class="tp">
      <nav><h2>{{ t('模板') }}</h2><button :class="{ on: !group }" @click="group = ''">{{ t('全部') }}</button><button v-for="g in groups" :key="g" :class="{ on: group === g }" @click="group = g">{{ g }}</button><button :class="{ on: group === 'mine' }" @click="group = 'mine'">{{ t('我的模板') }}<small>{{ mine.length || '' }}</small></button></nav>
      <div class="r">
        <label class="f"><Search :size="16" /><input v-model="q" autofocus :placeholder="t('搜索模板')"></label>
        <div class="g scroll">
          <div v-for="x in own" :key="x.id" class="card" role="button" tabindex="0" @click="pickMine(x)" @keydown.enter="pickMine(x)"><div class="th" style="background: var(--bg-soft)"><PageIcon :icon="x.icon" :kind="x.kind" :size="38" /></div><b>{{ pageTitle(x) }}<button class="icon-btn sm" :aria-label="t('更多')" @click.stop="menu($event, x)"><MoreHorizontal :size="15" /></button></b><p>{{ t('我的模板') }}</p></div>
          <button v-for="x in shown" :key="x.id" class="card" @click="pick(x)"><div class="th" :style="{ background: `var(--b-${x.tint})` }"><span class="sheet"><em>{{ x.icon }}</em><i :style="{ background: `var(--t-${x.tint})` }" /><i /><i style="width: 70%" /></span></div><b>{{ x.name }}</b><p>{{ x.desc }}</p></button>
          <div v-if="!own.length && !shown.length" class="empty" style="grid-column: 1 / -1; padding-top: 90px"><LayoutTemplate :size="34" :stroke-width="1.3" /><span>{{ group === 'mine' ? t('在任意页面的菜单里选「存为模板」，就会出现在这里。') : t('没有找到') }}</span></div>
        </div>
      </div>
    </div>
  </Dialog>
</template>

<style scoped>
.tp { display: flex; height: 100%; min-height: 0; } nav { width: 190px; flex: none; background: var(--bg-side); border-right: 1px solid var(--line); padding: 18px 10px; display: flex; flex-direction: column; gap: 1px; } h2 { font-size: 16px; padding: 0 10px 12px; } nav button { height: 32px; padding: 0 10px; border-radius: var(--r-2); color: var(--fg-2); font-weight: 500; display: flex; align-items: center; justify-content: space-between; } nav button:hover, nav .on { background: var(--bg-hover); } nav .on { color: var(--fg); } nav small { color: var(--fg-3); }
.r { flex: 1; min-width: 0; display: flex; flex-direction: column; } .f { display: flex; align-items: center; gap: 10px; height: 52px; padding: 0 20px; color: var(--fg-3); border-bottom: 1px solid var(--line); flex: none; } .f input { flex: 1; border: 0; background: none; font-size: 15px; color: var(--fg); min-width: 0; }
.g { flex: 1; min-height: 0; padding: 20px; display: grid; align-items: start; grid-template-columns: repeat(auto-fill, minmax(208px, 1fr)); gap: 20px 18px; align-content: start; } .card { display: block; min-width: 0; cursor: pointer; border-radius: var(--r-3); }
.th { height: 118px; border-radius: var(--r-3); display: grid; place-items: center; overflow: hidden; margin-bottom: 9px; transition: transform .16s var(--ease), box-shadow .16s; } .card:hover .th { transform: translateY(-2px); box-shadow: var(--shadow-2); } .sheet { width: 62%; height: 88px; margin-top: 40px; background: var(--bg-raise); border-radius: 7px 7px 0 0; box-shadow: var(--shadow-2); padding: 0 14px; display: grid; align-content: start; gap: 7px; } em { font-style: normal; font-size: 26px; line-height: 1; margin-top: -12px; } .sheet i { height: 6px; border-radius: 3px; background: var(--bg-active); }
b { font-weight: 600; display: flex; align-items: center; justify-content: space-between; } p { color: var(--fg-3); font-size: 12.5px; line-height: 1.5; }
@media (max-width: 760px) { .tp { flex-direction: column; } nav { width: auto; flex-direction: row; align-items: center; padding: 10px; overflow-x: auto; } h2 { padding: 0 8px; } nav button { white-space: nowrap; } .g { grid-template-columns: 1fr 1fr; padding: 14px; gap: 14px; } }
</style>
