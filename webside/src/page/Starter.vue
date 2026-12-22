<script setup lang="ts">
/** 空白页的起手选项：直接写、套模板、变成数据库、导入。 */
import { FileText, LayoutTemplate, Upload } from '@lucide/vue'
import { t } from '@/lib/i18n'
import { rec } from '@/store/records'
import { commit } from '@/store/tx'
import { panels } from '@/store/ui'
import { databaseOp, viewLabel } from '@/store/workspace'
import { VIEW_ICONS } from '@/database/icons'
import { openPage } from '@/store/nav'
import type { ViewType } from '@/types'

const p = defineProps<{ id: string }>()
const emit = defineEmits<{ focus: [] }>()
const VIEWS: ViewType[] = ['table', 'board', 'calendar', 'timeline', 'gallery', 'list', 'chart', 'form']
/** 空页面换成数据库：原页面让出位置并移到回收站，整个过程一次撤销即可还原 */
function toDatabase(view: ViewType) {
  const q = rec.get(p.id)!
  const op = databaseOp({ view, parent_id: q.parent_id, teamspace_id: q.teamspace_id, title: q.title, icon: q.icon, position: q.position })
  void commit([op, { op: 'page.trash', id: p.id }], { label: t('转换为数据库') })
  openPage(op.id)
}
</script>

<template>
  <div class="starter">
    <button class="row" @click="emit('focus')"><FileText :size="16" />{{ t('空白页面，直接开始写') }}</button>
    <button class="row" @click="panels.templates = { replace: id }"><LayoutTemplate :size="16" />{{ t('从模板开始') }}</button>
    <button class="row" @click="panels.importer = { parent_id: id }"><Upload :size="16" />{{ t('导入 Markdown、Notion、CSV…') }}</button>
    <div class="views"><button v-for="v in VIEWS" :key="v" @click="toDatabase(v)"><component :is="VIEW_ICONS[v]" :size="15" />{{ viewLabel(v) }}</button></div>
  </div>
</template>

<style scoped>
.starter { font: 14px var(--font); color: var(--fg-3); display: grid; gap: 2px; margin-top: 10px; }
.row { padding: 6px 8px; margin-left: -8px; border-radius: var(--r-2); gap: 9px; }
.row:hover { background: var(--bg-hover); color: var(--fg); }
.views { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.views button { display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 10px; border: 1px solid var(--line); border-radius: var(--r-2); color: var(--fg-2); }
.views button:hover { border-color: var(--line-2); background: var(--bg-soft); color: var(--fg); }
</style>
