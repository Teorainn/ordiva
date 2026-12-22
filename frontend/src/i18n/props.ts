import { Fragment } from 'react'
import { language } from '../language'
import { t } from './display'

function children(value: unknown): unknown {
  if (typeof value === 'string') return t(value)
  if (!Array.isArray(value)) return value
  const translated: unknown[] = value.map(children)
  // Chinese labels may touch numbers or names without word separators.
  if (language() === 'en') {
    for (let i = 1; i < translated.length; i++) {
      const left = translated[i - 1],
        right = translated[i]
      if (
        (typeof left === 'string' || typeof left === 'number') &&
        (typeof right === 'string' || typeof right === 'number') &&
        /[a-z0-9)]$/i.test(String(left)) &&
        /^[a-z0-9#(]/i.test(String(right)) &&
        /\p{Script=Han}/u.test(String(value[i - 1]) + String(value[i]))
      ) {
        translated[i] = ' ' + right
      }
    }
  }
  return translated
}

// Translate only React text nodes and presentational attributes, at the point
// where JSX becomes HTML. Components, values, callbacks and raw DSL stay intact.
export function displayProps(tag: unknown, props: unknown) {
  if ((typeof tag !== 'string' && tag !== Fragment) || !props) return props
  const data = props as Record<string, unknown>
  if (data.translate === 'no' || tag === 'pre' || tag === 'code') return props
  const result = { ...data }
  for (const key of ['title', 'aria-label', 'aria-description', 'placeholder', 'alt']) {
    if (typeof data[key] === 'string') result[key] = t(data[key])
  }
  if (tag === 'option' && data.value === undefined && typeof data.children === 'string') {
    result.value = data.children
  }
  if (data.children !== undefined && tag !== 'textarea') result.children = children(data.children)
  return result
}
