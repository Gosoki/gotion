<script setup lang="ts">
import { NodeViewContent, nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { Check, ChevronDown, Copy, WrapText } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { copyText, debounce } from '@/lib/util'
import { dark, openMenu } from '@/store/ui'
import { loadGrammars, lowlight } from '../schema'

const p = defineProps(nodeViewProps)
const lang = computed(() => (p.node.attrs.language as string) || '')
const NAMES: Record<string, string> = { js: 'JavaScript', jsx: 'JSX', ts: 'TypeScript', tsx: 'TSX', py: 'Python', rb: 'Ruby', rs: 'Rust', sh: 'Shell', zsh: 'Shell', bash: 'Bash', yml: 'YAML', md: 'Markdown', cs: 'C#', kt: 'Kotlin', golang: 'Go', mermaid: 'Mermaid', cpp: 'C++', csharp: 'C#', javascript: 'JavaScript', typescript: 'TypeScript', html: 'HTML', xml: 'HTML / XML', css: 'CSS', scss: 'SCSS', json: 'JSON', yaml: 'YAML', sql: 'SQL', php: 'PHP', objectivec: 'Objective-C', vbnet: 'VB.NET', makefile: 'Makefile', graphql: 'GraphQL', wasm: 'WebAssembly', ini: 'TOML / INI', shell: 'Shell session' }
const name = (l: string) => NAMES[l] || (!l ? t('纯文本') : l.charAt(0).toUpperCase() + l.slice(1))
const pick = async (e: MouseEvent) => { const el = e.currentTarget as HTMLElement; await loadGrammars(); openMenu(el, () => ['', 'mermaid', ...lowlight.listLanguages().filter((l) => l !== 'plaintext').sort()].map((l) => ({ label: name(l), checked: lang.value === l, run: () => p.updateAttributes({ language: l || null }) })), { search: true, width: 200 }) }
const copied = ref(false)
async function copy() { await copyText(p.node.textContent); copied.value = true; setTimeout(() => { copied.value = false }, 1500) }

// ── Mermaid ──────────────────────────────────────────────
const svg = ref(''), err = ref(''), mode = ref<'preview' | 'code' | 'split'>('preview')
let seq = 0
const draw = debounce(async () => {
  if (lang.value !== 'mermaid' || !p.node.textContent.trim()) { svg.value = ''; return }
  const n = ++seq
  try {
    const m = (await import('mermaid')).default
    const css = getComputedStyle(document.documentElement), c = (k: string) => css.getPropertyValue(`--${k}`).trim()
    m.initialize({ startOnLoad: false, theme: 'base', securityLevel: 'strict', fontFamily: 'inherit', themeVariables: {
      darkMode: dark.value, background: c('bg-soft'), primaryColor: c('b-teal'), primaryTextColor: c('fg'), primaryBorderColor: c('c-teal'), secondaryColor: c('b-yellow'), tertiaryColor: c('b-gray'), lineColor: c('fg-3'), textColor: c('fg'), mainBkg: c('b-teal'), nodeBorder: c('c-teal'), edgeLabelBackground: c('bg-soft'), clusterBkg: c('b-gray'), clusterBorder: c('fg-4'),
    } })
    const id = 'mm' + Math.random().toString(36).slice(2), r = await m.render(id, p.node.textContent)
    if (n === seq) { svg.value = r.svg; err.value = '' }
  } catch (e) { if (n === seq) err.value = (e as Error).message.split('\n')[0]! }
}, 300)
watch([() => p.node.textContent, lang, dark], draw)
onMounted(draw)

// ── HTML ─────────────────────────────────────────────────
// 在独立来源的沙箱里渲染（见后端 /api/sandbox）：脚本能跑，但碰不到这个页面和登录状态。默认显示代码，选了预览会记在文档里
const isHtml = computed(() => lang.value === 'html' || lang.value === 'xml'), own = ref<string | null>(null)
const view = computed({
  get: () => (lang.value === 'mermaid' ? mode.value : isHtml.value ? ((own.value ?? p.node.attrs.view ?? 'code') as 'preview' | 'code' | 'split') : 'code'),
  set: (v) => { if (lang.value === 'mermaid') { mode.value = v; return } own.value = v; if (p.editor.isEditable) p.updateAttributes({ view: v === 'code' ? null : v }) },
})
const frame = ref<HTMLIFrameElement | null>(null), page = ref(''), height = ref(160)
const show = debounce(() => { page.value = p.node.textContent }, 500)
watch(() => p.node.textContent, () => { if (view.value !== 'code') show() })
watch([isHtml, view], ([h, v]) => { if (h && v !== 'code') page.value = p.node.textContent }, { immediate: true })
function onMessage(e: MessageEvent) {
  if (!frame.value || e.source !== frame.value.contentWindow) return
  if (e.data?.gotionReady) frame.value.contentWindow!.postMessage(page.value, '*')
  else if (typeof e.data?.gotionHeight === 'number') height.value = Math.min(720, Math.max(48, e.data.gotionHeight))
}
onMounted(() => addEventListener('message', onMessage))
onBeforeUnmount(() => { removeEventListener('message', onMessage); show.cancel() })
</script>

<template>
  <NodeViewWrapper class="code" :class="{ wrapped: node.attrs.wrap, mermaid: lang === 'mermaid', html: isHtml && view !== 'code', [`m-${view}`]: lang === 'mermaid' || isHtml }" :data-id="node.attrs.id">
    <div class="code-bar" contenteditable="false">
      <button class="lang" :disabled="!editor.isEditable" @click="pick">{{ name(lang) }}<ChevronDown v-if="editor.isEditable" :size="12" /></button><span class="grow" />
      <div v-if="lang === 'mermaid' || isHtml" class="seg"><button v-for="m in (['preview', 'split', 'code'] as const)" :key="m" :class="{ on: view === m }" @click="view = m">{{ { preview: t('预览'), split: t('并排'), code: t('代码') }[m] }}</button></div>
      <button v-tip="t('自动换行')" :class="{ on: node.attrs.wrap }" @click="updateAttributes({ wrap: node.attrs.wrap ? null : true })"><WrapText :size="14" /></button>
      <button v-tip="t('复制')" @click="copy"><component :is="copied ? Check : Copy" :size="14" /></button>
    </div>
    <pre v-show="view !== 'preview'" spellcheck="false"><NodeViewContent as="code" /></pre>
    <!-- mermaid 以 strict 模式渲染，标签里的脚本与链接已被清除 -->
    <div v-if="lang === 'mermaid' && view !== 'code'" class="mm" contenteditable="false"><div v-if="svg" v-html="svg" /><p v-if="err" class="mm-err">{{ err }}</p></div>
    <div v-if="isHtml && view !== 'code'" class="hp" contenteditable="false"><iframe ref="frame" :key="page" src="/api/sandbox" sandbox="allow-scripts allow-forms allow-popups allow-modals" :style="{ height: height + 'px' }" :title="t('HTML 预览')" /></div>
  </NodeViewWrapper>
</template>
