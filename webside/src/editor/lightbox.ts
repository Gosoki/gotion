import { ref } from 'vue'
export const lightbox = ref<{ src: string; name: string; list?: { src: string; name: string }[] } | null>(null)
