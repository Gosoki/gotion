<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { card, holdCard, hoverCard } from '@/editor/hovercard'
import { router } from '@/router'
import { openPage } from '@/store/nav'
import { place } from './floating'
import PagePreview from './PagePreview.vue'

const el = ref<HTMLElement | null>(null)
let stop: (() => void) | undefined
const anchor = computed(() => (card.value ? new DOMRect(card.value.x, card.value.y, 1, card.value.bottom - card.value.y) : null))
watch(router.currentRoute, () => hide())
watch([el, anchor], ([e, a]) => { stop?.(); stop = e && a ? place(a, e, 'bottom-start', 6) : undefined }, { flush: 'post' })
function hide() { holdCard(); card.value = null }
onMounted(() => { addEventListener('scroll', hide, true); addEventListener('keydown', hide); addEventListener('pointerdown', down, true) })
onUnmounted(() => { removeEventListener('scroll', hide, true); removeEventListener('keydown', hide); removeEventListener('pointerdown', down, true); stop?.() })
function down(e: Event) { if (!el.value?.contains(e.target as Node)) hide() }
function go() { const id = card.value!.id; hide(); openPage(id) }
</script>

<template><Teleport to="body"><div v-if="card" ref="el" class="pop hc" @pointerenter="holdCard" @pointerleave="hoverCard('')" @click="go"><PagePreview :id="card.id" /></div></Teleport></template>

<style scoped>.hc { width: 330px; max-height: 340px !important; cursor: pointer; z-index: 55; }</style>
