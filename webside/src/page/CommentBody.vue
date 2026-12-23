<script setup lang="ts">
import { Paperclip } from '@lucide/vue'
import { lightbox } from '@/editor/lightbox'
import { hoverCard } from '@/editor/hovercard'
import { emojiName } from '@/store/emojis'
import { member, ws } from '@/store/records'
import { clickMode, openPage } from '@/store/nav'
import { panels } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import type { CommentSeg } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'

const p = defineProps<{ body: CommentSeg[] }>()
const parts = (s: string) => s.split(/(https?:\/\/[^\s，。、）)]+)/g)
/** 奇数项是自定义表情的图片地址；写了 :名字: 但没有这个表情，就当普通文字 */
function words(s: string): string[] {
  const out = ['']
  for (const x of s.split(/(:[^\s:]{1,50}:)/)) { const e = x.length > 2 && x[0] === ':' && ws.emojis.find((o) => `:${o.name}:` === x); if (e) out.push(e.url, ''); else out[out.length - 1] += x }
  return out
}
const imgs = () => p.body.filter((s) => s.t === 'file' && s.mime?.startsWith('image/')).map((s) => ({ src: s.url!, name: s.name ?? '' }))
</script>

<template>
  <div class="cb"><template v-for="(s, i) in body" :key="i">
    <template v-if="s.t === 'text'"><template v-for="(x, j) in parts(s.v ?? '')" :key="j"><a v-if="j % 2" :href="x" target="_blank" rel="noopener">{{ x }}</a><template v-for="(y, k) in words(x)" v-else :key="k"><img v-if="k % 2" class="ce" :src="y" :alt="emojiName(y)" :title="emojiName(y)"><template v-else>{{ y }}</template></template></template></template>
    <b v-else-if="s.t === 'user'" role="button" style="cursor: pointer" @click.stop="panels.person = { id: s.id!, at: $event.currentTarget as Element }">@{{ member(s.id)?.name ?? s.v }}</b>
    <button v-else-if="s.t === 'page'" class="pg" @click="openPage(s.id!, clickMode($event))" @pointerenter="hoverCard(s.id!, $event)" @pointerleave="hoverCard('')"><PageIcon :icon="page(s.id)?.icon" :kind="page(s.id)?.kind" :size="14" />{{ page(s.id) ? pageTitle(page(s.id)) : s.v }}</button>
    <button v-else-if="s.mime?.startsWith('image/')" class="im" @click="lightbox = { src: s.url!, name: s.name ?? '', list: imgs() }"><img :src="s.url + '?w=480'" :alt="s.name" loading="lazy"></button>
    <a v-else class="fl" :href="s.url + '?download=1'"><Paperclip :size="13" />{{ s.name }}</a>
  </template></div>
</template>

<style scoped>
.cb { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.55; }
a { color: var(--accent-text); text-decoration: underline; text-underline-offset: 2px; }
b { color: var(--accent-text); font-weight: 550; }
.ce { height: 1.35em; vertical-align: -.3em; }
.pg { display: inline-flex; align-items: center; gap: 4px; vertical-align: -2px; border-bottom: 1px solid var(--line-2); font-weight: 500; }
.im { display: block; margin-top: 6px; } .im img { max-width: 100%; max-height: 200px; border-radius: var(--r-2); display: block; }
.fl { display: flex; align-items: center; gap: 6px; margin-top: 6px; padding: 6px 10px; border-radius: var(--r-2); background: var(--bg-soft); color: var(--fg); text-decoration: none; width: fit-content; max-width: 100%; }
</style>
