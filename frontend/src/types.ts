export type Pos = { X: number; Y: number }
export type Stock = Record<string, number>
export type Variable = {
  Name: string
  Scope: string
  Type: 'int' | 'bool'
  Owner: string
  Use: string
  Min: number
  Max: number
  Default: number
  Cents: number
  IncludeMin: boolean
  IncludeMax: boolean
  Protected: boolean
  Version: number
  Evolution?: { Mode: string; Period: number; Delta: number; Start: number; Limit: number } | null
}
export type Recipe = { Name: string; Use: string; In: Stock; Out: Stock; Loss: number }
export type Player = {
  ID: string
  Name: string
  Token: number
  Chip: number
  TokenSpent: number
  ChipSpent: number
  Imported: number
  Generated: number
  Loaded: number
  Bot: boolean
}
export type Room = {
  ID: number
  Center: Pos
  Mine: boolean
  Core: string
  Policy: string
  Known: number
  Units: number
  Last?: number
  Next?: number
  Sources?: string[]
}
export type Clause = { Op: string; Field?: string; N?: number; Args?: Clause[] }
export type Card = {
  ID: string
  Name: string
  Desc: string
  Scope: string
  Do: string
  Source: string
  Owner: string
  Family: string
  Version: number
  When: Clause
  Uses?: string[]
  Amount: number
}
export type Spec = {
  Name: string
  Mode: string
  Scenario: string
  Seed: number
  Players: number
  Cap: number
  Initial: number
  SourceInitial: number
  Period: number
  TickMS: number
  Blank: boolean
  Extra: boolean
  Fee: number
  Upkeep: number
  MaintainEvery: number
  GrantEvery: number
  TokenGrant: number
  ChipGrant: number
  GenFee: number
  LoadFee: number
  Amount: number
}
export type Plan = {
  Kind: string
  Name: string
  BOM: Stock
  Value: number
  Fuel: number
  HP: number
  Cards: string[]
}
export type Entity = {
  ID: string
  Name: string
  Kind: string
  Level: string
  Owner: string
  Home: string
  At: Pos
  Source: Pos
  Destination: Pos
  Bag: Stock | null
  Cards: string[] | null
  HP: number
  MaxHP: number
  Value: number
  SpawnTick?: number
  Fixed: boolean
  Disabled: boolean
  Returning: boolean
  Auto: boolean
  Hold: boolean
  Block: boolean
  Intercept: boolean
  Maintained: boolean
  Allowed: string
  Invader: string
  Binding: string
  Order: Cmd | null
  Last: string
  Why: string
  LastTick?: number
  Trips: number
  Kills: number
  Cargo: number
  Authoring?: { Families: string[]; Fields: string[]; MaxAmount: number }
  VisibleInfo: boolean
  Hint: string
  Path?: Pos[]
}
export type LogEntry = {
  Seq: number
  Tick?: number
  Actor: string
  Owner: string
  Target: string
  Action: string
  Reason: string
  Rule: string
  Request: string
  At: Pos
  OK: boolean
  Fee: number
  Token: number
  Chip: number
  TokenGrant?: number
  ChipGrant?: number
  Before?: Stock
  After?: Stock
  OtherBefore?: Stock
  OtherAfter?: Stock
}
export type Viewer = { Player: string; Debug: boolean; Vision: boolean; Intel: boolean }
export type Game = {
  ID: string
  Name: string
  Mode: string
  RuleVersion: string
  DSLVersion: string
  Side: number
  Min: Pos
  Width: number
  Height: number
  Tick?: number
  Clock?: { ID: string; Rule: string; At: Pos }
  Me: Player
  Seats: Record<string, string>
  Config: Stock
  Cells: Record<number, Stock>
  Units: Record<string, Entity>
  Rooms: Room[]
  Cards: Record<string, Card>
  Globals: Stock
  Defs: Record<string, Variable>
  Recipes: Record<string, Recipe>
  Plans: Plan[]
  Events: LogEntry[]
  Stats: Stock
  Lessons?: boolean[]
  View: Viewer
  Spec?: Spec
  Sandbox: boolean
  Crossing?: {
    Target: Pos
    Units: Record<string, string>
    Ready: Record<string, boolean>
    Winner: string
    Seq: number
  }
}
export type Mark = { Tick: number; Seq: number }
export type Snapshot = {
  Game: Game
  Host: boolean
  Running: boolean
  Speed: number
  Backlog: number
  Worlds: { ID: string; Name: string; Mode: string; Running: boolean; Updated: number }[] | null
  Marks: Mark[] | null
  Session: string
  Device: string
  Error: string
  Lobby?: {
    ID: string
    Address: string
    LocalOnly: boolean
    Occupied: Record<string, boolean>
    Codes?: Record<string, string>
  }
}
export type Cmd = {
  Op: string
  Actor?: string
  Target?: string
  Kind?: string
  Name?: string
  Item?: string
  Card?: string
  Mode?: string
  Payload?: string
  Goal?: string
  Fault?: string
  At?: Pos
  Amount?: number
  Value?: number
  Goods?: Stock
  Cards?: string[]
  Targets?: Pos[]
  Variable?: Variable
  Recipe?: Recipe
  Draft?: Card
  Enable?: boolean
}
export type More = { Spec?: Partial<Spec>; Viewer?: Viewer; Mark?: Mark }
export type Result = {
  OK: boolean
  Message: string
  ID?: string
  Card?: string
  Request?: string
  Cached?: boolean
  Queued?: boolean
  Cost?: number
  Token?: number
  Chip?: number
  Seq?: number
}
export type Run = (c: Cmd, x?: More) => Promise<Result>
export type Check = {
  ID: string
  Title: string
  Status: string
  Detail: string
  Seed?: number
  Trace?: string[]
}
export const modes: Record<string, string> = {
  tutorial: '单房教程',
  practice: '独立练习',
  live: '正式世界',
  bots: '多方推演',
  network: '局域网',
  lab: '隔离试验',
}
export const xy = (p: Pos) => '(' + p.X + ', ' + p.Y + ')'
export const eq = (a?: Pos, b?: Pos) => !!a && !!b && a.X === b.X && a.Y === b.Y
export const dist = (a: Pos, b: Pos) => Math.abs(a.X - b.X) + Math.abs(a.Y - b.Y)
// Commands, paths and selections stay in signed world coordinates. The host
// supplies the bounds and fixed room centres, including those hidden by fog.
export const inside = (g: Game, p: Pos) =>
  p.X >= g.Min.X && p.X < g.Min.X + g.Width && p.Y >= g.Min.Y && p.Y < g.Min.Y + g.Height
