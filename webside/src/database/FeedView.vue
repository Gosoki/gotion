<script setup lang="ts">
/** 动态：像信息流一样依次阅读每个条目的正文。 */
import { MessageSquareText, MoreHorizontal } from '@lucide/vue'
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from 'vue'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { coverStyle } from '@/page/covers'
import { thumb } from '@/store/files'
import { member } from '@/store/records'
import { openMenu } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import Cell from './Cell.vue'
import { useDb } from './ctx'
import { safeValue } from './engine'
import { isEmpty } from './formula/run'
import { rowMenu } from './rowMenu'
import { setValue } from './values'

const Editor = defineAsyncComponent(() => import('@/editor/Editor.vue'))
defineProps<{ comments: Record<string, number> }>()
const db = useDb(), limit = ref(10), end = ref<HTMLElement | null>(null), seen = ref(new Set<string>()), wide = ref(new Set<string>()), tall = ref(new Set<string>())
/** 没有手动排序时最新的在最上面 */
const rows = computed(() => (db.config.value.sorts?.length ? db.rows.value : [...db.rows.value].sort((a, b) => b.created_at - a.created_at)))
let io: IntersectionObserver, body: IntersectionObserver
onMounted(() => {
  io = new IntersectionObserver((l) => { if (l.some((x) => x.isIntersecting) && limit.value < rows.value.length) limit.value += 10 }, { rootMargin: '500px' })
  io.observe(end.value!)
  body = new IntersectionObserver((l) => { const n = new Set(seen.value); for (const x of l) if (x.isIntersecting) n.add((x.target as HTMLElement).dataset.id!); if (n.size !== seen.value.size) seen.value = n }, { rootMargin: '300px' })
})
onBeforeUnmount(() => { io.disconnect(); body.disconnect(); sizes.disconnect() })
/** 正文超过一屏才需要「展开全文」 */
const sizes = new ResizeObserver((l) => { for (const x of l) { const id = (x.target as HTMLElement).dataset.b!; if (x.contentRect.height > 300) tall.value.add(id); else tall.value.delete(id) } })
const measure = (el: any) => { if (el) sizes.observe(el) }
const watchEl = (el: Element | null) => { if (el) body?.observe(el) }
const shown = computed(() => db.shown.value.filter((p) => p.type !== 'title'))
defineExpose({ insertRow: () => db.create({ open: true }) })
</script>

<template>
  <div class="fd" :class="{ inline: !db.full }">
    <article v-for="r in rows.slice(0, limit)" :key="r.id" :ref="(el: any) => watchEl(el)" :data-id="r.id">
      <header><Avatar :user="member(r.created_by)" :size="30" /><div class="grow"><b>{{ member(r.created_by)?.name ?? t('已离开的成员') }}</b><small>{{ ago(r.created_at) }}</small></div><button class="icon-btn" :aria-label="t('更多')" @click="openMenu($event, () => rowMenu(db, r), { width: 236 })"><MoreHorizontal :size="17" /></button></header>
      <div v-if="r.cover" class="cv" :style="coverStyle(/^[gp]:/.test(r.cover) ? r.cover : thumb(r.cover, 760), r.settings?.cover_pos)" />
      <h3 @click="db.open(r.id, $event)"><PageIcon v-if="r.icon" :icon="r.icon" :size="22" />{{ pageTitle(r) }}</h3>
      <div v-if="shown.some((p) => !isEmpty(safeValue(r, p)))" class="ps"><template v-for="p in shown" :key="p.id"><Cell v-if="!isEmpty(safeValue(r, p))" :row="r" :prop="p" links :writable="db.writable.value" @toggle="setValue(r.id, p, !r.props?.[p.id])" /></template></div>
      <div v-if="seen.has(r.id)" class="bd" :class="{ wide: wide.has(r.id), tall: tall.has(r.id) }"><div :ref="measure" :data-b="r.id"><Editor :id="r.id" :page-id="r.id" nested :editable="false" placeholder="" /></div></div>
      <footer><button v-if="tall.has(r.id)" class="btn sm ghost" @click="wide.has(r.id) ? wide.delete(r.id) : wide.add(r.id)">{{ wide.has(r.id) ? t('收起') : t('展开全文') }}</button><button class="btn sm ghost" @click="db.open(r.id, $event)"><MessageSquareText :size="14" />{{ comments[r.id] ? t('{n} 条评论', { n: comments[r.id]! }) : t('评论') }}</button></footer>
    </article>
    <div v-if="!rows.length" class="empty"><span>{{ t('还没有内容，新建第一篇吧') }}</span></div>
    <div ref="end" />
  </div>
</template>

<style scoped>
.fd { font: 14px/1.5 var(--font); padding: 10px 20px 60px; position: sticky; left: 0; width: 100cqi; display: grid; justify-items: center; gap: 18px; } .fd.inline { position: static; width: auto; padding: 8px 0; }
article { width: 100%; max-width: 660px; min-width: 0; border-radius: var(--r-4); box-shadow: 0 0 0 1px var(--line), var(--shadow-1); padding: 18px 24px 10px; }
header { display: flex; align-items: center; gap: 11px; margin-bottom: 12px; } header b { display: block; font-weight: 600; line-height: 1.3; } header small { color: var(--fg-3); }
.cv { height: 180px; border-radius: var(--r-3); margin-bottom: 14px; }
h3 { font-size: 21px; font-weight: 650; line-height: 1.35; cursor: pointer; display: flex; gap: 8px; align-items: center; } h3:hover { color: var(--accent-text); }
.ps { display: flex; flex-wrap: wrap; gap: 6px 12px; padding: 8px 0 2px; } .ps :deep(.c) { width: auto; }
.bd { font-size: 15px; } .bd.tall:not(.wide) { max-height: 300px; overflow: hidden; mask-image: linear-gradient(#000 78%, transparent); pointer-events: none; }
footer { display: flex; gap: 6px; margin: 6px -8px 0; border-top: 1px solid var(--line); padding-top: 8px; }
@media (max-width: 760px) { .fd { padding-inline: 10px; } article { padding: 14px 16px 8px; } }
</style>
