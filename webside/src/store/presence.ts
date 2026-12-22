import { shallowReactive } from 'vue'

/** 页面 → 正在看的人（不含自己），由编辑器写入、顶栏显示。 */
export interface Viewer { id: string; name: string; avatar?: string | null; color: string }
export const viewers = shallowReactive(new Map<string, Viewer[]>())
/** 页面 → 字数统计 */
export const words = shallowReactive(new Map<string, number>())
/** 页面 → 标题目录（供浮动目录使用） */
export interface Heading { id: string; level: number; text: string }
export const outlines = shallowReactive(new Map<string, Heading[]>())
