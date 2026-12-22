import { onBeforeUnmount, onMounted, ref } from 'vue'

/** 卡片类布局的多选：Shift 连选，选中后点击继续加减，Esc 取消。 */
export function useRowPick(order: () => string[]) {
  const picked = ref(new Set<string>())
  let pivot = ''
  function pick(id: string, e: MouseEvent) {
    const s = new Set(picked.value), l = order(), a = l.indexOf(pivot), b = l.indexOf(id)
    if (e.shiftKey && a >= 0) for (const x of l.slice(Math.min(a, b), Math.max(a, b) + 1)) s.add(x)
    else if (s.has(id)) s.delete(id); else s.add(id)
    pivot = id
    picked.value = s
  }
  const key = (e: KeyboardEvent) => { if (e.key === 'Escape' && picked.value.size && !document.querySelector('.pop,.scrim')) { e.stopPropagation(); picked.value = new Set() } }
  onMounted(() => addEventListener('keydown', key, true))
  onBeforeUnmount(() => removeEventListener('keydown', key, true))
  return { picked, pick, clear: () => { picked.value = new Set() } }
}
