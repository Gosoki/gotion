<script setup lang="ts">
/** 点开一个人：是谁、在哪些组、最近改过哪些你也看得到的页面。 */
import { Copy, Files } from '@lucide/vue'
import { computed } from 'vue'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { wsRoleLabel } from '@/lib/roles'
import { copyText } from '@/lib/util'
import { router } from '@/router'
import { clickMode, openPage } from '@/store/nav'
import { listed, member, rec, treeIds, ws } from '@/store/records'
import { panels, toast, type Anchor } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import Avatar from './Avatar.vue'
import PageIcon from './PageIcon.vue'
import Popover from './Popover.vue'

const p = defineProps<{ id: string; at: Anchor }>()
const emit = defineEmits<{ close: [] }>()
const m = computed(() => member(p.id)), groups = computed(() => ws.groups.filter((g) => g.members.includes(p.id)))
const pages = computed(() => [...treeIds].map((i) => rec.get(i)).filter((x): x is Page => !!x && listed(x) && x.updated_by === p.id).sort((a, b) => b.updated_at - a.updated_at).slice(0, 5))
async function mail() { await copyText(m.value!.email); toast(t('已复制')) }
function all() { emit('close'); panels.settings = ''; void router.push({ path: '/library', query: { who: p.id } }) }
</script>

<template>
  <Popover :anchor="at" :width="310" pad @close="emit('close')">
    <div v-if="m" class="hd"><Avatar :user="m" :size="46" /><div class="grow"><b class="ellipsis">{{ m.name }}</b><span class="dim">{{ [wsRoleLabel(m.role), ...groups.map((g) => g.name)].join(' · ') }}</span></div></div>
    <div v-else class="dim">{{ t('已离开的成员') }}</div>
    <template v-if="m">
      <button v-if="m.email" class="r" @click="mail"><Copy :size="15" /><span class="ellipsis">{{ m.email }}</span></button>
      <template v-if="pages.length">
        <h4>{{ t('最近编辑') }}</h4>
        <button v-for="x in pages" :key="x.id" class="r" @click="openPage(x.id, clickMode($event)); panels.settings = ''; emit('close')"><PageIcon :icon="x.icon" :kind="x.kind" :size="16" /><span class="ellipsis grow">{{ pageTitle(x) }}</span><small class="dimmer">{{ ago(x.updated_at) }}</small></button>
      </template>
      <button class="r" @click="all"><Files :size="15" /><span>{{ t('看这个人建过、改过的页面') }}</span></button>
    </template>
  </Popover>
</template>

<style scoped>
.hd { display: flex; align-items: center; gap: 12px; margin-bottom: 8px; min-width: 0; } .hd > div { min-width: 0; } b { display: block; font-size: 16px; }
h4 { margin: 8px 0 2px; font-size: 13px; font-weight: 550; color: var(--fg-3); }
.r { display: flex; align-items: center; gap: 9px; width: calc(100% + 12px); height: 32px; margin: 0 -6px; padding: 0 6px; border-radius: var(--r-2); text-align: left; } .r:hover { background: var(--bg-hover); }
</style>
