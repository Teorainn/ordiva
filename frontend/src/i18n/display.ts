import { language, local } from '../language'
import type { Card, Game, Entity, Pos } from '../types'
import { xy, toLocal } from '../types'
import { messages } from './messages'

export const coordinates = (g: Game, p: Pos) =>
  local('局部 ', 'Local ') + xy(toLocal(g, p)) + local(' · 世界 ', ' · World ') + xy(p)
export const ownerLabel = (g: Game, owner: string) =>
  g.Seats[owner] || (owner === 'training' ? '训练方' : '世界')
export const unitsLabel = (g: Game, u: Entity) => u.Name + ' · ' + coordinates(g, u.At)

// Wire values stay canonical even in translated selectors and saved ledgers.
const terms = new Map(
  Object.entries({
    tutorial: '单房教程',
    practice: '独立练习',
    lab: '隔离试验',
    live: '正式世界',
    network: '局域网',
    bots: '多方推演',
    invalid: '结构无效',
    denied: '越权写入',
    timeout: '请求超时',
    deep: '表达式过深',
    disarm: '撤防',
    restore: '恢复',
    hideTick: '隐藏底层时钟',
    train: '训练',
    setVar: '变量赋值',
    pause: '暂停',
    defense: '防御',
    remove: '移除',
    generate: '生成',
    freeze: '冻结',
    distance: '距离',
    duplicate: '复制实例',
    world: '世界',
    manual: '手动',
    preset: '预设',
    grant: '补给',
    upkeep: '维护',
    route: '寻路',
    sight: '视觉',
    scan: '获取信息',
    gather: '采集',
    haul: '运输',
    return: '回运',
    strike: '攻击',
    shield: '防御',
    break: '破障',
    drop: '投放',
    wall: '墙体',
    storage: '存取',
    base: '房间控制',
    factory: '保留再生产',
    lock: '封锁',
    allow: '放行交付',
    intercept: '拦截投放',
    genesis: '初始地形',
    issue: '发行',
    aegis: '天穹拦截',
    clock: '底层时钟',
    beacon: '同格调度',
    local: '局部干预',
    crossing: '同步争格',
    mock: '模拟',
    player: '玩家 API',
    external: '异地导入',
    auto: '自动',
    hold: '待命',
    resume: '行动',
    open: '开放',
    block: '封锁',
    guard: '护卫',
    deposit: '交付',
    withdraw: '取货',
    move: '移动',
    attack: '攻击',
    collect: '采集',
    invade: '投放',
    navigate: '寻路',
    produce: '生产',
    assign: '指派',
    regulate: '房间指令',
    load: '装载',
    global: '全局',
    cell: '逐格',
    entity: '随身',
    stock: '实物',
    int: '整数',
    bool: '布尔值',
    true: '是',
    false: '否',
    layers: '地面与随身图层',
    capacity: '独立库存上限',
    breach: 'T3 本体攻入',
    root: 'T4 隔离撤防',
    duel: '等距跨界对战',
    race: '同步争格',
  }),
)

const chinese: Record<string, string> = {
  Credit: '信用币',
  credit: '信用币',
  Chip: '芯片',
  Token: '词元',
  Host: '主机',
  DEBUG: '调试',
  tick: '时刻',
  HP: '耐久',
}

// The simulation stores event text for replay. Match only the known engine
// templates, including nested reasons, without altering the underlying record.
const formats = /%(?:02d|[dsvtw])/g
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const patterns = Object.entries({
  ...messages,
  '第%d课 %s': 'Lesson %d · %s',
  '创建%s': 'Create %s',
  '变量名称 · 当前格 %s': 'Variable name · selected cell %s',
  '下令 · %s': 'Order · %s',
  '隔离试跑 8 步 · %s (%d, %d) · 余额 %d · %s': 'Eight-step sandbox test · %s (%d, %d) · balance %d · %s',
  '仅放行 %s': 'Allow only %s',
  '%s · 副本': '%s · Copy',
  '%s ·  · %d 房 · %s / %s': '%s · %d rooms · %s / %s',
  '前往负熵点 %s': 'Moving to source %s',
  '已进入 %s': 'Entered %s',
  '%s 已登记，注册不发行货物': '%s registered. Registration issues no stock.',
  '%s 成功占位': '%s took the tile',
  '货物达到 %d 时回运，来源暂空且有货时提前返回':
    'Return when cargo reaches %d, or earlier with cargo if the source is empty.',
  '%s，通路和视线恢复': '%s, path and sight restored',
  '%s，已摧毁并释放占位': '%s, destroyed and cell freed',
  '%s，核心稳定度 %d → 0': '%s, core stability %d → 0',
})
  .filter(([key]) => key.includes('%') && !key.startsWith('隔离试跑 8 步 · %s %s'))
  .map(([key, value]) => {
    const parts = key.split(formats)
    const signal = parts.reduce((a, b) => (a.length >= b.length ? a : b))
    const args = key.match(formats)!
    const source = parts
      .map(
        (s, i) =>
          escape(s) +
          (!args[i]
            ? ''
            : args[i].endsWith('d')
              ? '(-?[0-9]+)'
              : args[i] === '%t'
                ? '(true|false)'
                : '(.+?)'),
      )
      .join('')
    return { signal, expression: new RegExp('^' + source + '$'), value }
  })
  .sort((a, b) => b.signal.length - a.signal.length)

