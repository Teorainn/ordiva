import { useEffect, useRef, useState } from 'react'
import {
  X,
  ArrowRight,
  MapPin,
  Download,
  Check,
  CircleHelp,
  Play,
  ShieldCheck,
  ArrowLeft,
  Copy,
} from './icons'
import { t, coordinates, ownerLabel } from './i18n/display'
import { usePlay, IconButton, Pair, Tip, Field, LanguageButton } from './context'
import type { Panel } from './context'
import { api, saveFile, evidence } from './net'
import type { Snapshot } from './types'
import { xy, stock, roomId, pad } from './types'
import { lessons } from './Rail'
import Workshop from './Workshop'
import Management from './Management'
import Debug from './Debug'

const names: Record<Panel, string> = {
  '': '',
  worlds: '世界与存档',
  network: '局域网联机',
  settings: '设置与退出',
  debug: '调试中心',
  checks: '图形化测试中心',
  logs: '事件与账本',
  production: '生产台',
  resources: '资源与配方',
  cards: '策略卡',
  send: '单位指令',
  defense: '本体防御',
  globals: '全局变量',
  entities: '实体定位',
  guide: '单房间教程',
  rules: '策略实验室',
  models: '模型与用量',
  variables: '变量与配方',
}
export const debugPanels: Panel[] = ['checks', 'rules', 'models', 'variables']
export function Export() {
  const { g, signal } = usePlay()
  const download = async () => {
    try {
      const report = await api<Snapshot>('report')
      saveFile(evidence(report), 'Ordiva-' + g.ID + '-' + g.Me.ID + '.json')
      signal({ OK: true, Message: '已导出当前身份可见的记录，不含密钥与邀请码' })
    } catch {
      signal({ OK: false, Message: '导出失败，请检查连接' })
    }
  }
  return (
    <button onClick={download}>
      <Download />
      导出记录
    </button>
  )
}
export function Clipboard({ value }: { value: string }) {
  const { signal } = usePlay()
  return (
    <IconButton
      label="复制"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          signal({ OK: true, Message: '已复制' })
        } catch {
          signal({ OK: false, Message: '浏览器未允许复制，请选中内容手动复制' })
        }
      }}
    >
      <Copy />
    </IconButton>
  )
}
function Logs() {
  const { g, open, select } = usePlay()
  const [filter, set] = useState('all'),
    [custom, filterBy] = useState('')
  const items = [...g.Events].reverse().filter(
    (e) =>
      (filter === 'all' ||
        (filter === 'failed' && !e.OK) ||
        (filter === 'cost' && (e.Fee > 0 || e.Token > 0 || e.Chip > 0)) ||
        e.Actor === filter) &&
      (!custom ||
        [e.Actor, e.Reason, e.Action, e.Rule]
          .map((v) => t(v || ''))
          .join(' ')
          .toLowerCase()
          .includes(custom.toLowerCase())),
  )
  return (
    <div className="stack">
      <div className="row wrap">
        <select className="flex" aria-label="事件筛选" value={filter} onChange={(e) => set(e.target.value)}>
          <option value="all">所有可见事件</option>
          <option value="failed">仅拒绝</option>
          <option value="cost">仅有消耗</option>
          {Object.values(g.Units).map((e) => (
            <option key={e.ID} value={e.ID}>
              {e.Name}
            </option>
          ))}
        </select>
        <input
          className="flex"
          aria-label="搜索账本"
          placeholder="搜索动作或原因"
          value={custom}
          onChange={(e) => filterBy(e.target.value)}
        />
        <Export />
      </div>
      <Tip>最近 100 条可见记录。展开查看变动前后。行动费已经计入余额变化，Token 和 Chip 各自记账。</Tip>
      {!items.length && <div className="empty">暂无匹配事件</div>}
      <div className="ledger">
        {items.map((e) => (
          <details key={e.Seq}>
            <summary>
              <span className="mono">#{e.Seq}</span>
              <span className={e.OK ? '' : 'warn'}>{e.Action}</span>
              <span className="explain">{e.Reason}</span>
              <small>
                {e.Fee ? '−' + e.Fee + ' Credit' : ''} {e.Token ? '−' + e.Token + ' Token' : ''}{' '}
                {e.Chip ? '−' + e.Chip + ' Chip' : ''}
                {e.TokenGrant ? '+' + e.TokenGrant + ' Token' : ''}{' '}
                {e.ChipGrant ? '+' + e.ChipGrant + ' Chip' : ''}
              </small>
            </summary>
            <div className="well">
              <Pair label="发生位置">
                <button
                  className="link"
                  onClick={() => {
                    select(e.At)
                    open('')
                  }}
                >
                  <MapPin />
                  {coordinates(g, e.At)}
                </button>
              </Pair>
              {g.Tick !== undefined && <Pair label="结算时刻">{e.Tick || 0}</Pair>}
              <Pair label="动作主体">{g.Units[e.Actor]?.Name || e.Actor || '系统'}</Pair>
              {e.Target && <Pair label="作用对象">{g.Units[e.Target]?.Name || e.Target}</Pair>}
              {e.Rule && (
                <Pair label="触发规则">
                  {g.Cards[e.Rule]?.Name || e.Rule} · {g.RuleVersion}
                </Pair>
              )}
              {e.Before && (
                <Pair label="主体">
                  {stock(e.Before)} → {stock(e.After)}
                </Pair>
              )}
              {e.OtherBefore && (
                <Pair label="对方">
                  {stock(e.OtherBefore)} → {stock(e.OtherAfter)}
                </Pair>
              )}
              <Pair label="Credit / Token / Chip">
                {e.Fee} / {e.Token} / {e.Chip}
              </Pair>
              {e.Request && (
                <Pair label="请求编号">
                  <code>{e.Request}</code>
                </Pair>
              )}
            </div>
          </details>
        ))}
      </div>
    </div>
  )
}
function Guide() {
  const { guide, lesson, open, setInspect } = usePlay()
  return (
    <div className="stack">
      <Tip>示范可以直接运行，也可按任意顺序练习。重开会生成独立存档，原演练保留。</Tip>
      {lessons.map((l, i) => (
        <button
          key={i}
          onClick={() => {
            lesson(i)
            setInspect(false)
            open('')
          }}
          className={'row list-choice ' + (guide === i ? 'selected' : '')}
        >
          <span className="mono">{pad(i + 1)}</span>
          <div className="flex">
            <h4>{l.title}</h4>
            <p>{l.body}</p>
          </div>
          {guide === i ? <Check /> : <ArrowRight />}
        </button>
      ))}
      <button className="primary" onClick={() => open('worlds')}>
        <Play />
        新建单房间演练
      </button>
    </div>
  )
}
function Locate() {
  const { g, open, select } = usePlay()
  const [only, set] = useState(false)
  return (
    <div className="stack">
      <Field label="可见实体">
        <select value={only ? 'me' : 'all'} onChange={(e) => set(e.target.value === 'me')}>
          <option value="all">全部可见实体</option>
          <option value="me">只看己方</option>
        </select>
      </Field>
      {Object.values(g.Units)
        .filter((e) => !only || e.Owner === g.Me.ID)
        .map((e) => (
          <button
            className="row list-choice"
            key={e.ID}
            onClick={() => {
              select(e.At, e.ID)
              open('')
            }}
          >
            <b className="badge">{e.Level}</b>
            <div className="flex">
              <h4>{e.Name}</h4>
              <p>
                房间 {pad(roomId(g, e.At) + 1)} · {coordinates(g, e.At)} ·{' '}
                {e.Owner === g.Me.ID ? '己方' : ownerLabel(g, e.Owner)} {e.Hint}
              </p>
            </div>
            <MapPin />
          </button>
        ))}
    </div>
  )
}
function Globals() {
  const { g, open, select } = usePlay()
  return (
    <div className="stack">
      <div className="well">
        <h3 className="row">
          <ShieldCheck />
          底层时间 · 只读
        </h3>
        <Pair label="tick">{g.Tick ?? '拒绝访问'}</Pair>
        {g.Clock && (
          <>
            <Pair label="唯一 T1V 地址">{g.Clock.ID}</Pair>
            <Pair label="绑定 T1">{g.Clock.Rule}</Pair>
            <button
              className="link"
              onClick={() => {
                select(g.Clock!.At)
                open('')
              }}
            >
              <MapPin />
              引用位置 {coordinates(g, g.Clock.At)}
            </button>
          </>
        )}
        <Tip>所有格子通过同一个引用读时。世界策略无权改写底层时钟。</Tip>
      </div>
      <div className="well">
        <h3>世界全局值</h3>
        {Object.entries(g.Globals).map(([k, v]) => (
          <Pair label={k + ' · ' + g.Defs[k]?.Owner} key={k}>
            {v}
          </Pair>
        ))}
        <Pair label="世界尺寸">
          {g.Width} × {g.Height}
        </Pair>
        <Pair label="世界原点">T4 {xy({ X: 0, Y: 0 })}</Pair>
        <Pair label="房间尺寸">
          {g.Side} × {g.Side}
        </Pair>
        <Tip>
          房间局部坐标从 −7 到 7，中心为 (0,
          0)。房心的世界坐标加上局部坐标，就是该格的世界坐标。每格只容纳一个 T2。
        </Tip>
        <Pair label="规则版本">{g.RuleVersion}</Pair>
      </div>
    </div>
  )
}
export default function Dialogs() {
  const { panel, open, g, pick } = usePlay()
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (!pick) dialog.current?.focus()
  }, [pick])
  const debugChild = debugPanels.includes(panel)
  return (
    <dialog
      open
      tabIndex={-1}
      aria-modal="true"
      aria-label={names[panel]}
      ref={dialog}
      className={'dialog dlg-' + panel}
      onCancel={(e) => {
        e.preventDefault()
        open('')
      }}
      onClick={(e) => {
        if (e.target === dialog.current) open('')
      }}
    >
      <div className="dialog-card">
        <div className="dialog-head">
          {debugChild && g.View.Debug && (
            <IconButton label="返回调试中心" onClick={() => open('debug')}>
              <ArrowLeft />
            </IconButton>
          )}
          <h2>{names[panel]}</h2>
          <span className="toolgap" />
          {g.View.Debug && <b className="badge">DEBUG · {g.Me.Name}</b>}
          {g.Mode === 'tutorial' && !['guide', 'debug'].includes(panel) && (
            <IconButton label="教程目录" onClick={() => open('guide')}>
              <CircleHelp />
            </IconButton>
          )}
          <LanguageButton />
          <IconButton label="关闭窗口" onClick={() => open('')}>
            <X />
          </IconButton>
        </div>
        <div className="dialog-scroll">
          {panel === 'logs' ? (
            <Logs />
          ) : panel === 'entities' ? (
            <Locate />
          ) : panel === 'globals' ? (
            <Globals />
          ) : panel === 'guide' ? (
            <Guide />
          ) : panel === 'worlds' || panel === 'settings' || panel === 'network' ? (
            <Management />
          ) : debugChild || panel === 'debug' ? (
            <Debug />
          ) : (
            <Workshop />
          )}
        </div>
      </div>
    </dialog>
  )
}
