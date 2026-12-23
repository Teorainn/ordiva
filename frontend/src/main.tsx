import { useState, useEffect, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ChevronDown,
  Box,
  Settings2,
  Layers2,
  CircuitBoard,
  AlertTriangle,
  Check,
  RotateCw,
  WifiOff,
  Signal,
  FlaskConical,
  Menu,
  Bookmark,
  Network,
  Diamond,
  Boxes,
  X,
  ArrowRight,
  ArrowUpRight,
} from './icons'
import { useServer, standalone } from './net'
import type { Panel, Play, Selection } from './context'
import { worldTitle } from './i18n/display'
import { useLanguage } from './language'
import { GameContext, IconButton, LanguageButton } from './context'
import { eq, center, owned, pad, roomId, modes } from './types'
import type { Snapshot, Pos } from './types'
import MapView from './MapView'
import Rail, { lessons } from './Rail'
import './style.css'

const Dialogs = lazy(() => import('./Dialogs'))
function Logo() {
  return (
    <div className="wordmark">
      <img src="/mark.svg" alt="" />
      <span>Ordiva</span>
    </div>
  )
}
type Net = ReturnType<typeof useServer>
function GameUI({ client, snap }: { client: Net; snap: Snapshot }) {
  const { working, run, status, feedback, setFeedback, pending, retry, leave } = client
  const g = snap.Game
  const initial = owned(g).find((e) => e.Level === 'T2') || owned(g).find((e) => e.Level === 'T3')
  const [selection, setSelection] = useState<Selection>({
    at: initial?.At || center(g, 0),
    id: initial?.ID,
  })
  const [inspect, setInspect] = useState(!['tutorial', 'practice'].includes(g.Mode))
  const [panel, open] = useState<Panel>('')
  const [pick, setPick] = useState<Play['pick']>()
  const [target, setTarget] = useState<Pos>()
  const [world, setWorld] = useState(false),
    [whichLayer, setLayer] = useState(''),
    [inventory, setInventory] = useState(false)
  const [guide, lesson] = useState(() => {
    const saved = sessionStorage.getItem('guide-v2:' + g.ID)
    if (saved !== null && /^\d+$/.test(saved) && Number(saved) <= lessons.length) return Number(saved)
    // Preserve the current lesson (including the end screen) in v0.1.0 sessions.
    const old = sessionStorage.getItem('guide' + g.ID)
    if (old !== null && /^[0-9]$/.test(old)) return [0, 1, 2, 3, 4, 6, 5, 8, 9, 10][Number(old)]
    return g.Mode === 'practice' ? lessons.length - 1 : 0
  })
  const [menu, show] = useState(false)
  const unit = selection.id ? g.Units[selection.id] : undefined
  const focus = unit?.At || selection.at
  const room = roomId(g, focus)
  const home =
    (unit?.Home && g.Units[unit.Home]?.Owner === g.Me.ID ? g.Units[unit.Home] : undefined) ||
    (g.Rooms[room]?.Mine ? g.Units[g.Rooms[room].Core] : undefined) ||
    owned(g).find((e) => e.Level === 'T3')
  const layer = g.Defs[whichLayer] ? whichLayer : ''
  const select = (p: Pos, id?: string, details = true) => {
    const u = id ? g.Units[id] : Object.values(g.Units).find((e) => eq(e.At, p))
    setSelection({ id: id || u?.ID, at: p })
    setWorld(false)
    setInspect(details)
  }
  const changeRoom = (id: number) => {
    const h = g.Units[g.Rooms[id].Core]
    select(h?.At ?? center(g, id), h?.ID, true)
  }
  useEffect(() => {
    sessionStorage.setItem('guide-v2:' + g.ID, String(guide))
  }, [guide, g.ID])
  useEffect(() => {
    if (!layer && whichLayer) setLayer('')
  }, [layer, whichLayer])
  useEffect(() => {
    const fn = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (pick) setPick(undefined)
        else if (panel) open('')
        else if (menu) show(false)
        else if (world) setWorld(false)
        else if (g.Mode === 'tutorial') setInspect(false)
      }
      if (e.code === 'Space' && !panel && !menu && snap.Host && g.Sandbox && e.target === document.body) {
        e.preventDefault()
        void run({ Op: snap.Running ? 'pause' : 'play' })
      }
    }
    window.addEventListener('keydown', fn)
    return () => window.removeEventListener('keydown', fn)
  }, [menu, panel, pick, world, snap.Running, g.Sandbox, run, g.Mode, snap.Host])
  const choose = (name?: string, cb?: (p: Pos) => void) => {
    setWorld(false)
    setPick(name && cb ? { name, cb } : undefined)
  }
  const value: Play = {
    g,
    snap,
    run,
    working,
    guide,
    lesson,
    room,
    changeRoom,
    unit,
    focus,
    home,
    select,
    inspect,
    setInspect,
    world,
    setWorld,
    layer,
    setLayer,
    inventory,
    setInventory,
    panel,
    open,
    signal: setFeedback,
    leave,
    pick,
    choose,
    target,
    setTarget,
  }
  const recent = g.Events[g.Events.length - 1]
  const title = g.Mode === 'tutorial' || g.Mode === 'practice'
  const debug = async () => {
    if (!g.View.Debug) {
      const res = await run({ Op: 'viewer' }, { Viewer: { ...g.View, Debug: true } })
      if (!res.OK) return
    }
    open('debug')
  }
  return (
    <GameContext.Provider value={value}>
      <main className="shell">
        <div style={{ display: 'contents' }} inert={!!panel && !pick}>
          <header className="bar">
            <button className="brand" onClick={() => open('worlds')} aria-label="Ordiva 世界管理">
              <Logo />
            </button>
            <div className="vertical" />
            <button className="title-btn" onClick={() => open(snap.Host ? 'worlds' : 'network')}>
              <span translate="no">{worldTitle(g.Name)}</span>
              <b>{modes[g.Mode]}</b>
              <ChevronDown />
            </button>
            <span className="toolgap" />
            <button
              className="currency"
              title="当前生产点本地余额"
              onClick={() => {
                if (home) select(home.At, home.ID)
              }}
            >
              <Diamond className="gold" fill="currentColor" />
              <strong>{home?.Bag?.credit ?? 0}</strong>
              <span>Credit</span>
            </button>
            <button className="currency" title="生成与修改决策卡 · Token" onClick={() => open('cards')}>
              <Layers2 className="purple" />
              <strong>{g.Me.Token}</strong>
              <span>Token</span>
            </button>
            <button className="currency" title="装载决策卡 · Chip" onClick={() => open('cards')}>
              <CircuitBoard className="chip-icon" />
              <strong>{g.Me.Chip}</strong>
              <span>Chip</span>
            </button>
            <div className="vertical" />
            <LanguageButton />
            <div className="desktop-actions">
              {snap.Host && (
                <IconButton label="世界与存档" onClick={() => open('worlds')}>
                  <Bookmark />
                </IconButton>
              )}
              {!standalone && (
                <IconButton
                  label="局域网联机"
                  onClick={() => open('network')}
                  cls={snap.Lobby ? 'highlight' : ''}
                >
                  <Network />
                </IconButton>
              )}
              {snap.Host && (
                <IconButton label="DEBUG 调试中心" onClick={debug} cls={g.View.Debug ? 'highlight' : ''}>
                  <FlaskConical />
                </IconButton>
              )}
              <IconButton label="设置与退出" onClick={() => open('settings')}>
                <Settings2 />
              </IconButton>
            </div>
            <IconButton label="打开菜单" cls="mobile-actions" onClick={() => show(!menu)}>
              <Menu />
            </IconButton>
            {menu && (
              <div className="popover mainmenu">
                {snap.Host && (
                  <button
                    onClick={() => {
                      show(false)
                      open('worlds')
                    }}
                  >
                    <Bookmark />
                    世界与存档
                  </button>
                )}
                {!standalone && (
                  <button
                    onClick={() => {
                      show(false)
                      open('network')
                    }}
                  >
                    <Network />
                    局域网联机
                  </button>
                )}
                {snap.Host && (
                  <button
                    onClick={() => {
                      show(false)
                      void debug()
                    }}
                  >
                    <FlaskConical />
                    调试中心
                  </button>
                )}
                <button
                  onClick={() => {
                    show(false)
                    open('settings')
                  }}
                >
                  <Settings2 />
                  设置与退出
                </button>
              </div>
            )}
          </header>
          <MapView />
          <Rail />
          <footer>
            <button className="ticker" onClick={() => open('logs')}>
              <span className="feed-title">
                <Box />
                事件
              </span>
              {recent && (
                <>
                  <span className="mono">#{pad(recent.Seq)}</span>
                  <b className={!recent.OK ? 'warn' : ''}>{recent.Action}</b>
                  <span className="ellipsis">{recent.Reason}</span>
                </>
              )}
              <ArrowUpRight />
            </button>
            <button className="connect" onClick={() => open(standalone ? 'settings' : 'network')}>
              {status === 'online' ? <Signal /> : <WifiOff />}
              <span>
                {status !== 'online'
                  ? '正在重连'
                  : snap.Lobby
                    ? snap.Lobby.LocalOnly
                      ? '同机预检'
                      : '局域网'
                    : title
                      ? '本机演练'
                      : '本机世界'}
              </span>
              <i /> {g.Me.Name}
              {g.View.Debug && ' · DEBUG'}
            </button>
          </footer>
        </div>
        {!!snap.Backlog && <div className="banner">正在恢复离线进度，尚余 {snap.Backlog} 步</div>}
        {status === 'offline' && (
          <div className="banner">
            连接中断，正在重连。地图显示最后一次已确认的状态。
            <button onClick={() => location.reload()}>重新加入</button>
          </div>
        )}
        {pending && (
          <div className="banner warn">
            上次请求尚未收到回执{' '}
            <button onClick={retry} disabled={working}>
              核对并重试
            </button>
          </div>
        )}
        {snap.Error && <div className="banner warn">{snap.Error}</div>}
        {panel && (
          <div style={{ display: pick ? 'none' : 'contents' }}>
            <Suspense fallback={<div className="banner">正在打开…</div>}>
              <Dialogs key={panel} />
            </Suspense>
          </div>
        )}
        {feedback && (
          <div className={'toast ' + (feedback.OK ? 'ok' : 'err')} role="status">
            {feedback.OK ? <Check /> : <AlertTriangle />}
            <span>{feedback.Message}</span>
            <IconButton label="关闭提示" onClick={() => setFeedback(undefined)}>
              <X />
            </IconButton>
          </div>
        )}
      </main>
    </GameContext.Provider>
  )
}
function App() {
  useLanguage()
  const client = useServer()
  const { state, status, join, feedback } = client
  const [code, setCode] = useState('')
  if (state) return <GameUI client={client} snap={state} key={state.Game.ID + state.Game.Me.ID} />
  return (
    <main className="splash">
      <div className="auth">
        <div className="row">
          <Logo />
          <span className="toolgap" />
          <LanguageButton />
        </div>
        {status === 'ended' ? (
          <>
            <h2>世界已保存</h2>
            <p>{standalone ? '刷新页面可继续本机存档。' : 'Host 已关闭。下次双击 Ordiva 打开存档。'}</p>
          </>
        ) : status === 'join' ? (
          <>
            <h2>加入局域网世界</h2>
            <p>输入主机分享的席位邀请码。若你是主机，请双击 Ordiva 打开本机控制台。</p>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (!code.trim()) return
                void join(code.trim())
                setCode('')
              }}
            >
              <input
                aria-label="席位邀请码"
                autoComplete="off"
                spellCheck={false}
                value={code}
                placeholder="输入邀请码"
                onChange={(e) => setCode(e.target.value)}
              />
              <button className="primary" disabled={!code.trim()}>
                加入世界 <ArrowRight />
              </button>
            </form>
            {feedback && <p className="warn">{feedback.Message}</p>}
          </>
        ) : status === 'storage' ? (
          <>
            <h2>无法使用浏览器存储</h2>
            <p>请允许此页面保存本机数据，检查可用空间后重新打开游戏。</p>
          </>
        ) : status === 'offline' ? (
          <>
            <h2>暂时无法连接主机</h2>
            <p>{standalone ? feedback?.Message : '请确认 Host 已运行且仍在同一网络。'}</p>
            <button onClick={() => location.reload()}>
              <RotateCw />
              重新连接
            </button>
          </>
        ) : (
          <p className="row">
            <Boxes />
            正在恢复群岛…
          </p>
        )}
      </div>
    </main>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
