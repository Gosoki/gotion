<script setup lang="ts">
import { BookmarkPlus, Check, Copy, Monitor, Moon, Sun } from '@lucide/vue'
import { ref } from 'vue'
import { bookmarklet } from '@/lib/clip'
import { LOCALES, locale, t, type Locale } from '@/lib/i18n'
import { copyText } from '@/lib/util'
import { ACCENTS } from '@/store/commands'
import { saveMe, session, setLanguage } from '@/store/session'
import { prefs, toast } from '@/store/ui'

defineOptions({ inheritAttrs: false })

const THEMES = () => [{ id: 'system' as const, icon: Monitor, name: t('跟随系统') }, { id: 'light' as const, icon: Sun, name: t('浅色') }, { id: 'dark' as const, icon: Moon, name: t('深色') }]
const mark = bookmarklet()
const copyShort = async () => { await copyText(`${location.origin}/clip?url=`); toast(t('网址已复制')) }
const perm = ref('Notification' in window ? Notification.permission : 'denied')
async function notify() { perm.value = await Notification.requestPermission(); if (perm.value === 'denied') toast(t('浏览器拒绝了通知权限，请在地址栏的网站设置里打开'), { kind: 'error' }) }
</script>

<template>
  <h2>{{ t('偏好') }}</h2>
  <h3 style="margin-top: 0">{{ t('外观') }}</h3>
  <div class="themes"><button v-for="x in THEMES()" :key="x.id" :class="{ on: prefs.theme === x.id }" @click="prefs.theme = x.id"><span class="pv" :class="x.id"><i /><i /><i /></span><span class="row"><component :is="x.icon" :size="15" />{{ x.name }}</span></button></div>
  <div class="set"><div class="grow"><b>{{ t('主题色') }}</b></div><div class="row"><button v-for="a in ACCENTS()" :key="a.id" v-tip="a.name" class="ac" :style="{ background: a.color }" :aria-pressed="prefs.accent === a.id" @click="prefs.accent = a.id"><Check v-if="prefs.accent === a.id" :size="14" :stroke-width="3" /></button></div></div>
  <button role="switch" :aria-checked="prefs.contrast" class="set" style="width: 100%" @click="prefs.contrast = !prefs.contrast"><span class="grow"><b>{{ t('高对比度') }}</b><small>{{ t('文字和边框更深，更容易看清。系统里开了「增强对比度」时会自动启用') }}</small></span><i class="switch" :class="{ on: prefs.contrast }" /></button>
  <h3>{{ t('语言与地区') }}</h3>
  <div class="set"><div class="grow"><b>{{ t('界面语言') }}</b></div><select class="input" :value="locale" @change="setLanguage(($event.target as HTMLSelectElement).value as Locale)"><option v-for="l in LOCALES" :key="l.id" :value="l.id">{{ l.name }}</option></select></div>
  <div class="set"><div class="grow"><b>{{ t('一周从哪天开始') }}</b><small>{{ t('影响日历、时间线和日期选择') }}</small></div><select class="input" :value="prefs.weekStart" @change="prefs.weekStart = Number(($event.target as HTMLSelectElement).value) as 0 | 1"><option :value="1">{{ t('周一') }}</option><option :value="0">{{ t('周日') }}</option></select></div>
  <h3>{{ t('编辑') }}</h3>
  <button role="switch" :aria-checked="!!(prefs.spellcheck)" class="set" style="width: 100%" @click="prefs.spellcheck = !prefs.spellcheck"><span class="grow"><b>{{ t('拼写检查') }}</b><small>{{ t('用浏览器自带的英文拼写检查') }}</small></span><i class="switch" :class="{ on: prefs.spellcheck }" /></button>
  <h3>{{ t('存网页') }}</h3>
  <div class="set"><div class="grow"><b>{{ t('书签按钮') }}</b><small>{{ t('把右边的按钮拖到浏览器的书签栏。看到想留的网页点一下，就能连正文一起存进来；先选中一段再点，就只存那一段') }}</small></div><a class="btn" :href="mark" draggable="true" @click.prevent="toast(t('把它拖到书签栏，不是在这里点'))"><BookmarkPlus :size="15" />{{ t('存到 Gotion') }}</a></div>
  <div class="set"><div class="grow"><b>{{ t('手机') }}</b><small>{{ t('安卓：把 Gotion 安装到桌面后，在别的应用里点「分享」就能选它。iPhone：在「快捷指令」里新建一条「打开 URL」，网址填右边这个，再接上「快捷指令输入」，并打开「在共享表单中显示」') }}</small></div><button class="btn" @click="copyShort"><Copy :size="14" />{{ t('复制网址') }}</button></div>
  <h3>{{ t('隐私') }}</h3>
  <button role="switch" :aria-checked="!session.user?.settings.hide_visits" class="set" style="width: 100%" @click="saveMe({ settings: { hide_visits: session.user?.settings.hide_visits ? null : true } })"><span class="grow"><b>{{ t('显示我的浏览记录') }}</b><small>{{ t('关掉后，别人在「谁看过」里看不到你') }}</small></span><i class="switch" :class="{ on: !session.user?.settings.hide_visits }" /></button>
  <h3>{{ t('通知') }}</h3>
  <div class="set"><div class="grow"><b>{{ t('桌面通知') }}</b><small>{{ t('标签页在后台时，用系统通知提醒提及、评论和任务到期') }}</small></div><span v-if="perm === 'granted'" class="tag" style="background: var(--t-green)">{{ t('已开启') }}</span><button v-else class="btn" @click="notify">{{ t('开启') }}</button></div>
</template>

<style scoped>
.themes { display: flex; gap: 14px; padding: 14px 0 6px; } .themes button { display: grid; gap: 8px; } .pv { width: 128px; height: 78px; border-radius: var(--r-3); box-shadow: 0 0 0 1px var(--line-2); display: grid; align-content: center; gap: 7px; padding: 0 16px; background: #fff; } .pv i { height: 6px; border-radius: 3px; background: #dcd9d1; } .pv i:first-child { width: 50%; background: var(--accent); } .pv.dark { background: #1b1b19; } .pv.dark i:not(:first-child) { background: #47453e; } .pv.system { background: linear-gradient(115deg, #fff 50%, #1b1b19 50%); } .on .pv { box-shadow: 0 0 0 2px var(--accent); } .on { font-weight: 600; }
.ac { width: 26px; height: 26px; border-radius: 50%; color: #fff; display: grid; place-items: center; } .ac[aria-pressed=true] { box-shadow: 0 0 0 2px var(--bg-raise), 0 0 0 4px var(--line-2); }
@media (max-width: 760px) { .pv { width: 96px; } }
</style>
