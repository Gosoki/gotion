<script setup lang="ts">
import { Copy, KeyRound, Trash2 } from '@lucide/vue'
import { onMounted, ref } from 'vue'
import { del, get, post } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { copyText } from '@/lib/util'
import { ws } from '@/store/records'
import { confirmBox, toast, toastError } from '@/store/ui'

defineOptions({ inheritAttrs: false })

const list = ref<any[]>([]), name = ref(''), readonly = ref(false), fresh = ref('')
const load = async () => { try { list.value = await get(`/workspaces/${ws.info!.id}/tokens`) } catch (e) { toastError(e) } }
onMounted(load)
async function create() { try { fresh.value = (await post(`/workspaces/${ws.info!.id}/tokens`, { name: name.value.trim() || t('未命名'), readonly: readonly.value })).token; name.value = ''; void load() } catch (e) { toastError(e) } }
async function drop(x: any) { if (!(await confirmBox({ title: t('撤销「{name}」？', { name: x.name }), text: t('使用它的程序会立刻失去访问权限。'), ok: t('撤销令牌'), danger: true }))) return; try { await del(`/tokens/${x.id}`); void load() } catch (e) { toastError(e) } }
const copy = async () => { await copyText(fresh.value); toast(t('已复制')) }
const base = location.origin
</script>

<template>
  <h2>{{ t('API 令牌') }}</h2>
  <p class="dim">{{ t('用脚本或其他服务读写这个工作区。令牌的权限和你本人一致。') }} <a href="/api/docs" target="_blank" class="lk">{{ t('接口文档') }}</a></p>
  <form class="row" style="margin: 18px 0; flex-wrap: wrap" @submit.prevent="create"><input v-model="name" class="input" style="width: 240px" :placeholder="t('用途，例如：备份脚本')"><button role="switch" :aria-checked="!!(readonly)" type="button" class="row" @click="readonly = !readonly"><i class="switch" :class="{ on: readonly }" />{{ t('只读') }}</button><span class="grow" /><button class="btn primary">{{ t('创建令牌') }}</button></form>
  <div v-if="fresh" class="fresh"><b>{{ t('请现在就复制，关闭后不会再显示') }}</b><div class="row"><code class="grow">{{ fresh }}</code><button class="btn sm" @click="copy"><Copy :size="14" />{{ t('复制') }}</button></div><pre>curl {{ base }}/api/v1/search?q=hello \
  -H "Authorization: Bearer {{ fresh }}"</pre></div>
  <table v-if="list.length"><thead><tr><th>{{ t('名称') }}</th><th>{{ t('令牌') }}</th><th>{{ t('最近使用') }}</th><th /></tr></thead><tbody><tr v-for="x in list" :key="x.id"><td>{{ x.name }}<span v-if="x.readonly" class="tag" style="margin-left: 8px">{{ t('只读') }}</span></td><td><code class="dimmer">{{ x.prefix }}…</code></td><td class="dim">{{ x.last_used_at ? ago(x.last_used_at) : t('从未') }}</td><td style="text-align: right"><button class="icon-btn" :aria-label="t('撤销令牌')" @click="drop(x)"><Trash2 :size="15" /></button></td></tr></tbody></table>
  <div v-else class="empty"><KeyRound :size="30" :stroke-width="1.4" /><span>{{ t('还没有令牌') }}</span></div>
</template>

<style scoped>.fresh { background: var(--accent-soft); border-radius: var(--r-3); padding: 14px 16px; display: grid; gap: 9px; margin-bottom: 18px; } code { font-family: var(--mono); font-size: 12.5px; word-break: break-all; } pre { margin: 0; font: 12px/1.6 var(--mono); color: var(--fg-2); white-space: pre-wrap; word-break: break-all; } .lk { color: var(--accent-text); text-decoration: underline; }</style>
