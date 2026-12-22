<script setup lang="ts">
import PageView from '@/page/PageView.vue'
defineProps<{ id: string }>()
</script>

<template><PageView :id="id" :key="id" /></template>
