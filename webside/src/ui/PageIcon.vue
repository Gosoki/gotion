<script setup lang="ts">
/** 图标三种形式：emoji 字符；"lucide:名称:颜色"；以 / 开头的图片地址。 */
import { Database, FileText } from '@lucide/vue'
import { computed } from 'vue'
import { loadLucide, lucide } from './lucide'

const p = withDefaults(defineProps<{ icon?: string | null; kind?: string; size?: number; empty?: boolean }>(), { size: 18 })
const parsed = computed(() => {
  const s = p.icon
  if (!s) return null
  if (s.startsWith('lucide:')) { const [, name, color] = s.split(':'); void loadLucide(); return { comp: lucide.value?.comps[name!] ?? FileText, color: color ? `var(--c-${color})` : undefined } }
  if (s.startsWith('/') || s.startsWith('http')) return { img: s.startsWith('/api/files/') ? `${s}?w=${p.size > 40 ? 320 : 128}` : s }
  return { emoji: s }
})
</script>

<template>
  <span class="pi" :style="{ width: size + 'px', height: size + 'px', fontSize: size * .86 + 'px' }">
    <img v-if="parsed?.img" :src="parsed.img" alt="" loading="lazy">
    <component :is="parsed.comp" v-else-if="parsed?.comp" :size="size" :stroke-width="size > 40 ? 1.6 : 1.9" :style="{ color: parsed.color }" />
    <span v-else-if="parsed?.emoji" class="em">{{ parsed.emoji }}</span>
    <component :is="kind === 'database' ? Database : FileText" v-else :size="size" :stroke-width="1.7" class="dimmer" />
  </span>
</template>

<style scoped>
.pi { display: inline-grid; place-items: center; flex: none; line-height: 1; overflow: hidden; }
img { width: 100%; height: 100%; object-fit: cover; border-radius: 3px; }
.em { font-family: "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif; }
</style>
