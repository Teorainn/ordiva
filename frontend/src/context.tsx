import { createContext, useContext } from 'react'
import type { ReactNode } from 'react'
import type { Entity, Game, Pos, Snapshot, Run, Result } from './types'
import { language, local, setLanguage } from './language'
import { Globe2 } from './icons'
import { xy } from './types'
export type Panel =
  | ''
  | 'worlds'
  | 'network'
  | 'settings'
  | 'debug'
  | 'checks'
  | 'logs'
  | 'production'
  | 'resources'
  | 'cards'
  | 'send'
  | 'defense'
  | 'globals'
  | 'entities'
  | 'guide'
  | 'rules'
  | 'models'
  | 'variables'
export type Selection = { at: Pos; id?: string }
export type Play = {
  snap: Snapshot
  g: Game
  room: number
  changeRoom: (n: number) => void
  unit?: Entity
  home?: Entity
  focus: Pos
  select: (p: Pos, id?: string, inspect?: boolean) => void
  inspect: boolean
  setInspect: (open: boolean) => void
  world: boolean
  setWorld: (v: boolean) => void
  layer: string
  setLayer: (v: string) => void
  inventory: boolean
  setInventory: (v: boolean) => void
  panel: Panel
  open: (v: Panel) => void
  run: Run
  signal: (v: Result) => void
  guide: number
  lesson: (step: number) => void
  leave: (end?: boolean) => void
  working: boolean
  pick?: { name: string; cb: (p: Pos) => void }
  choose: (name?: string, cb?: (p: Pos) => void) => void
  target?: Pos
  setTarget: (p?: Pos) => void
}
export const GameContext = createContext<Play | null>(null)
export function usePlay() {
  return useContext(GameContext)!
}
export function IconButton({
  label,
  children,
  onClick,
  cls = '',
  disabled = false,
}: {
  label: string
  children: ReactNode
  onClick: () => void
  cls?: string
  disabled?: boolean
}) {
  return (
    <button className={'icon ' + cls} aria-label={label} title={label} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  )
}
export function Pair({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="pair">
      <span>{label}</span>
      <strong>{children}</strong>
    </div>
  )
}
export function XY({ p }: { p: Pos }) {
  return <span className="coords">{xy(p)}</span>
}
export function Field({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  )
}
export function Tip({ children }: { children: ReactNode }) {
  return <p className="tip">{children}</p>
}
export function Switch({
  value,
  set,
  label,
  disabled = false,
}: {
  value: boolean
  set: (v: boolean) => void
  label: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={value}
      className="switch"
      onClick={() => set(!value)}
      disabled={disabled}
    >
      <span>{label}</span>
      <i />
    </button>
  )
}
export function NumberField({
  label,
  value,
  set,
  min = 0,
  max = 1000000,
  step = 1,
}: {
  label: string
  value: number
  set: (v: number) => void
  min?: number
  max?: number
  step?: number
}) {
  return (
    <Field label={label}>
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={Number.isNaN(value) ? '' : value}
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => set(e.currentTarget.valueAsNumber)}
      />
    </Field>
  )
}
export const labelScope: Record<string, string> = {
  global: '全局',
  stock: '实物',
  cell: '逐格',
  entity: '随身',
}
export const sumLabel = (v: number | undefined) =>
  v === undefined ? '未知' : v.toLocaleString(document.documentElement.lang)

export function LanguageButton() {
  return (
    <IconButton
      label={local('切换到英语', 'Switch to Chinese')}
      cls="language"
      onClick={() => setLanguage(language() === 'zh' ? 'en' : 'zh')}
    >
      <Globe2 />
    </IconButton>
  )
}
