export function debounce<A extends unknown[]>(fn: (...a: A) => void, ms: number) {
  let h: ReturnType<typeof setTimeout> | undefined
  let last: A | undefined
  const run = (...a: A) => { last = a; clearTimeout(h); h = setTimeout(() => { h = undefined; fn(...a) }, ms) }
  run.flush = () => { if (h !== undefined) { clearTimeout(h); h = undefined; fn(...last!) } }
  run.cancel = () => { clearTimeout(h); h = undefined }
  return run
}
export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
export const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)
export const mod = (e: KeyboardEvent | MouseEvent) => (isMac ? e.metaKey : e.ctrlKey)
/** 快捷键显示：'mod+shift+k' → ⌘⇧K / Ctrl+Shift+K */
export const keyLabel = (s: string) => s.split('+').map((k) => ({ mod: isMac ? '⌘' : 'Ctrl', ctrl: isMac ? '⌃' : 'Ctrl', shift: isMac ? '⇧' : 'Shift', alt: isMac ? '⌥' : 'Alt', enter: '↵', esc: 'Esc' } as Record<string, string>)[k] ?? k.toUpperCase()).join(isMac ? '' : '+')

export async function copyText(s: string) {
  try { await navigator.clipboard.writeText(s) } catch {
    const a = document.createElement('textarea')  // 非 HTTPS 的局域网访问没有 clipboard API
    a.value = s
    a.style.cssText = 'position:fixed;opacity:0'
    document.body.append(a)
    a.select()
    document.execCommand('copy')
    a.remove()
  }
}
export function download(url: string, name = '') {
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.append(a)
  a.click()
  a.remove()
}
export function pickFiles(accept = '', multiple = false): Promise<File[]> {
  return new Promise((resolve) => {
    const i = document.createElement('input')
    i.type = 'file'
    i.accept = accept
    i.multiple = multiple
    i.onchange = () => resolve([...(i.files ?? [])])
    i.oncancel = () => resolve([])
    i.click()
  })
}
export const fileSize = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`)

/** 模糊匹配打分：完全 > 前缀 > 包含 > 子序列；不匹配返回 -1。 */
export function fuzzy(q: string, text: string): number {
  if (!q) return 0
  const a = q.toLowerCase(), b = text.toLowerCase()
  if (a === b) return 100
  const i = b.indexOf(a)
  if (i === 0) return 90 - Math.min(20, b.length - a.length)
  if (i > 0) return 60 - Math.min(20, i)
  let p = 0, gaps = 0
  for (const ch of a) {
    const j = b.indexOf(ch, p)
    if (j < 0) return -1
    gaps += j - p
    p = j + 1
  }
  return Math.max(1, 30 - gaps)
}
export const deepEqual = (a: unknown, b: unknown): boolean => a === b || JSON.stringify(a) === JSON.stringify(b)
export const isInput = (el: EventTarget | null) => el instanceof HTMLElement && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))
