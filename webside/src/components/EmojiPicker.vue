<template>
  <div class="emoji-picker">
    <div class="emoji-grid">
      <span
        v-for="emoji in commonEmojis"
        :key="emoji"
        class="emoji-item"
        :class="{ selected: modelValue === emoji }"
        @click="select(emoji)"
      >{{ emoji }}</span>
    </div>
    <div class="emoji-input">
      <el-input
        v-model="customInput"
        :placeholder="t('gotion.emoji.customPlaceholder')"
        size="small"
        clearable
        @input="onCustomInput"
      />
    </div>
    <div v-if="modelValue" class="emoji-clear">
      <el-button size="small" text type="danger" @click="select('')">{{ t('common.clear') }}</el-button>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const props = defineProps({ modelValue: { type: String, default: '' } })
const emit = defineEmits(['update:modelValue'])

const customInput = ref(props.modelValue || '')

const commonEmojis = [
  '📋', '📝', '📊', '📈', '📁', '📂', '🗂️', '📌',
  '🎮', '🎯', '🎲', '🕹️', '🎨', '🎭', '🎵', '🎬',
  '⭐', '🌟', '💫', '✨', '🔥', '💎', '🏆', '🎁',
  '🐉', '🐲', '🦊', '🐺', '🦁', '🐯', '🐻', '🐼',
  '🌸', '🌺', '🌻', '🌹', '🍀', '🌈', '☀️', '🌙',
  '⚔️', '🛡️', '🗡️', '🏹', '🔮', '💊', '🧪', '⚗️',
  '🚀', '🚄', '🚗', '🚲', '✈️', '🛸', '🏰', '🏯',
  '❤️', '💙', '💚', '💛', '💜', '🖤', '🤍', '💖',
]

function select(emoji) {
  customInput.value = emoji
  emit('update:modelValue', emoji)
}

function onCustomInput(val) {
  emit('update:modelValue', val)
}
</script>

<style scoped>
.emoji-picker { display: flex; flex-direction: column; gap: 8px; }
.emoji-grid {
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  gap: 4px;
  max-height: 160px;
  overflow-y: auto;
  padding: 4px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #f9fafb;
}
.emoji-item {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-size: 18px;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s;
}
.emoji-item:hover { background: #e5e7eb; transform: scale(1.1); }
.emoji-item.selected { background: #dbeafe; box-shadow: 0 0 0 2px #409eff; }
.emoji-input { }
.emoji-clear { display: flex; justify-content: flex-end; }
</style>