const separators = /( · | → | \/ | \+ |、|，| = | ≥ | ≤ | > | < | 或 | 且 )/
const punctuation = new Map([
  ['、', ', '],
  ['，', ', '],
  [' 或 ', ' or '],
  [' 且 ', ' and '],
])
const han = /\p{Script=Han}/u
function english(s: string, depth: number): string {
  if (Object.hasOwn(messages, s)) return messages[s]
  const term = terms.get(s)
  if (term) return messages[term] ?? term
  if (depth >= 8) return s
  const next = (value: string) => english(value, depth + 1)
  // A debug trace embeds an entire event, whose reason can itself contain
  // coordinates, punctuation and more than one segment.
  const event =
    /^(t[0-9]+ #[0-9]+) (\S*) (.+?) · (.+) · ([0-9]+ Credit \/ [0-9]+ Token \/ [0-9]+ Chip)$/.exec(s)
  if (event) {
    const [, id, actor, action, reason, costs] = event
    return [id, next(actor), next(action)].filter(Boolean).join(' ') + ' · ' + next(reason) + ' · ' + costs
  }
  if (/^\(+[\p{Script=Han}]/u.test(s)) {
    return s.replace(/[\p{Script=Han}]+/gu, (part) => next(part))
  }
  if (han.test(s)) {
    for (const { signal, expression, value } of patterns) {
      if (!s.includes(signal)) continue
      const match = expression.exec(s)
      if (match) {
        let index = 0
        return value
          .replace(formats, () => next(match[++index]))
          .replace(/\b1 (room|card|cell|step|base)s\b/g, '1 $1')
      }
    }
  }
  if (s.includes(' · ')) return s.split(' · ').map(next).join(' · ')
  if (separators.test(s))
    return s
      .split(separators)
      .map((v, i) => (i % 2 ? (punctuation.get(v) ?? v) : next(v)))
      .join('')
  if (!han.test(s))
    return s
      .replace(/。/g, '.')
      .replace(/\bcredit\b/g, 'Credit')
      .replace(/\bDEBUG\b/g, 'Debug')
  if (s.startsWith('(') && s.endsWith(')')) return '(' + next(s.slice(1, -1)) + ')'
  // Composite stock, quantity and coordinate labels use space-separated parts.
  if (s.includes(' ')) return s.split(' ').map(next).join(' ')
  return s
}

function zh(s: string): string {
  const term = terms.get(s)
  if (term) return term
  if (s.startsWith('engine/')) return s
  if (s === 'DEBUG 调试中心') return '调试中心'
  return s
    .replace(/\b(Credit|credit|Token|Chip|Host|DEBUG|tick|HP)\b/g, (k) => chinese[k])
    .replace(/\b[a-zA-Z]+\b/g, (k) => terms.get(k) ?? k)
    .replace(/(主机|调试|信用币|芯片|词元) (?=[\p{Script=Han}])/gu, '$1')
    .replace(/([\p{Script=Han}]) (?=主机|调试|信用币|芯片|词元)/gu, '$1')
}

export function t(raw: string): string {
  const key = raw.trim()
  if (!key) return raw
  const text = language() === 'zh' ? zh(key) : english(key, 0)
  return raw.slice(0, raw.length - raw.trimStart().length) + text + raw.slice(raw.trimEnd().length)
}

const defaultWorlds = new Set(['初光群岛', '独立练习', '隔离试验', '群岛对抗', '远航', '同域远航'])
export function worldTitle(name: string): string {
  if (name.endsWith(' · 副本')) return worldTitle(name.slice(0, -5)) + local(' · 副本', ' · Copy')
  return defaultWorlds.has(name) ? t(name) : name
}
// Custom names may coincide with a localized action or a DSL identifier.
export const cardTitle = (card: Card) => (card.Owner && card.Source !== '模拟' ? card.Name : t(card.Name))
export const cardTextIsCustom = (card: Card) => ['玩家 API', '外部导入'].includes(card.Source)
