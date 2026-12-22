<script setup lang="ts">
/** 把一列日期订阅到手机、Google 等外部日历：每个人一条自己的网址，内容按本人的权限给。 */
import { CalendarPlus, Copy, Unlink } from '@lucide/vue'
import { computed, ref } from 'vue'
import { del, get, post } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { copyText } from '@/lib/util'
import { confirmBox, toast, toastError } from '@/store/ui'

const p = defineProps<{ databaseId: string; propId: string; propName: string }>()
interface Feed { token: string | null; last_used_at: number | null }
const path = `/databases/${p.databaseId}/calendar/${p.propId}`
const feed = ref<Feed | null>(null), busy = ref(false)
const url = computed(() => (feed.value?.token ? `${location.origin}/api/calendar/${feed.value.token}.ics` : ''))
const app = computed(() => url.value.replace(/^https?:/, 'webcal:'))
async function run(f: () => Promise<unknown>) { busy.value = true; try { await f() } catch (e) { toastError(e) } finally { busy.value = false } }
const copy = async () => { await copyText(url.value); toast(t('网址已复制')) }
const create = () => run(async () => { feed.value = await post<Feed>(path); await copy() })
const stop = async () => { if (await confirmBox({ title: t('停用这个订阅网址？'), text: t('已经订阅的日历不会再更新。以后重新生成会得到新的网址。'), ok: t('停用'), danger: true })) void run(async () => { await del(path); feed.value = { token: null, last_used_at: null } }) }
void run(async () => { feed.value = await get<Feed>(path) })
</script>

<template>
  <div class="col" style="gap: 10px; padding: 2px 4px 6px">
    <p>{{ t('「{name}」里的日期会出现在手机、Google 或 Outlook 日历里，之后自动更新。', { name: propName }) }}</p>
    <template v-if="feed?.token">
      <div class="row"><input class="input sm" readonly :value="url" :aria-label="t('订阅网址')" @focus="($event.target as HTMLInputElement).select()"><button class="btn sm" @click="copy"><Copy :size="14" />{{ t('复制') }}</button></div>
      <p class="hint">{{ t('在日历应用里选「添加订阅日历」或「通过网址添加」，把它粘贴进去。Google 日历要求这个网址能从外网打开。') }}</p>
      <p class="hint">{{ t('显示你能看到的全部条目，不受视图筛选影响。拿到网址的人也能看到标题和日期，请当作密码保管。') }}</p>
      <p v-if="feed.last_used_at" class="hint">{{ t('日历最近一次来取：{when}', { when: ago(feed.last_used_at) }) }}</p>
      <div class="row"><a class="btn sm" :href="app"><CalendarPlus :size="14" />{{ t('用本机日历打开') }}</a><button class="btn sm ghost" :disabled="busy" @click="stop"><Unlink :size="14" />{{ t('停用') }}</button></div>
    </template>
    <button v-else-if="feed" class="btn primary" :disabled="busy" @click="create"><CalendarPlus :size="15" />{{ t('生成订阅网址') }}</button>
  </div>
</template>

<style scoped>
p { margin: 0; line-height: 1.55; }
.hint { color: var(--fg-3); font-size: 13px; }
</style>
