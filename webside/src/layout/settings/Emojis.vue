<script setup lang="ts">
import { ImagePlus, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { pickFiles } from '@/lib/util'
import { addEmoji, findEmojis, removeEmoji } from '@/store/emojis'
import { member, ws } from '@/store/records'
import { session } from '@/store/session'
import { confirmBox, promptBox, toastError } from '@/store/ui'

defineOptions({ inheritAttrs: false })

const q = ref(''), list = computed(() => findEmojis(q.value)), admin = computed(() => ['owner', 'admin'].includes(ws.info?.role ?? ''))
const plainName = (f: File) => f.name.replace(/\.[^.]+$/, '')
/** 只选一张就问名字；一次选很多张时直接用文件名 */
async function add() {
  const files = await pickFiles('image/*', true)
  const name = files.length === 1 ? await promptBox({ title: t('给表情起个名字'), text: t('输入 :名字 就能用它。'), input: { value: plainName(files[0]!) }, ok: t('添加') }) : ''
  if (name === null) return
  for (const f of files) try { await addEmoji(f, name || plainName(f)) } catch (e) { toastError(e) }
}
async function remove(id: string, name: string) {
  if (await confirmBox({ title: t('删除表情「{name}」？', { name }), text: t('已经用过它的地方照常显示，只是不能再选。'), ok: t('删除'), danger: true })) try { await removeEmoji(id) } catch (e) { toastError(e) }
}
</script>

<template>
  <h2>{{ t('自定义表情') }}</h2>
  <p class="dim">{{ t('整个工作区共用，可以放在正文、评论回应和页面图标里。图片用方形、透明背景的效果最好。') }}</p>
  <div class="row bar"><button class="btn primary" @click="add"><ImagePlus :size="15" />{{ t('添加表情') }}</button><input v-if="ws.emojis.length > 8" v-model="q" class="input" :placeholder="t('搜索…')"></div>
  <div v-if="list.length" class="g"><div v-for="e in list" :key="e.id" class="e"><img :src="e.url" :alt="e.name" loading="lazy"><div class="grow"><b class="ellipsis">:{{ e.name }}:</b><small class="ellipsis">{{ member(e.created_by)?.name ?? '' }}</small></div><button v-if="admin || e.created_by === session.user?.id" class="icon-btn sm" :aria-label="t('删除「{name}」', { name: e.name })" @click="remove(e.id, e.name)"><Trash2 :size="15" /></button></div></div>
  <p v-else-if="!ws.emojis.length" class="none">{{ t('还没有自定义表情。') }}</p>
</template>

<style scoped>
.bar { margin: 16px 0; } .bar .input { max-width: 220px; }
.g { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 8px; } .e { display: flex; align-items: center; gap: 12px; padding: 9px 10px; border-radius: var(--r-3); background: var(--bg-soft); min-width: 0; } .e img { width: 34px; height: 34px; object-fit: contain; flex: none; }
b, small { display: block; } b { font-weight: 500; } small { color: var(--fg-3); }
.none { color: var(--fg-3); padding: 28px 0; }
</style>
