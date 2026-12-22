/** 站内页面链接 → 页面 id。只认本站地址，别的站点恰好有 /p/ 路径不会误判。 */
export function pageIdOf(href: string): string | null {
  try {
    const u = new URL(href, typeof location === 'undefined' ? 'http://x' : location.origin)
    if (typeof location !== 'undefined' && u.origin !== location.origin) return null
    return /^\/p\/([0-9a-f]{32})\/?$/.exec(u.pathname)?.[1] ?? null
  } catch { return null }
}
export const isUrl = (s: string) => /^https?:\/\/\S+$/i.test(s.trim()) && !/\s/.test(s.trim())

/** 能直接内嵌的网址 → iframe 地址；其余返回 null（用书签卡片）。 */
export function embedUrl(url: string): string | null {
  let u: URL
  try { u = new URL(url) } catch { return null }
  const h = u.hostname.replace(/^www\./, ''), p = u.pathname
  let m: RegExpExecArray | null
  if (h === 'youtube.com' && u.searchParams.get('v')) return `https://www.youtube-nocookie.com/embed/${u.searchParams.get('v')}`
  if (h === 'youtu.be') return `https://www.youtube-nocookie.com/embed${p}`
  if (h === 'youtube.com' && (m = /^\/(?:shorts|embed|live)\/([\w-]+)/.exec(p))) return `https://www.youtube-nocookie.com/embed/${m[1]}`
  if (h === 'vimeo.com' && (m = /^\/(\d+)/.exec(p))) return `https://player.vimeo.com/video/${m[1]}`
  if (h === 'bilibili.com' && (m = /^\/video\/(BV\w+)/.exec(p))) return `https://player.bilibili.com/player.html?bvid=${m[1]}&autoplay=0`
  if (h === 'nicovideo.jp' && (m = /^\/watch\/(\w+)/.exec(p))) return `https://embed.nicovideo.jp/watch/${m[1]}`
  if (h === 'figma.com' && /^\/(file|design|proto|board)\//.test(p)) return `https://www.figma.com/embed?embed_host=gotion&url=${encodeURIComponent(url)}`
  if (h === 'codepen.io' && (m = /^\/([^/]+)\/pen\/(\w+)/.exec(p))) return `https://codepen.io/${m[1]}/embed/${m[2]}?default-tab=result`
  if (h === 'open.spotify.com' && !p.startsWith('/embed')) return `https://open.spotify.com/embed${p}`
  if (h === 'loom.com' && (m = /^\/share\/(\w+)/.exec(p))) return `https://www.loom.com/embed/${m[1]}`
  if ((h === 'google.com' && p.startsWith('/maps')) || h === 'maps.google.com') return p.startsWith('/maps/embed') ? url : `https://maps.google.com/maps?q=${encodeURIComponent(decodeURIComponent(/\/place\/([^/]+)/.exec(p)?.[1] ?? u.searchParams.get('q') ?? ''))}&output=embed`
  if (h === 'docs.google.com') return url.replace(/\/(edit|view).*$/, '/preview')
  if (h === 'gist.github.com') return null
  if (h === 'codesandbox.io' && (m = /^\/(?:s|p\/sandbox)\/([\w-]+)/.exec(p))) return `https://codesandbox.io/embed/${m[1]}`
  if (h === 'x.com' || h === 'twitter.com') { m = /\/status\/(\d+)/.exec(p); return m ? `https://platform.twitter.com/embed/Tweet.html?id=${m[1]}` : null }
  return null
}
