<script setup lang="ts">
/** 公开页面：发布的网站（/s/网址）与「知道链接的任何人」（/v/页面）。只读快照，不需要登录。 */
import { ChevronDown, Copy, FileQuestion, Moon, Sun } from '@lucide/vue'
import { computed, defineAsyncComponent, onUnmounted, provide, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get, post } from '@/lib/api'
import { formatDay } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { coverStyle } from '@/page/covers'
import { thumb } from '@/store/files'
import { publicView, type OpenMode } from '@/store/nav'
import { putPage, rec } from '@/store/records'
import { session } from '@/store/session'
import { dark, openMenu, prefs, toastError } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'

const Editor = defineAsyncComponent(() => import('@/editor/Editor.vue')), DatabaseView = defineAsyncComponent(() => import('@/database/DatabaseView.vue')), RowProps = defineAsyncComponent(() => import('@/database/RowProps.vue'))
const p = defineProps<{ slug?: string; sub?: string }>()
const route = useRoute(), router = useRouter()
publicView.value = { url: (id) => (p.slug ? `/s/${p.slug}/${id}` : `/v/${id}`) }
onUnmounted(() => { publicView.value = null })
const id = ref(''), root = ref(''), canCopy = ref(false), trail = ref<{ id: string; title: string; icon?: string }[]>([]), kids = ref<Page[]>([]), state = shallowRef<Uint8Array | null>(null), missing = ref(false), scroller = ref<HTMLElement | null>(null)
provide('openMode', computed<OpenMode>(() => 'full')); provide('scroller', scroller)
const page = computed(() => rec.get(id.value))
watch(() => [p.slug, p.sub], async () => {
  state.value = null; missing.value = false
  try {
    if (p.slug && !root.value) { const r = await get(`/public/${p.slug}`, { quiet401: true }); root.value = r.page_id; canCopy.value = r.allow_duplicate }
    const target = p.sub || root.value, d = await get(`/pages/${target}`, { quiet401: true })
    putPage(d.page)
    ;(d.children ?? []).forEach(putPage)
    if (d.database?.page) putPage(d.database.page)
    if (d.page.kind === 'page') state.value = await get<Uint8Array>(`/docs/${target}`, { raw: true })
    kids.value = d.children ?? []; id.value = target; trail.value = d.ancestors
    document.title = pageTitle(d.page)
    scroller.value?.scrollTo(0, 0)
  } catch {
    if (!p.slug && !session.user) void router.replace({ path: '/login', query: { next: String(route.query.next ?? `/p/${p.sub}`) } })
    else missing.value = true
  }
}, { immediate: true })
async function copy(ws: string) { try { const r = await post(`/pages/${root.value}/copy-to`, { workspace_id: ws }); localStorage.setItem('gotion:last-ws', ws); location.href = `/p/${r.id}` } catch (e) { toastError(e) } }
function duplicate(e: Event) {
  if (!session.user) { void router.push({ path: '/login', query: { next: route.fullPath } }); return }
  if (session.workspaces.length === 1) void copy(session.workspaces[0]!.id)
  else openMenu(e, session.workspaces.map((w) => ({ emoji: w.icon ?? '🗂️', label: w.name, run: () => copy(w.id) })))
}
const s = computed(() => page.value?.settings ?? {})
</script>

