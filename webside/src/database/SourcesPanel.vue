<script setup lang="ts">
/** 视图设置里的「合并别的表」：加一张、去掉一张、看哪一列对上了哪一列。 */
import { ChevronDown, Plus, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { dbs, dbState, liveProps, rec } from '@/store/records'
import { canMap, extraCols, fits, pairOf, savedSources, sourcesOf, type Source } from '@/store/sources'
import { commit } from '@/store/tx'
import { openMenu, toastError } from '@/store/ui'
import { can, page, pageTitle } from '@/store/workspace'
import type { Prop } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'
import { colOps } from './addCols'
import { addSource, allTables } from './collect'
import { useDb } from './ctx'

const db = useDb(), open = ref('')
const list = computed(() => sourcesOf(db.id)), mine = computed(() => liveProps(dbState(db.id)).filter(canMap))
const save = (l: Source[], label = t('合并别的表')) => void commit({ op: 'page.update', id: db.id, set: { settings: { sources: l.length ? l : null, ...(l.some((s) => s.db === db.page.value?.settings?.new_in) ? {} : { new_in: null }) } } }, { label })
const rest = computed(() => allTables().filter((p) => p.id !== db.id && !list.value.some((s) => s.db === p.id)))
const add = (e: MouseEvent) => openMenu(e, () => rest.value.map((p) => ({ emoji: p.icon ?? '🗃️', label: pageTitle(p), run: () => { addSource(db.id, p.id).then(() => { open.value = p.id }).catch(toastError) } })), { search: true, width: 280 })
const theirs = (s: Source, p: Prop) => (dbs.get(s.db) ? liveProps(dbs.get(s.db)!) : []).filter((x) => fits(p, x))
const now = (s: Source, p: Prop) => pairOf(db.id, s.db).cols.get(p.id)?.id ?? ''
const link = (s: Source, p: Prop, id: string) => save(savedSources(db.id).map((x) => (x.db === s.db ? { ...x, map: { ...x.map, [p.id]: id } } : x)), t('对应列'))
const bring = (s: Source) => void commit(colOps(db.id, extraCols(db.id, s.db)), { label: t('新建属性') })
const count = (id: string) => dbState(id).rows.size
const newIn = computed(() => db.page.value?.settings?.new_in ?? '')
</script>

<template>
  <p class="hint">{{ t('把别的表里的条目也放到这里看，一起筛选、排序、分组。条目仍在原来的表里，在这里改就是改那边。') }}</p>
  <section v-for="s in list" :key="s.db" class="src" :class="{ open: open === s.db }">
    <div class="hd">
      <button class="nm" :aria-expanded="open === s.db" @click="open = open === s.db ? '' : s.db"><PageIcon :icon="page(s.db)?.icon" kind="database" :size="17" /><span class="ellipsis">{{ page(s.db) ? pageTitle(page(s.db)) : t('看不到的表') }}</span><em>{{ dbState(s.db).state.status === 'error' ? t('没有权限') : t('{n} 条', { n: count(s.db) }) }}</em><ChevronDown :size="14" class="ar" /></button>
      <button class="icon-btn sm" :aria-label="t('不再合并「{name}」', { name: pageTitle(rec.get(s.db)) })" @click="save(savedSources(db.id).filter((x) => x.db !== s.db))"><X :size="15" /></button>
    </div>
    <div v-if="open === s.db" class="map">
      <label v-for="p in mine" :key="p.id"><span class="ellipsis">{{ p.name }}</span><select class="input sm" :value="now(s, p)" :aria-label="t('「{name}」对应的列', { name: p.name })" @change="link(s, p, ($event.target as HTMLSelectElement).value)"><option value="">{{ t('没有对应的列') }}</option><option v-for="x in theirs(s, p)" :key="x.id" :value="x.id">{{ x.name }}</option></select></label>
      <button v-if="extraCols(db.id, s.db).length" class="btn sm" @click="bring(s)"><Plus :size="14" />{{ t('把那边多出来的 {n} 列也加过来', { n: extraCols(db.id, s.db).length }) }}</button>
    </div>
  </section>
  <button class="add" @click="add"><Plus :size="16" />{{ t('并入一张表') }}</button>
  <label v-if="list.length" class="into"><span>{{ t('新条目放进') }}</span><select class="input sm" :value="newIn" @change="commit({ op: 'page.update', id: db.id, set: { settings: { new_in: ($event.target as HTMLSelectElement).value || null } } }, { label: t('更改数据库设置') })"><option value="">{{ t('这张表') }}</option><option v-for="s in list.filter((x) => can(x.db, 'content'))" :key="s.db" :value="s.db">{{ pageTitle(page(s.db)) }}</option></select></label>
</template>

<style scoped>
.hint { margin: 0; padding: 0 8px 10px; color: var(--fg-2); line-height: 1.55; }
.src { border-radius: var(--r-2); } .src.open { box-shadow: 0 0 0 1px var(--line); margin-bottom: 6px; }
.hd { display: flex; align-items: center; padding-right: 4px; border-radius: var(--r-2); } .hd:hover { background: var(--bg-hover); }
.nm { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; min-height: 34px; padding: 0 6px 0 8px; } .nm > .ellipsis { flex: 1; text-align: left; font-weight: 500; } .nm em { font-style: normal; color: var(--fg-3); white-space: nowrap; } .ar { color: var(--fg-3); transition: rotate .15s; } .open .ar { rotate: 180deg; }
.map { display: grid; gap: 6px; padding: 6px 8px 10px; } .map label, .into { display: flex; align-items: center; gap: 8px; } .map label > span { flex: 1; min-width: 0; color: var(--fg-2); } .map select, .into select { width: 150px; flex: none; } .map .btn { display: flex; align-items: center; justify-content: center; gap: 5px; margin-top: 4px; }
.add { display: flex; align-items: center; gap: 9px; width: 100%; min-height: 34px; padding: 0 8px; border-radius: var(--r-2); color: var(--fg-2); } .add:hover { background: var(--bg-hover); }
.into { min-height: 40px; margin-top: 6px; padding: 6px 8px 0; border-top: 1px solid var(--line); } .into span { flex: 1; }
@media (max-width: 760px) { .nm, .add { min-height: 42px; } }
</style>
