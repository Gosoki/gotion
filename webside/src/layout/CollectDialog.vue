<script setup lang="ts">
/** 新建合集：勾几张表，放在一起看。 */
import { Check, Search } from '@lucide/vue'
import { computed, ref } from 'vue'
import { allTables, collect } from '@/database/collect'
import { t } from '@/lib/i18n'
import { openPage } from '@/store/nav'
import { toastError } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'

const emit = defineEmits<{ close: [] }>()
const q = ref(''), name = ref(''), picked = ref<string[]>([]), busy = ref(false), all = allTables()
const list = computed(() => { const s = q.value.trim().toLowerCase(); return s ? all.filter((p) => pageTitle(p).toLowerCase().includes(s)) : all })
const flip = (id: string) => { picked.value = picked.value.includes(id) ? picked.value.filter((x) => x !== id) : [...picked.value, id] }
async function make() {
  if (!picked.value.length || busy.value) return
  busy.value = true
  try { const id = await collect(picked.value, name.value); emit('close'); openPage(id) } catch (e) { toastError(e); busy.value = false }
}
</script>

<template>
  <Dialog :title="t('新建合集')" :width="480" @close="emit('close')">
    <form class="co" @submit.prevent="make">
      <p>{{ t('把几张表的条目放在一起，一起筛选、排序、分组。条目仍在原来的表里，名字和类型相同的列会自动对上。') }}</p>
      <input v-model="name" class="input" :placeholder="t('合集的名字（可以不填）')" :aria-label="t('合集的名字（可以不填）')">
      <label v-if="all.length > 7" class="find"><Search :size="15" /><input v-model="q" :placeholder="t('搜索…')" @keydown.enter.prevent></label>
      <div class="ls scroll" role="group" :aria-label="t('选几张表')">
        <button v-for="p in list" :key="p.id" type="button" role="checkbox" :aria-checked="picked.includes(p.id)" @click="flip(p.id)"><i class="check" :class="{ on: picked.includes(p.id) }"><Check v-if="picked.includes(p.id)" :size="12" :stroke-width="3.2" /></i><PageIcon :icon="p.icon" kind="database" :size="18" /><span class="ellipsis">{{ pageTitle(p) }}</span></button>
        <p v-if="!list.length" class="none">{{ all.length ? t('没有找到') : t('还没有表格') }}</p>
      </div>
      <div class="end"><button type="button" class="btn" @click="emit('close')">{{ t('取消') }}</button><button class="btn primary" :disabled="!picked.length || busy">{{ picked.length ? t('合并这 {n} 张', { n: picked.length }) : t('选几张表') }}</button></div>
    </form>
  </Dialog>
</template>

<style scoped>
.co { display: flex; flex-direction: column; gap: 12px; padding: 4px 20px 20px; } .co p { margin: 0; color: var(--fg-2); line-height: 1.6; }
.find { display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 10px; border-radius: var(--r-2); background: var(--bg-soft); color: var(--fg-3); } .find input { flex: 1; min-width: 0; border: 0; background: none; outline: none; color: var(--fg); }
.ls { max-height: min(46vh, 380px); margin: 0 -8px; } .ls button { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 38px; padding: 0 10px; border-radius: var(--r-2); text-align: left; } .ls button:hover { background: var(--bg-hover); } .ls .check { display: grid; place-items: center; width: 17px; height: 17px; flex: none; } .ls .ellipsis { flex: 1; } .none { padding: 14px 10px; }
.end { display: flex; justify-content: flex-end; gap: 8px; }
@media (max-width: 760px) { .find input { font-size: 16px; } .ls button { min-height: 44px; } }
</style>
