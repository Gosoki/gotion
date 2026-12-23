<script setup lang="ts">
/** 合并重复条目：选中的几条合成一条；没有选就把整张表里同名的找出来，一组一组处理。 */
import { Link2, Undo2, X } from '@lucide/vue'
import { computed, reactive, ref, watch } from 'vue'
import { propLabelOf } from '@/lib/activity'
import { formatDay } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { backlinksOf } from '@/store/backlinks'
import { openPage } from '@/store/nav'
import { dbRows, dbState, listed, liveProps, rec } from '@/store/records'
import { commit } from '@/store/tx'
import { loadDatabase, pageTitle } from '@/store/workspace'
import type { Page, Prop } from '@/types'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'
import { plain } from './links'
import { twins } from './twins'
import { READONLY } from './values'

const p = defineProps<{ db: string; ids?: string[] }>(), emit = defineEmits<{ close: [] }>()
const d = dbState(p.db), SHOWN = 100
void loadDatabase(p.db)
const props = computed(() => liveProps(d).filter((x) => !READONLY.has(x.type) && x.type !== 'title'))
const filled = (r: Page) => props.value.filter((x) => { const v = r.props?.[x.id]; return v !== undefined && v !== false })
/** 选中的一组固定不变；自动找的随数据更新，处理完就消失 */
const groups = computed(() => (p.ids ? [p.ids.map((i) => rec.get(i)!).filter((r) => r && listed(r))].filter((g) => g.length > 1) : [...twins(dbRows(d)).values()]))
const keyOf = (g: Page[]) => g.map((r) => r.id).sort()[0]!
const keep = reactive<Record<string, string>>({}), out = reactive(new Set<string>()), busy = ref(false)
/** 默认留信息最多、被链接最多的，一样多就留最早的 */
const best = (g: Page[]) => [...g].sort((a, b) => filled(b).length + backlinksOf(b).length - filled(a).length - backlinksOf(a).length || a.created_at - b.created_at)[0]!.id
const kept = (g: Page[]) => { const id = keep[keyOf(g)]; return id && g.some((r) => r.id === id) ? id : best(g) }
const others = (g: Page[]) => g.filter((r) => r.id !== kept(g) && !out.has(r.id))
const pickKeep = (g: Page[], r: Page) => { keep[keyOf(g)] = r.id; out.delete(r.id) }
const ONE = new Set(['number', 'select', 'status', 'date', 'url', 'email', 'phone', 'place'])
const single = (x: Prop) => ONE.has(x.type) || x.config.limit === 1
/** 两边都填了、又只能留一个的列 */
const clash = (g: Page[]) => { const k = rec.get(kept(g)), l = others(g); return props.value.filter((x) => single(x) && k?.props?.[x.id] !== undefined && l.some((r) => r.props?.[x.id] !== undefined && JSON.stringify(r.props[x.id]) !== JSON.stringify(k.props![x.id]))).map((x) => x.name) }
const about = (r: Page) => filled(r).slice(0, 4).map((x) => (x.type === 'checkbox' ? x.name : plain(propLabelOf(x, r.props![x.id])))).filter(Boolean).join(' · ')
async function merge(g: Page[]) {
  const id = kept(g), from = others(g).map((r) => r.id)
  busy.value = true
  const ok = await commit({ op: 'page.merge', id, from }, { label: t('合并 {n} 条', { n: from.length + 1 }) })
  busy.value = false
  if (ok && p.ids) emit('close')
}
const loading = computed(() => d.state.status !== 'ready')
watch(groups, (g) => { if (p.ids && !g.length) emit('close') })
</script>

