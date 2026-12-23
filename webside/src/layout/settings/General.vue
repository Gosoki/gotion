<script setup lang="ts">
import { ref } from 'vue'
import { patch, post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { download } from '@/lib/util'
import { ws } from '@/store/records'
import { session } from '@/store/session'
import { promptBox, toastError, type Anchor } from '@/store/ui'
import IconPicker from '@/ui/IconPicker.vue'
import PageIcon from '@/ui/PageIcon.vue'

defineOptions({ inheritAttrs: false })

const name = ref(ws.info!.name), at = ref<Anchor | null>(null), id = ws.info!.id
async function save(p: Record<string, unknown>) { try { await patch(`/workspaces/${id}`, p); Object.assign(ws.info!, p); const w = session.workspaces.find((x) => x.id === id); if (w) Object.assign(w, p) } catch (e) { toastError(e) } }
const rename = () => { if (name.value.trim() && name.value !== ws.info!.name) void save({ name: name.value.trim() }) }
async function remove() {
  const confirm = await promptBox({ title: t('删除工作区'), text: t('所有页面、文件和成员关系都会永久删除，无法恢复。\n请输入工作区名称「{name}」确认。', { name: ws.info!.name }), ok: t('永久删除'), danger: true })
  if (confirm === null) return
  try { await post(`/workspaces/${id}/delete`, { confirm }); localStorage.removeItem('gotion:last-ws'); location.href = '/' } catch (e) { toastError(e) }
}
</script>

<template>
  <h2>{{ t('常规') }}</h2>
  <div class="row" style="gap: 18px"><button class="ic" :aria-label="t('更改图标')" @click="at = $event.currentTarget as Element"><PageIcon v-if="ws.info?.icon" :icon="ws.info.icon" :size="40" /><span v-else>{{ [...(ws.info?.name ?? 'G')][0] }}</span></button><div class="field grow" style="max-width: 320px"><label for="wn">{{ t('工作区名称') }}</label><input id="wn" v-model="name" class="input" @blur="rename" @keydown.enter="rename"></div></div>
  <h3>{{ t('数据') }}</h3>
  <div class="set"><div class="grow"><b>{{ t('导出整个工作区') }}</b><small>{{ t('Gotion 数据包能在任何一台 Gotion 上原样导回：视图、公式、关联、模板都在，评论和历史版本不带。Markdown 和 HTML 适合拿去别处看。都含全部附件。') }}</small></div><button class="btn primary" @click="download(`/api/workspaces/${id}/export?format=gotion`)">{{ t('Gotion 数据包') }}</button><button class="btn" @click="download(`/api/workspaces/${id}/export?format=md`)">Markdown</button><button class="btn" @click="download(`/api/workspaces/${id}/export?format=html`)">HTML</button></div>
  <div class="set"><div class="grow"><b>{{ t('只有管理员能导出') }}</b><small>{{ t('打开后，其他人不能导出页面、CSV，也不能打印。看得到的内容仍然能手动复制。') }}</small></div><button role="switch" :aria-checked="!!ws.info?.settings?.no_export" :aria-label="t('只有管理员能导出')" @click="save({ settings: { ...ws.info?.settings, no_export: !ws.info?.settings?.no_export } })"><i class="switch" :class="{ on: ws.info?.settings?.no_export }" /></button></div>
  <template v-if="ws.info?.role === 'owner'"><h3>{{ t('危险操作') }}</h3><div class="set"><div class="grow"><b>{{ t('删除工作区') }}</b><small>{{ t('永久删除，无法恢复。建议先导出一份。') }}</small></div><button class="btn danger" @click="remove">{{ t('删除工作区') }}</button></div></template>
  <IconPicker v-if="at" :anchor="at" :current="ws.info?.icon ?? undefined" @close="at = null" @pick="save({ icon: $event }); at = null" />
</template>

<style scoped>.ic { width: 64px; height: 64px; border-radius: var(--r-4); display: grid; place-items: center; background: var(--bg-soft); font-size: 26px; font-weight: 600; } .ic:hover { background: var(--bg-active); }</style>
