let mod: Promise<typeof import('katex')> | null = null
/** 首次遇到公式时才加载 KaTeX 与字体 */
export async function renderMath(latex: string, display: boolean): Promise<string> {
  mod ??= Promise.all([import('katex'), import('katex/dist/katex.min.css')]).then(([m]) => m)
  const k = await mod
  return (k.default ?? k).renderToString(latex, { displayMode: display, throwOnError: false, trust: false, strict: 'ignore', maxExpand: 500 })
}
