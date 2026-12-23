<script setup lang="ts">
import { FileArchive, FileSpreadsheet, FileText, FileType2, FileUp, NotebookText, Package, Waypoints } from '@lucide/vue'
import { computed, ref } from 'vue'
import { upload } from '@/lib/api'
import { t } from '@/lib/i18n'
import { fileSize, pickFiles } from '@/lib/util'
import { openPage } from '@/store/nav'
import { rec, ws } from '@/store/records'
import { toast, toastError } from '@/store/ui'
import { loadDatabase, pageTitle, refreshBoot } from '@/store/workspace'
import Dialog from '@/ui/Dialog.vue'

const p = defineProps<{ place: { parent_id?: string; teamspace_id?: string } }>()
const emit = defineEmits<{ close: [] }>()
const target = computed(() => (p.place.parent_id ? rec.get(p.place.parent_id) : undefined)), intoDb = computed(() => target.value?.kind === 'database')
const files = ref<File[]>([]), busy = ref(false), ratio = ref(0), over = ref(false), header = ref(true)
const ACCEPT = computed(() => (intoDb.value ? '.csv,.tsv,.xlsx,.xlsm' : '.md,.markdown,.txt,.html,.htm,.docx,.enex,.csv,.xlsx,.xlsm,.zip'))
const pick = async () => { const l = await pickFiles(ACCEPT.value, !intoDb.value); if (l.length) files.value = l }
const add = (l: FileList | null | undefined) => { const ok = [...(l ?? [])].filter((f) => ACCEPT.value.split(',').some((x) => f.name.toLowerCase().endsWith(x))); if (ok.length) files.value = intoDb.value ? ok.slice(0, 1) : ok; else toast(t('不支持这种文件'), { kind: 'error' }) }
async function go() {
  if (!files.value.length || busy.value) return
  busy.value = true
  const form = new FormData()
  try {
    if (intoDb.value) {
      form.append('file', files.value[0]!); form.append('has_header', String(header.value))
      const r = await upload<{ rows: number; unlinked?: string[]; lost?: { count: number; sample: Record<string, string> } }>(`/databases/${p.place.parent_id}/import`, form, (x) => { ratio.value = x })
      await loadDatabase(p.place.parent_id!, true)
      const lost: string[] = r.unlinked ?? []
      const more = [r.lost && t('有 {n} 格和列的类型对不上，没能完整放进去：{list}', { n: r.lost.count, list: Object.entries(r.lost.sample).map(([k, v]) => `${k}「${v}」`).join('、') }), lost.length && t('没找到这些页面，没有链接上：{names}', { names: lost.slice(0, 6).join('、') + (lost.length > 6 ? '…' : '') })].filter(Boolean)
      toast([t('已导入 {n} 条', { n: r.rows }), ...more].join(' · '), { kind: 'success', ...(more.length ? { ms: 15_000 } : {}) })
    } else {
      for (const f of files.value) form.append('upload', f)
      if (p.place.parent_id) form.append('parent_id', p.place.parent_id)
      if (p.place.teamspace_id) form.append('teamspace_id', p.place.teamspace_id)
      const r = await upload<{ pages: string[]; count: number; people?: string[]; automations?: number }>(`/workspaces/${ws.info!.id}/import`, form, (x) => { ratio.value = x })
      refreshBoot(); refreshBoot.flush()
      const more = [r.people?.length && t('这些人在这里没有账号，已从人员列里去掉：{names}', { names: r.people.slice(0, 6).join('、') + (r.people.length > 6 ? '…' : '') }), r.automations && t('{n} 条自动化先停用着，检查后再打开', { n: r.automations })].filter(Boolean)
      toast([t('已导入 {n} 个页面', { n: r.count }), ...more].join(' · '), { kind: 'success', ...(more.length ? { ms: 12_000 } : {}) })
      if (r.pages[0]) setTimeout(() => openPage(r.pages[0]!), 350)
    }
    emit('close')
  } catch (e) { toastError(e) } finally { busy.value = false; ratio.value = 0 }
}
</script>

