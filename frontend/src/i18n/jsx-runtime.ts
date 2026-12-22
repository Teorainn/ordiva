import { jsx as create, jsxs as list } from 'react/jsx-runtime'
import { displayProps } from './props'
export { Fragment, type JSX } from 'react/jsx-runtime'

export const jsx: typeof create = (type, props, key) => create(type, displayProps(type, props), key)
export const jsxs: typeof list = (type, props, key) => list(type, displayProps(type, props), key)