export const idx = (g: Game, p: Pos) => (inside(g, p) ? (p.Y - g.Min.Y) * g.Width + (p.X - g.Min.X) : -1)
export const at = (g: Game, i: number): Pos => ({
  X: g.Min.X + (i % g.Width),
  Y: g.Min.Y + Math.floor(i / g.Width),
})
export const roomId = (g: Game, p: Pos) =>
  inside(g, p)
    ? Math.floor((p.Y - g.Min.Y) / g.Side) * (g.Width / g.Side) + Math.floor((p.X - g.Min.X) / g.Side)
    : -1
export const center = (g: Game, r: number) => g.Rooms[r].Center
export const toLocal = (g: Game, p: Pos): Pos => {
  const c = center(g, roomId(g, p))
  return { X: p.X - c.X, Y: p.Y - c.Y }
}
export const toWorld = (g: Game, r: number, local: Pos): Pos | undefined => {
  const radius = Math.floor(g.Side / 2)
  if (!g.Rooms[r] || Math.abs(local.X) > radius || Math.abs(local.Y) > radius) return undefined
  const c = center(g, r)
  return { X: c.X + local.X, Y: c.Y + local.Y }
}
export const stock = (s?: Stock | null) =>
  s
    ? Object.entries(s)
        .filter(([, v]) => v !== 0)
        .map(([k, v]) => v + ' ' + k)
        .join(' · ') || '0'
    : '未知'
export const owned = (g: Game) => Object.values(g.Units).filter((u) => u.Owner === g.Me.ID)
export const posKey = (p: Pos) => p.X + ',' + p.Y
export const keyPos = (s: string): Pos => ({ X: Number(s.split(',')[0]), Y: Number(s.split(',')[1]) })
export const tileValues = (g: Game, scope = 'cell') =>
  Object.values(g.Defs).filter((d) => d.Scope === scope || d.Scope === 'stock')
export const upper = (d: Variable) => d.Max - (d.IncludeMax ? 0 : 1)
export function explain(e: Clause): string {
  if (e.Op === 'always') return '满足行动条件时'
  if (e.Args) return '(' + e.Args.map(explain).join(e.Op === 'or' ? ' 或 ' : ' 且 ') + ')'
  const op: Record<string, string> = { ge: '≥', le: '≤', gt: '>', lt: '<', eq: '=' }
  const names: Record<string, string> = {
    balance: '本地余额',
    cargo: '货物',
    available: '来源存量',
    tick: '时刻',
    hp: '耐久',
  }
  return (names[e.Field || ''] || '?') + ' ' + op[e.Op] + ' ' + (e.N || 0)
}
export const hasFamily = (g: Game, u: Entity, id: string) => u.Cards?.some((c) => g.Cards[c]?.Family === id)
export const credits = (v: number) => ((v || 0) / 100).toFixed(2)
export const pad = (v: number) => String(v).padStart(2, '0')
