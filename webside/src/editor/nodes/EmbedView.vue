<script setup lang="ts">
/** 网页嵌入与书签卡片。 */
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { AppWindow, Bookmark, ExternalLink, RefreshCw } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { embedUrl, isUrl } from '@/lib/links'
import { justInserted } from '../slash'

const p = defineProps(nodeViewProps)
// 正文可能由别人或粘贴的网页写入：只认 http(s)，javascript: 之类当作没填
const a = computed(() => ({ ...p.node.attrs, url: isUrl(p.node.attrs.url ?? '') ? p.node.attrs.url : '' }) as Record<string, any>), embed = computed(() => p.node.type.name === 'embed'), typed = ref(''), input = ref<HTMLInputElement | null>(null), busy = ref(false), h = ref<number | null>(null)
const src = computed(() => (a.value.url ? embedUrl(a.value.url) ?? a.value.url : ''))
const host = computed(() => { try { return new URL(a.value.url).hostname.replace(/^www\./, '') } catch { return a.value.url } })
onMounted(() => { if (justInserted.delete(a.value.id)) setTimeout(() => input.value?.focus(), 30) })
function save() { const u = typed.value.trim(); if (!u) return; p.updateAttributes({ url: isUrl(u) ? u : `https://${u}` }) }
async function unfurl() {
  if (embed.value || !a.value.url || a.value.title || busy.value || !p.editor.isEditable) return
  busy.value = true
  try { const r = await get(`/unfurl?url=${encodeURIComponent(a.value.url)}`); p.updateAttributes({ title: r.title || host.value, description: r.description || null, image: r.image || null, icon: r.icon || null }) } catch { p.updateAttributes({ title: host.value }) } finally { busy.value = false }
}
watch(() => a.value.url, unfurl, { immediate: true })
function resize(e: PointerEvent) {
  const y0 = e.clientY, h0 = a.value.height ?? 420
  const move = (m: PointerEvent) => { h.value = Math.max(120, h0 + m.clientY - y0) }
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); if (h.value) p.updateAttributes({ height: Math.round(h.value) }); h.value = null }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up)
}
</script>

<template>
  <NodeViewWrapper class="media embed" :class="{ sel: selected }" :data-id="a.id" contenteditable="false">
    <form v-if="!a.url" class="fbox off" @submit.prevent="save"><component :is="embed ? AppWindow : Bookmark" :size="19" :stroke-width="1.7" /><input ref="input" v-model="typed" class="input sm" :disabled="!editor.isEditable" :placeholder="embed ? t('粘贴 YouTube、哔哩哔哩、Figma、地图等链接') : t('粘贴网页链接')" @keydown.stop><button class="btn sm">{{ t('确定') }}</button></form>
    <template v-else-if="embed">
      <!-- 内嵌网页关在沙箱里：不能操作本页，也不能顶替跳转 -->
      <iframe :src="src" :style="{ height: (h ?? a.height ?? 420) + 'px', pointerEvents: h ? 'none' : undefined }" sandbox="allow-scripts allow-same-origin allow-popups allow-forms allow-presentation" allow="fullscreen; clipboard-write; encrypted-media; picture-in-picture" allowfullscreen loading="lazy" referrerpolicy="strict-origin-when-cross-origin" />
      <a class="ext" :href="a.url" target="_blank" rel="noopener" data-own-link><ExternalLink :size="13" />{{ host }}</a><span v-if="editor.isEditable" class="rh" @pointerdown.prevent.stop="resize" />
    </template>
    <a v-else class="bm" :href="a.url" target="_blank" rel="noopener nofollow" data-own-link>
      <span class="bm-t"><b class="ellipsis">{{ a.title ?? host }}</b><span v-if="a.description" class="bm-d">{{ a.description }}</span><span class="bm-u"><img v-if="a.icon" :src="a.icon" alt="" loading="lazy" @error="($event.target as HTMLElement).remove()"><RefreshCw v-else-if="busy" :size="12" /><span class="ellipsis">{{ a.url }}</span></span></span>
      <img v-if="a.image" class="bm-i" :src="a.image" alt="" loading="lazy" referrerpolicy="no-referrer" @error="($event.target as HTMLElement).remove()">
    </a>
  </NodeViewWrapper>
</template>