<template>
  <Dialog :title="ids ? t('合并成一条') : t('重复的条目')" :width="620" @close="emit('close')">
    <div class="b scroll">
      <p class="hint">{{ t('选中要保留的那条。另一条的内容会并进来，链接到它的地方也会自动改过来，它自己放进回收站。整个合并可以撤销。') }}</p>
      <div v-if="loading" class="skeleton" style="height: 60px" />
      <p v-else-if="!groups.length" class="none">{{ t('没有同名的条目') }}</p>
      <section v-for="g in groups.slice(0, SHOWN)" :key="keyOf(g)" class="g">
        <div role="radiogroup" :aria-label="pageTitle(g[0])">
          <div v-for="r in g" :key="r.id" class="r" :class="{ on: r.id === kept(g), out: out.has(r.id) }">
            <button class="m" role="radio" :aria-checked="r.id === kept(g)" @click="pickKeep(g, r)"><i class="dot" /><PageIcon :icon="r.icon" kind="page" :size="17" /><span class="w"><b class="ellipsis">{{ pageTitle(r) }}</b><small class="ellipsis">{{ about(r) || t('没有填别的') }}</small></span><span class="side"><em v-if="r.id === kept(g)">{{ t('保留') }}</em><span v-else-if="out.has(r.id)">{{ t('单独留着') }}</span><small>{{ formatDay(new Date(r.created_at)) }}<template v-if="backlinksOf(r).length"><Link2 :size="12" />{{ backlinksOf(r).length }}</template></small></span></button>
            <button v-if="g.length > 2 && r.id !== kept(g)" class="icon-btn sm" :aria-label="out.has(r.id) ? t('一起合并') : t('不合并这条')" :title="out.has(r.id) ? t('一起合并') : t('不合并这条')" @click="out.has(r.id) ? out.delete(r.id) : out.add(r.id)"><Undo2 v-if="out.has(r.id)" :size="15" /><X v-else :size="15" /></button>
          </div>
        </div>
        <footer><span class="cl"><template v-if="clash(g).length">{{ t('两边都填了，以保留的那条为准：{names}', { names: clash(g).join('、') }) }}</template></span><button class="btn ghost" @click="openPage(kept(g), 'side'); emit('close')">{{ t('打开看看') }}</button><button class="btn primary" :disabled="busy || !others(g).length" @click="merge(g)">{{ t('合并 {n} 条', { n: others(g).length + 1 }) }}</button></footer>
      </section>
      <p v-if="groups.length > SHOWN" class="none">{{ t('还有 {n} 组，处理完上面的会接着出现', { n: groups.length - SHOWN }) }}</p>
    </div>
  </Dialog>
</template>

<style scoped>
.b { padding: 0 22px 20px; max-height: 72vh; }
.hint { padding-bottom: 12px; line-height: 1.6; }
.none { padding: 22px 0; text-align: center; color: var(--fg-3); }
.g { border: 1px solid var(--line); border-radius: var(--r-3); margin-bottom: 12px; padding: 6px; }
.r { display: flex; align-items: center; gap: 4px; border-radius: var(--r-2); }
.r:hover { background: var(--bg-hover); }
.r.on { background: var(--accent-soft); }
.r.out .w, .r.out .dot { opacity: .45; }
.m { display: flex; align-items: center; gap: 10px; flex: 1; min-width: 0; padding: 8px 10px; text-align: left; }
.dot { flex: none; width: 16px; height: 16px; border-radius: 50%; border: 1.5px solid var(--fg-4); }
.on .dot { border: 5px solid var(--accent); }
.w { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.w b { font-weight: 600; }
small { font-size: 13px; color: var(--fg-3); }
.side { flex: none; display: flex; flex-direction: column; align-items: flex-end; font-size: 13px; color: var(--fg-3); }
.side em { font-style: normal; font-weight: 600; color: var(--accent-text); }
.side small { display: flex; align-items: center; gap: 4px; }
footer { display: flex; align-items: center; gap: 6px; padding: 8px 4px 2px 10px; }
.cl { flex: 1; min-width: 0; font-size: 13px; color: var(--fg-3); }
@media (max-width: 760px) { .b { padding-inline: 14px; } footer { flex-wrap: wrap; } .cl:not(:empty) { flex-basis: 100%; } }
</style>
