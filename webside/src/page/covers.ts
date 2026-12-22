/** 预设封面：纯 CSS，不需要请求图片，深色模式下同样清晰。 */
export const COVERS: Record<string, string> = {
  'g:moss': 'linear-gradient(115deg,#d9e6d4,#a9c6b4 45%,#5f8f82)', 'g:dawn': 'linear-gradient(110deg,#fbe3cf,#f2b79a 50%,#c97a6b)', 'g:lake': 'linear-gradient(120deg,#d5e6ee,#8fb6cc 50%,#3f6b8a)',
  'g:plum': 'linear-gradient(115deg,#ecdcea,#b790b8 55%,#6a4c7d)', 'g:sand': 'linear-gradient(110deg,#f5ecd9,#dcc499 55%,#a98553)', 'g:ink': 'linear-gradient(120deg,#54605f,#2c3838 55%,#161e1f)',
  'g:sakura': 'linear-gradient(110deg,#fdeef1,#f1bfcc 50%,#cf8299)', 'g:citrus': 'linear-gradient(110deg,#fdf3c4,#f2cf63 50%,#d9943a)', 'g:night': 'linear-gradient(130deg,#2b3358,#4b4a86 50%,#b07fa8)',
  'p:grid': 'linear-gradient(rgba(60,90,80,.13) 1px,transparent 1px) 0 0/26px 26px,linear-gradient(90deg,rgba(60,90,80,.13) 1px,transparent 1px) 0 0/26px 26px,#eef3ef',
  'p:dots': 'radial-gradient(rgba(110,80,50,.3) 1.6px,transparent 2px) 0 0/20px 20px,#f6efe4', 'p:waves': 'repeating-radial-gradient(ellipse at 50% 140%,rgba(47,111,98,.2) 0 2px,transparent 2px 22px),#e4eeea',
}
export const coverStyle = (c: string, pos = 50) => (COVERS[c] ? { background: COVERS[c] } : { backgroundImage: `url("${c.replace(/"/g, '%22')}")`, backgroundSize: 'cover', backgroundPosition: `50% ${pos}%` })
