<script setup lang="ts">
/** 数据库备份：最近一次的结果、现有的几份、立即备份。恢复要停掉服务，在命令行里做。 */
import { computed, onMounted, ref } from 'vue'
import { get, post } from '@/lib/api'
import { formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { fileSize } from '@/lib/util'
import { toast, toastError } from '@/store/ui'

const p = defineProps<{ days?: number }>()
interface Data { dir: string; files: boolean; last: { at: number; error: string | null; space?: [number, number] } | null; items: { name: string; at: number; size: number }[] }
const d = ref<Data | null>(null), busy = ref(false), all = ref(false)
const load = async () => { try { d.value = await get<Data>('/admin/backups') } catch (e) { toastError(e) } }
onMounted(load)
async function run() {
  busy.value = true
  try { d.value = await post<Data>('/admin/backups'); toast(t('备份好了'), { kind: 'success' }) } catch (e) { toastError(e); void load() } finally { busy.value = false }
}
const shown = computed(() => (all.value ? d.value!.items : d.value!.items.slice(0, 3)))
const state = computed(() => {
  const x = d.value!
  if (x.last?.space) return t('上次备份失败：磁盘空间不够，需要约 {need}，只剩 {free}', { need: fileSize(x.last.space[0]), free: fileSize(x.last.space[1]) })
  if (x.last?.error) return t('上次备份失败：{why}', { why: x.last.error })
  if (!x.items.length) return p.days === 0 ? t('自动备份已关闭，现在一份备份都没有') : t('还没有备份')
  const s = t('最近一次：{when}，共 {n} 份', { when: formatStamp(x.items[0]!.at), n: x.items.length })
  return p.days === 0 ? `${s}${t('。自动备份已关闭')}` : s
})
</script>

<template>
  <template v-if="d">
    <h3>{{ t('备份') }}</h3>
    <div class="set"><div class="grow"><b :class="{ bad: d.last?.error || !d.items.length && days === 0 }">{{ state }}</b><small>{{ d.files ? t('数据库和附件都存到 {dir}', { dir: d.dir }) : t('数据库存在 {dir}。它和数据在同一块硬盘上，硬盘坏了会一起丢；可以用环境变量 GOTION_BACKUP_DIR 指到另一块硬盘，附件也会一起复制过去', { dir: d.dir }) }}</small></div><button class="btn sm" :disabled="busy" @click="run">{{ busy ? t('正在备份…') : t('立即备份') }}</button></div>
    <ul v-if="d.items.length"><li v-for="x in shown" :key="x.name"><span>{{ formatStamp(x.at) }}</span><code>{{ x.name }}</code><small>{{ fileSize(x.size) }}</small></li></ul>
    <button v-if="d.items.length > 3" class="btn sm" @click="all = !all">{{ all ? t('收起') : t('显示全部 {n} 份', { n: d.items.length }) }}</button>
    <p v-if="d.items.length" class="how">{{ t('要恢复时，先停掉 Gotion，再到 backend 目录执行：') }}<code>.venv/bin/python main.py restore {{ d.dir }}/{{ d.items[0]!.name }}</code></p>
  </template>
</template>

<style scoped>.bad { color: var(--danger); } small { overflow-wrap: anywhere; } ul { list-style: none; margin: 4px 0 8px; padding: 0; } li { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; padding: 6px 0; } li span { font-variant-numeric: tabular-nums; } li code { flex: 1; min-width: 0; color: var(--fg-2); overflow-wrap: anywhere; } li small { color: var(--fg-3); } .how { margin: 10px 0 0; color: var(--fg-3); } .how code { display: block; margin-top: 6px; padding: 8px 10px; background: var(--bg-soft); border-radius: var(--r-2); color: var(--fg); overflow-wrap: anywhere; user-select: all; }</style>
