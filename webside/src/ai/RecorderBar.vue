<script setup lang="ts">
/** 录音时浮在底部的小条：时间、音量、暂停、完成、丢弃。 */
import { Pause, Play, Square, Trash2 } from '@lucide/vue'
import { t } from '@/lib/i18n'
import { openPage, currentPageId } from '@/store/nav'
import { confirmBox } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import { clock, pauseRecording, recording, stopRecording } from './recorder'

async function discard() { if (recording.seconds < 3 || await confirmBox({ title: t('丢弃这段录音？'), text: t('已经录了 {time}，丢弃后无法找回。', { time: clock(recording.seconds) }), ok: t('丢弃'), danger: true })) await stopRecording(false) }
</script>

<template>
  <div class="rb" role="group" :aria-label="t('录音')">
    <i class="dot" :class="{ off: recording.paused }" :style="{ '--l': recording.level }" /><b class="num">{{ clock(recording.seconds) }}</b>
    <button v-if="currentPageId !== recording.pageId" class="pg ellipsis" @click="openPage(recording.pageId)">{{ pageTitle(page(recording.pageId)) }}</button>
    <button v-tip:top="recording.paused ? t('继续') : t('暂停')" class="icon-btn" @click="pauseRecording"><component :is="recording.paused ? Play : Pause" :size="16" /></button>
    <button v-tip:top="t('丢弃')" class="icon-btn" @click="discard"><Trash2 :size="16" /></button>
    <button class="btn primary sm" @click="stopRecording()"><Square :size="12" fill="currentColor" />{{ t('完成') }}</button>
  </div>
</template>

<style scoped>
.rb { position: fixed; left: 50%; bottom: calc(24px + env(safe-area-inset-bottom)); translate: -50% 0; z-index: 56; display: flex; align-items: center; gap: 8px; height: 46px; padding: 0 9px 0 18px; border-radius: 23px; background: var(--bg-raise); box-shadow: var(--shadow-2); }
.rb b { min-width: 48px; font-weight: 600; } .rb .btn { border-radius: 14px; height: 28px; padding: 0 12px; }
.dot { width: 9px; height: 9px; border-radius: 50%; background: var(--danger); box-shadow: 0 0 0 calc(var(--l) * 9px) var(--danger-soft); transition: box-shadow .12s; } .off { background: var(--fg-4); }
.pg { max-width: 160px; color: var(--fg-2); text-decoration: underline; text-underline-offset: 3px; text-decoration-color: var(--line-2); }
</style>
