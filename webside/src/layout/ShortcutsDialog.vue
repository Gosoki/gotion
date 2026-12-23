<script setup lang="ts">
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { keyLabel } from '@/lib/util'
import { session } from '@/store/session'
import Dialog from '@/ui/Dialog.vue'

const emit = defineEmits<{ close: [] }>()
const q = ref('')
const groups = computed(() => [
  { name: t('全局'), list: [['mod+k', t('搜索与命令')], ['mod+shift+p', t('只看命令')], ['alt+n', t('新页面')], ['mod+alt+n', t('随手记一条')], ['mod+alt+p', t('演示')], ['mod+alt+s', t('建议模式')], ['alt+i', t('收件箱')], ['mod+\\', t('展开 / 收起侧边栏')], ['mod+shift+l', t('切换深浅色')], ['mod+[', t('后退')], ['mod+]', t('前进')], ['mod+shift+u', t('回到上级页面')], ['ctrl+shift+k', t('预览里看上一条')], ['ctrl+shift+j', t('预览里看下一条')], ['mod+alt+l', t('复制当前页链接')], ['mod+,', t('设置')], ['mod+z', t('撤销')], ['mod+shift+z', t('重做')], ['?', t('打开本页')]] },
  { name: t('编辑'), list: [['/', t('插入块')], ['@', t('提及成员、页面、日期')], ['[[', t('链接到页面')], [':', t('插入表情')], ['mod+b', t('加粗')], ['mod+i', t('斜体')], ['mod+u', t('下划线')], ['mod+shift+s', t('删除线')], ['mod+e', t('行内代码')], ['mod+k', t('给选中文字加链接')], ['mod+shift+h', t('使用上次的颜色')], ['mod+shift+m', t('评论')], ['mod+shift+e', t('行内公式')], ...(session.ai ? [['mod+j', t('用 AI 写或改写')]] : [])] },
  { name: t('块'), list: [['esc', t('选中当前块')], ['mod+a', t('选中块，再按选中全部')], ['shift+↑↓', t('扩大选择')], ['mod+shift+↑↓', t('移动块')], ['mod+d', t('复制块')], ['mod+/', t('打开块菜单')], ['Tab', t('缩进')], ['shift+Tab', t('取消缩进')], ['mod+enter', t('勾选待办 / 折叠')], ['mod+alt+t', t('展开 / 收起全部折叠块')], ['mod+alt+0…9', t('转换为文本、标题、列表…')]] },
  { name: t('表格'), list: [['↑↓←→', t('移动选区')], ['shift+↑↓←→', t('扩大选区')], ['enter', t('编辑单元格')], ['Tab', t('下一格')], ['Space', t('侧边预览这一条')], ['mod+c', t('复制（可粘贴到 Excel）')], ['[[', t('链接到任何表的任何一条')], ['mod+v', t('粘贴，自动补行补列')], ['mod+d', t('向下填充')], ['mod+r', t('向右填充')], ['⌫', t('清空选中内容')], ['shift+enter', t('在下方新建一条')], ['mod+shift+↓', t('选到最后')]] },
  { name: t('日历'), list: [['t', t('今天')], ['m', t('按月看')], ['w', t('按周看')], ['d', t('按日看')], ['j', t('往后翻')], ['k', t('往前翻')]] },
])
const shown = computed(() => groups.value.map((g) => ({ ...g, list: g.list.filter(([k, n]) => !q.value || (k! + n!).toLowerCase().includes(q.value.toLowerCase())) })).filter((g) => g.list.length))
</script>

<template>
  <Dialog :title="t('键盘快捷键')" :width="860" @close="emit('close')">
    <div style="padding: 4px 22px 10px"><input v-model="q" class="input" autofocus :placeholder="t('搜索快捷键')"></div>
    <div class="g scroll"><section v-for="g in shown" :key="g.name"><h3>{{ g.name }}</h3><div v-for="[k, n] in g.list" :key="k! + n"><span>{{ n }}</span><kbd>{{ keyLabel(k!) }}</kbd></div></section></div>
  </Dialog>
</template>

<style scoped>
.g { columns: 2; column-gap: 40px; padding: 4px 22px 24px; } section { break-inside: avoid; margin-bottom: 20px; } h3 { font-size: 13px; color: var(--fg-3); margin-bottom: 6px; } div > span { color: var(--fg-2); } section div { display: flex; align-items: center; justify-content: space-between; height: 30px; border-bottom: 1px solid var(--line); } kbd { font: 500 12px var(--font); background: var(--bg-hover); border-radius: 5px; padding: 2px 7px; letter-spacing: .04em; } @media (max-width: 760px) { .g { columns: 1; } }
</style>
