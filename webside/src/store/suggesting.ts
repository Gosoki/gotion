import { reactive } from 'vue'

/** 正处于建议模式的页面（只影响自己，不写进文档） */
export const suggesting = reactive(new Set<string>())
export const toggleSuggesting = (id: string) => { if (!suggesting.delete(id)) suggesting.add(id) }
