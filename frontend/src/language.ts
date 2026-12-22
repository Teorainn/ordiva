import { useSyncExternalStore } from 'react'

export type Language = 'zh' | 'en'
const key = 'ordiva.language'
function initial(): Language {
  try {
    const saved = localStorage.getItem(key)
    if (saved === 'zh' || saved === 'en') return saved
  } catch {
    /* private browsing */
  }
  return navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en'
}
let active: Language = initial()
const subscribers = new Set<() => void>()
function apply() {
  document.documentElement.lang = active === 'zh' ? 'zh-CN' : 'en'
  document.title = active === 'zh' ? 'Ordiva · 群岛' : 'Ordiva · Archipelago'
}
apply()
export function setLanguage(lang: Language) {
  active = lang
  try {
    localStorage.setItem(key, lang)
  } catch {
    /* session only */
  }
  apply()
  subscribers.forEach((fn) => fn())
}
export const language = () => active
export const local = (zh: string, en: string) => (active === 'zh' ? zh : en)
export const useLanguage = () =>
  useSyncExternalStore((fn) => {
    subscribers.add(fn)
    return () => {
      subscribers.delete(fn)
    }
  }, language)
