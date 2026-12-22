<script setup lang="ts">
/** 仪表盘里的一个组件：给里面的数据库视图提供滚动容器、高度和共同筛选。 */
import { onBeforeUnmount, onMounted, provide, ref } from 'vue'
import type { DbState } from '@/store/records'
import type { FilterRule, Widget } from '@/types'
import { TILE } from './ctx'
import DatabaseView from './DatabaseView.vue'

const p = defineProps<{ widget: Widget; editable: boolean; rules: (d: DbState) => FilterRule[] }>()
const body = ref<HTMLElement | null>(null), height = ref(p.widget.h - 48)
provide('scroller', body)
provide(TILE, { height, rules: (d) => p.rules(d) })
const ro = new ResizeObserver(() => { height.value = body.value!.clientHeight - 42 })
onMounted(() => ro.observe(body.value!))
onBeforeUnmount(() => ro.disconnect())
</script>

<template><div ref="body" class="tb scroll"><DatabaseView :id="widget.db" :key="widget.id" :host="widget.id" :editable="editable" /></div></template>

<style scoped>.tb { height: 100%; overflow: auto; overscroll-behavior: auto; container-type: inline-size; border-radius: inherit; background: var(--bg); }</style>
