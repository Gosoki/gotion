<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { card } from '@/editor/hovercard'
import { lightbox } from '@/editor/lightbox'
import Overlays from '@/ui/Overlays.vue'

const HoverCard = defineAsyncComponent(() => import('@/ui/HoverCard.vue')), Lightbox = defineAsyncComponent(() => import('@/ui/Lightbox.vue'))
</script>

<template>
  <RouterView />
  <Overlays />
  <HoverCard v-if="card" />
  <Lightbox v-if="lightbox" />
</template>