<template>
  <Dialog :title="intoDb ? t('导入到「{name}」', { name: pageTitle(target) }) : t('导入')" :width="560" @close="emit('close')">
    <div class="b">
      <button class="z" :class="{ over }" @click="pick" @dragover.prevent="over = true" @dragleave="over = false" @drop.prevent="over = false; add($event.dataTransfer?.files)">
        <FileUp :size="30" :stroke-width="1.4" /><b v-if="files.length">{{ files.length === 1 ? files[0]!.name : t('已选择 {n} 个文件', { n: files.length }) }}</b><b v-else>{{ t('把文件拖到这里，或点击选择') }}</b><small v-if="files.length">{{ fileSize(files.reduce((a, f) => a + f.size, 0)) }}</small><small v-else>{{ intoDb ? 'CSV · TSV · Excel' : 'Word · Markdown · HTML · TXT · CSV · Excel · Evernote · ZIP' }}</small>
      </button>
      <button role="switch" :aria-checked="!!(header)" v-if="intoDb" class="row" @click="header = !header"><i class="switch" :class="{ on: header }" />{{ t('第一行是列名') }}</button>
      <ul v-else><li><Package :size="17" /><span><b>Gotion</b>{{ t('另一台 Gotion 导出的数据包，连同视图、公式、关联和模板原样还原。') }}</span></li><li><FileArchive :size="17" /><span><b>Notion</b>{{ t('在 Notion 里导出为「Markdown & CSV」或 HTML，把得到的 ZIP 直接拖进来，层级、数据库、关联和图片都会还原。') }}</span></li><li><Waypoints :size="17" /><span><b>Obsidian</b>{{ t('把整个库压成 ZIP。双链、附件都接得上；笔记写了属性的文件夹会变成数据库。') }}</span></li><li><FileSpreadsheet :size="17" /><span><b>CSV / Excel</b>{{ t('自动变成数据库，数字、日期、选项等类型会自动识别。') }}</span></li><li><FileText :size="17" /><span><b>Markdown / HTML</b>{{ t('每个文件变成一页；ZIP 里的文件夹变成子页面。') }}</span></li><li><FileType2 :size="17" /><span><b>Word</b>{{ t('标题、列表、表格、图片、公式和脚注都会保留。旧版 .doc 请先另存为 .docx。') }}</span></li><li><NotebookText :size="17" /><span><b>Evernote</b>{{ t('把笔记本导出成 .enex。一个笔记本变成一个数据库，标签、时间和附件都在。') }}</span></li></ul>
      <div v-if="busy" class="bar"><i :style="{ width: Math.max(4, ratio * 100) + '%' }" /></div>
      <div class="row" style="justify-content: flex-end"><button class="btn" @click="emit('close')">{{ t('取消') }}</button><button class="btn primary" :disabled="!files.length || busy" @click="go">{{ busy ? (ratio < 1 ? t('上传中…') : t('处理中…')) : t('导入') }}</button></div>
    </div>
  </Dialog>
</template>

<style scoped>
.b { padding: 8px 22px 20px; display: grid; gap: 16px; } .z { display: grid; justify-items: center; gap: 6px; padding: 30px; border: 1.5px dashed var(--line-2); border-radius: var(--r-3); color: var(--fg-3); text-align: center; } .z b { color: var(--fg); font-weight: 550; } .z:hover, .over { border-color: var(--accent); background: var(--accent-soft); }
ul { list-style: none; padding: 0; margin: 0; display: grid; gap: 12px; } li { display: flex; gap: 11px; color: var(--fg-2); font-size: 13px; } li b { color: var(--fg); margin-right: 7px; font-weight: 600; } li svg { margin-top: 2px; } .bar { height: 4px; border-radius: 2px; background: var(--bg-active); overflow: hidden; } .bar i { display: block; height: 100%; background: var(--accent); transition: width .2s; }
</style>
