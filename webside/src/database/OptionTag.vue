<script setup lang="ts">
defineProps<{ name: string; color?: string; dot?: boolean }>()
</script>

<template><span class="tag" :class="{ pill: dot }" :style="{ background: `var(--t-${color ?? 'gray'})` }"><i v-if="dot" class="dot" :style="{ background: `var(--c-${color ?? 'gray'})` }" /><span>{{ name || '—' }}</span></span></template>
