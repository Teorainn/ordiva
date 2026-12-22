import { jsxDEV as create } from 'react/jsx-dev-runtime'
import { displayProps } from './props'
export { Fragment, type JSX } from 'react/jsx-dev-runtime'

export const jsxDEV: typeof create = (type, props, ...args) =>
  create(type, displayProps(type, props), ...args)
