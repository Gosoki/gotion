<script setup lang="ts">
import { computed } from 'vue'
import { userColor } from '@/store/ydocs'

const p = withDefaults(defineProps<{ user?: { id: string; name: string; avatar?: string | null } | null; size?: number; ring?: boolean }>(), { size: 20 })
const initial = computed(() => [...(p.user?.name ?? '?').trim()][0]?.toUpperCase() ?? '?')
</script>

<template>
  <span class="av" :style="{ width: size + 'px', height: size + 'px', fontSize: size * .46 + 'px', background: user?.avatar ? 'none' : userColor(user?.id ?? '0'), boxShadow: ring && user ? `0 0 0 2px var(--bg), 0 0 0 3.5px ${userColor(user.id)}` : undefined }">
    <img v-if="user?.avatar" :src="user.avatar.startsWith('/api/') ? user.avatar + '?w=128' : user.avatar" alt="">
    <template v-else>{{ initial }}</template>
  </span>
</template>

<style scoped>
.av { display: inline-grid; place-items: center; border-radius: 50%; color: #fff; font-weight: 600; flex: none; overflow: hidden; line-height: 1; user-select: none; }
img { width: 100%; height: 100%; object-fit: cover; }
</style>
