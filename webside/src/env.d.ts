/// <reference types="vite/client" />
import type { vTip } from './ui/floating'

declare module 'vue' {
  export interface GlobalDirectives { vTip: typeof vTip }
}
