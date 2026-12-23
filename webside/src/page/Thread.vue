<script setup lang="ts">
/** 一个讨论串：引用、逐条评论、表情回应、回复、解决。 */
import { Bell, BellOff, Check, Link2, MoreHorizontal, PencilLine, RotateCcw, SmilePlus, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { ago, formatStamp } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { activeThread, editComment, mute, react, removeComment, reply, resolve } from '@/store/discussions'
import { copyLink } from '@/store/pageMenu'
import { dbs, member, rec } from '@/store/records'
import { session } from '@/store/session'
import { openMenu, type Anchor, type MenuItem } from '@/store/ui'
import { can } from '@/store/workspace'
import type { CommentItem, Discussion } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import { isCustom } from '@/store/emojis'
import IconPicker from '@/ui/IconPicker.vue'
import CommentBody from './CommentBody.vue'
import CommentInput from './CommentInput.vue'

const p = defineProps<{ d: Discussion; pageId: string; inline?: boolean; open?: boolean }>()
const emit = defineEmits<{ locate: [] }>()
const writable = computed(() => can(p.pageId, 'comment')), me = computed(() => session.user?.id ?? '')
const editing = ref(''), emoji = ref<{ at: Anchor; id: string } | null>(null), all = ref(false)
/** 很长的讨论只先显示首尾，中间折起来 */
const shown = computed(() => (all.value || p.d.comments.length <= 4 ? p.d.comments : [p.d.comments[0]!, ...p.d.comments.slice(-2)]))
/** 挂在某个属性上的讨论：显示属性名 */
const column = computed(() => (p.d.anchor?.prop ? dbs.get(rec.get(p.pageId)?.db_id ?? '')?.props.get(p.d.anchor.prop) : undefined))
const who = (id: string) => member(id) ?? { id, name: t('已离开的成员') }
const more = (e: Event, c: CommentItem) => openMenu(e, [
  { icon: Link2, label: t('复制评论链接'), run: () => copyLink(p.pageId, 'd-' + p.d.id) },
  { icon: p.d.muted ? Bell : BellOff, label: p.d.muted ? t('恢复这个讨论的通知') : t('不再通知这个讨论'), desc: p.d.muted ? undefined : t('有人提到你时仍会通知'), run: () => mute(p.pageId, p.d) },
  ...(c.author_id === me.value ? [{ icon: PencilLine, label: t('编辑'), run: () => { editing.value = c.id } }] : []),
  ...(c.author_id === me.value || can(p.pageId, 'edit') ? [{ icon: Trash2, label: t('删除'), danger: true, run: () => removeComment(p.pageId, p.d.id, c.id) }] : []),
] as MenuItem[], { placement: 'bottom-end' })
const names = (l: string[]) => l.map((i) => (i === me.value ? t('我') : who(i).name)).join('、')
</script>

<template>
  <div class="th" :class="{ on: activeThread === d.id && !inline, inline, done: d.resolved_at }" :data-d="d.id" @pointerenter="activeThread = d.id" @pointerleave="!open && (activeThread = '')">
    <button v-if="d.quote || (column && !inline)" class="q" @click="emit('locate')">{{ d.quote || column!.name }}</button>
    <template v-for="(c, i) in shown" :key="c.id">
      <button v-if="i === 1 && shown.length < d.comments.length" class="mid" @click="all = true">{{ t('还有 {n} 条回复', { n: d.comments.length - shown.length }) }}</button>
      <div class="c">
        <Avatar :user="who(c.author_id)" :size="24" />
        <div class="grow">
          <div class="h"><b class="ellipsis">{{ who(c.author_id).name }}</b><BellOff v-if="d.muted && i === 0" v-tip="t('已静音')" :size="13" class="dimmer" /><time v-tip="formatStamp(c.created_at)">{{ ago(c.created_at) }}{{ c.edited_at ? ' · ' + t('已编辑') : '' }}</time><span class="grow" />
            <span v-if="writable" class="acts"><button class="icon-btn sm" :aria-label="t('添加表情回应')" @click="emoji = { at: $event.currentTarget as Element, id: c.id }"><SmilePlus :size="15" /></button><button v-if="i === 0" v-tip="d.resolved_at ? t('重新打开') : t('标记为已解决')" class="icon-btn sm" @click="resolve(pageId, d.id, !d.resolved_at)"><component :is="d.resolved_at ? RotateCcw : Check" :size="15" /></button><button class="icon-btn sm" :aria-label="t('更多')" @click="more($event, c)"><MoreHorizontal :size="15" /></button></span>
          </div>
          <CommentInput v-if="editing === c.id" :page-id="pageId" :initial="c.body" focus cancelable :send="(b) => editComment(pageId, d.id, c.id, b).then((ok) => { if (ok) editing = ''; return false })" @cancel="editing = ''" />
          <CommentBody v-else :body="c.body" />
          <div v-if="Object.keys(c.reactions).length" class="rs"><button v-for="(l, em) in c.reactions" :key="em" v-tip="names(l)" :class="{ mine: l.includes(me) }" :disabled="!writable" @click="react(pageId, d.id, c.id, String(em))"><PageIcon v-if="isCustom(String(em))" :icon="String(em)" :size="17" /><template v-else>{{ em }}</template> <small>{{ l.length }}</small></button></div>
        </div>
      </div>
    </template>
    <div v-if="writable && !d.resolved_at && (open || inline)" class="rp"><CommentInput :page-id="pageId" :placeholder="t('回复…')" :focus="open && !inline" :send="(b) => reply(pageId, d.id, b)" /></div>
    <p v-if="d.resolved_at" class="hint">{{ t('{name} 已解决', { name: who(d.resolved_by ?? '').name }) }} · {{ ago(d.resolved_at) }}</p>
    <IconPicker v-if="emoji" :anchor="emoji.at" emoji-only @close="emoji = null" @pick="$event && react(pageId, d.id, emoji!.id, $event); emoji = null" />
  </div>
</template>

<style scoped>
.th { padding: 12px 14px; border-radius: var(--r-3); display: grid; gap: 10px; transition: background .12s, box-shadow .12s; } .th:not(.inline) { box-shadow: inset 0 0 0 1px var(--line); } .on { background: var(--bg-raise); box-shadow: inset 0 0 0 1px var(--accent), var(--shadow-1) !important; } .inline { padding: 4px 0; } .done { opacity: .72; }
.q { border-left: 2.5px solid var(--t-yellow); padding-left: 9px; color: var(--fg-3); font-size: 13px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; } .q:hover { color: var(--fg-2); }
.c { display: flex; gap: 10px; min-width: 0; } .h { display: flex; align-items: center; gap: 7px; height: 24px; } .h b { font-weight: 600; } time { color: var(--fg-3); font-size: 12.5px; white-space: nowrap; }
.acts { display: flex; opacity: 0; } .c:hover .acts, .acts:focus-within { opacity: 1; }
.mid { color: var(--fg-3); font-size: 13px; padding-left: 34px; } .mid:hover { color: var(--fg); }
.rs { display: flex; flex-wrap: wrap; gap: 5px; padding-top: 6px; } .rs button { height: 24px; padding: 0 8px; border-radius: 12px; background: var(--bg-hover); } .rs button { display: inline-flex; align-items: center; gap: 4px; } .rs small { color: var(--fg-2); font-weight: 550; } .rs .mine { background: var(--accent-soft); box-shadow: inset 0 0 0 1px var(--accent); }
.rp { padding-left: 34px; }
@media (max-width: 760px) { .acts { opacity: 1; } }
</style>
