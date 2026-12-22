<script setup lang="ts">
import { member } from '@/store/records'
import { page } from '@/store/workspace'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import type { Group } from './engine'
import OptionTag from './OptionTag.vue'

defineProps<{ group: Group }>()
</script>

<template><OptionTag v-if="group.color" :name="group.label" :color="group.color" :dot="group.prop.type === 'status'" /><span v-else class="g"><Avatar v-if="group.user" :user="member(group.user)" :size="19" /><PageIcon v-else-if="group.page && page(group.page)?.icon" :icon="page(group.page)!.icon" :size="16" /><span class="ellipsis">{{ group.label }}</span></span></template>

<style scoped>.g { display: inline-flex; align-items: center; gap: 6px; min-width: 0; font-weight: 550; }</style>
