<script setup lang="ts">
/** 整张表的改动记录：谁在什么时候改了哪一条的什么。改错的逐项改回，删掉的就地恢复。 */
import { onMounted, ref, watch } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import ActivityItem, { type Act } from '@/page/ActivityItem.vue'
import { openPage } from '@/store/nav'
import { rec, ws } from '@/store/records'
import { toastError } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import Dialog from '@/ui/Dialog.vue'

const p = defineProps<{ id: string }>()
const emit = defineEmits<{ close: [] }>()
const list = ref<Act[]>([]), next = ref<string | null>(''), busy = ref(false), who = ref(''), box = ref<HTMLElement | null>(null), paused = ref(false)
let thin = 0
async function load() {
  if (busy.value || next.value === null) return
  busy.value = true
  const user = who.value
  try {
    const r = await get<{ items: Act[]; next: string | null }>(`/databases/${p.id}/activity?user=${user}&before=${next.value}`)
    if (user === who.value) { list.value.push(...r.items); next.value = r.next; thin = r.items.length < 10 ? thin + 1 : 0; paused.value = thin >= 5 }
  } catch (e) { toastError(e); next.value = null } finally { busy.value = false }
  more()
}
/** 看得到的内容可能很少（别人的条目被权限滤掉了），没铺满就接着取；连着几页都几乎没有就停下，由人决定要不要继续找 */
const more = () => requestAnimationFrame(() => { const b = box.value; if (b && !paused.value && b.scrollHeight - b.scrollTop - b.clientHeight < 400) void load() })
watch(who, () => { list.value = []; next.value = ''; busy.value = paused.value = false; thin = 0; void load() })
function resume() { thin = 0; paused.value = false; void load() }
onMounted(load)
</script>

<template>
  <Dialog :title="t('改动记录') + ' · ' + pageTitle(rec.get(id))" :width="680" height="82vh" @close="emit('close')">
    <div class="w">
      <label class="top"><span>{{ t('谁改的') }}</span><select v-model="who" class="input sm"><option value="">{{ t('所有人') }}</option><option v-for="m in ws.members" :key="m.id" :value="m.id">{{ m.name }}</option></select></label>
      <div ref="box" class="ls scroll" @scroll.passive="more">
        <ActivityItem v-for="a in list" :key="a.id" :act="a" :page-id="a.page_id!" named @open="openPage(a.page_id!, 'side'); emit('close')" @restored="a.trashed = false" />
        <div v-if="busy" class="dimmer st">{{ t('加载中…') }}</div>
        <button v-else-if="paused && next !== null" class="btn sm" style="margin: 14px auto; display: block" @click="resume">{{ t('继续往前找') }}</button>
        <div v-else-if="!list.length" class="empty">{{ t('还没有动态') }}</div>
      </div>
    </div>
  </Dialog>
</template>

<style scoped>
.w { display: flex; flex-direction: column; height: 100%; min-height: 0; padding: 2px 22px 0; } .top { display: flex; align-items: center; gap: 10px; padding-bottom: 10px; color: var(--fg-2); } .top select { width: 190px; }
.ls { flex: 1; min-height: 0; margin-inline: -10px; padding-bottom: 16px; } .ls > :deep(.a + .a) { border-top: 1px solid var(--line); } .st { padding: 14px; text-align: center; }
</style>