<template>
  <div class="pb">
    <header><nav class="grow"><template v-for="c in trail" :key="c.id"><RouterLink :to="c.id === root && slug ? `/s/${slug}` : slug ? `/s/${slug}/${c.id}` : `/v/${c.id}`"><PageIcon v-if="c.icon" :icon="c.icon" :size="16" /><span class="ellipsis">{{ c.title || t('无标题') }}</span></RouterLink><i>/</i></template><span v-if="page" class="cur"><PageIcon v-if="page.icon" :icon="page.icon" :size="16" /><span class="ellipsis">{{ pageTitle(page) }}</span></span></nav>
      <button class="icon-btn" :aria-label="t('切换深浅色')" @click="prefs.theme = dark ? 'light' : 'dark'"><component :is="dark ? Sun : Moon" :size="16" /></button>
      <button v-if="canCopy" class="btn sm" @click="duplicate"><Copy :size="14" />{{ t('复制到我的工作区') }}<ChevronDown v-if="session.workspaces.length > 1" :size="13" /></button>
      <RouterLink class="btn sm primary" to="/">{{ session.user ? t('打开 Gotion') : t('登录') }}</RouterLink></header>
    <div v-if="missing" class="empty" style="flex: 1"><FileQuestion :size="40" :stroke-width="1.4" /><b>{{ t('这个页面不存在，或已停止公开') }}</b></div>
    <div v-else ref="scroller" class="page scroll">
      <template v-if="page">
        <div v-if="page.cover" class="cover" :style="coverStyle(/^[gp]:/.test(page.cover) ? page.cover : thumb(page.cover, 1600), s.cover_pos)" />
        <main class="wrap" :class="{ wide: s.full_width || page.kind === 'database', serif: s.font === 'serif', mono: s.font === 'mono', small: s.small, db: page.kind === 'database' }">
          <div class="hd" :class="{ lift: page.cover && page.icon }"><PageIcon v-if="page.icon" :icon="page.icon" :size="70" /><h1>{{ pageTitle(page) }}</h1><RowProps v-if="page.db_id" :id="id" :key="id" :editable="false" /></div>
          <DatabaseView v-if="page.kind === 'database'" :id="id" :key="id" full :editable="false" />
          <Editor v-else-if="state" :id="id" :key="id" :state="state" :editable="false" nested placeholder="" />
          <footer>{{ t('最后更新于 {date}', { date: formatDay(new Date(page.updated_at)) }) }}</footer>
        </main>
      </template>
      <div v-else class="wrap" style="padding-top: 120px"><div v-for="w in [50, 92, 85, 60]" :key="w" class="skeleton" :style="{ width: w + '%', height: '18px', marginBottom: '14px' }" /></div>
    </div>
  </div>
</template>

<style scoped>
.pb { height: 100dvh; display: flex; flex-direction: column; } header { display: flex; align-items: center; gap: 8px; height: 48px; padding: 0 16px; flex: none; } nav { display: flex; align-items: center; gap: 2px; overflow: hidden; } nav a, .cur { display: flex; align-items: center; gap: 6px; padding: 3px 6px; border-radius: var(--r-1); color: var(--fg-2); max-width: 240px; } nav a:hover { background: var(--bg-hover); } nav i { color: var(--fg-4); font-style: normal; } .cur { color: var(--fg); }
.page { flex: 1; min-height: 0; container-type: inline-size; } .cover { height: clamp(150px, 28vh, 300px); } .wrap { max-width: 860px; margin: 0 auto; padding: 0 70px 80px; font-size: 16px; } .wide { max-width: none; } .serif { font-family: var(--serif); } .mono { font-family: var(--mono); font-size: 15px; } .small { font-size: 14px; }
.db { padding: 0 0 60px; width: max-content; min-width: 100%; } .hd { padding: 50px 0 14px; } .db .hd { position: sticky; left: 0; width: 100cqi; padding-inline: 56px; } .lift { padding-top: 0; margin-top: -40px; position: relative; } h1 { font-size: 40px; line-height: 1.2; letter-spacing: -.022em; margin-top: 8px; overflow-wrap: anywhere; } footer { margin-top: 60px; color: var(--fg-3); font: 13px var(--font); } .db footer { padding: 0 56px; }
@media (max-width: 760px) { .wrap { padding-inline: 20px; } .db { padding-inline: 0; } .db .hd, .db footer { padding-inline: 14px; } h1 { font-size: 30px; } nav a, nav i { display: none; } }
</style>
