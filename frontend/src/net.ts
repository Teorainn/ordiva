import { useCallback, useEffect, useRef, useState } from 'react'
import type { Cmd, More, Result, Snapshot } from './types'

declare global {
  interface Window {
    ordivaWeb?: Promise<{ key: string; error?: never } | { error: string; key?: never }>
    ordivaRequest: (path: string, body: string, done: (status: number, data: string) => void) => void
  }
}
export const standalone = Boolean(window.ordivaWeb)

export const nonce = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(14)), (n) => n.toString(16).padStart(2, '0')).join('')
const sid = standalone ? 'ordiva.web.session' : 'ordiva.session'
// Some browsers throw even when reading window.localStorage. Never send
// a request if the retry journal or seat credentials cannot be persisted.
let device = '',
  token = '',
  storageReady = false
try {
  device = localStorage.getItem('ordiva.device') || nonce()
  localStorage.setItem('ordiva.device', device)
  token = standalone ? '' : localStorage.getItem(sid) || ''
  sessionStorage.getItem(sid)
  storageReady = true
} catch {
  token = ''
}
let bootstrap = standalone ? null : new URLSearchParams(location.hash.slice(1)).get('host')
if (bootstrap) history.replaceState({}, '', location.pathname)
const pendingKey = () => (standalone ? sid + '.retry' : sid + '.retry.' + token.slice(0, 12))
const remember = (key: string) => {
  if (!key && token) {
    sessionStorage.removeItem(pendingKey())
    sessionStorage.removeItem(traceKey())
  }
  token = key
  if (standalone) return
  if (key) localStorage.setItem(sid, key)
  else localStorage.removeItem(sid)
}
type JournalEntry = {
  At: string
  World: string
  Session: string
  Player: string
  State: string
  ID?: string
  Op?: string
  Seq?: number
  Fee?: number
  Token?: number
  Chip?: number
}
const traceKey = () => sid + '.receipts.' + token.slice(0, 12)
function trace(): JournalEntry[] {
  try {
    return JSON.parse(sessionStorage.getItem(traceKey()) || '[]')
  } catch {
    return []
  }
}
export function evidence(snap: Snapshot) {
  const { Game: g, Session } = snap
  const entries = trace().filter((t) => t.World === g.ID && t.Session === Session && t.Player === g.Me.ID)
  const end = new Date().toISOString()
  return {
    Exported: end,
    Range: {
      FirstRecorded: entries[0]?.At || end,
      LastRecorded: end,
      FromTick: g.Tick === undefined ? undefined : (g.Events[0]?.Tick ?? 0),
      ToTick: g.Tick,
    },
    ClientActions: entries,
    ...snap,
  }
}
// The local trail intentionally omits the request body, goals, addresses,
// connection secrets and private observations. Only the matching seat sees it.
function note(snap: Snapshot | undefined, State: string, body?: { ID: string; Cmd: Cmd }, res?: Result) {
  if (!snap || !token) return
  const entry: JournalEntry = {
    At: new Date().toISOString(),
    World: snap.Game.ID,
    Session: snap.Session,
    Player: snap.Game.Me.ID,
    State,
    ID: body?.ID,
    Op: body?.Cmd.Op,
    Seq: res?.Seq,
    Fee: res?.Cost,
    Token: res?.Token,
    Chip: res?.Chip,
  }
  const items = trace().slice(-63)
  items.push(entry)
  try {
    sessionStorage.setItem(traceKey(), JSON.stringify(items))
  } catch {
    /* The server remains authoritative on devices with full storage. */
  }
}
class Rejected extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}
export async function api<T>(path: string, body?: unknown): Promise<T> {
  if (standalone) {
    const [status, data] = await new Promise<[number, string]>((resolve) =>
      window.ordivaRequest(path, body === undefined ? '' : JSON.stringify(body), (code, value) =>
        resolve([code, value]),
      ),
    )
    const value = JSON.parse(data)
    if (status !== 200) throw new Rejected(status, value.Message || '操作失败')
    return value as T
  }
  const resp = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(14000),
    cache: 'no-store',
  })
  const value = await resp.json()
  if (!resp.ok) throw new Rejected(resp.status, value.Message || '连接失效')
  return value as T
}
export function saveFile(data: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const el = document.createElement('a')
  el.href = url
  el.download = name
  el.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}
export function useServer() {
  const [state, setState] = useState<Snapshot>()
  const [status, setStatus] = useState<'loading' | 'online' | 'offline' | 'join' | 'ended' | 'storage'>(
    'loading',
  )
  const [feedback, setFeedback] = useState<Result>()
  const [working, setWorking] = useState(false)
  const [connection, setConnection] = useState(0)
  const [pending, setPending] = useState(storageReady && !!sessionStorage.getItem(pendingKey()))
  const dirty = useRef(0),
    busy = useRef(false),
    latest = useRef<Snapshot | undefined>(undefined),
    wasOffline = useRef(false)
  const disconnect = useCallback((message: string) => {
    ++dirty.current
    latest.current = undefined
    wasOffline.current = false
    remember('')
    setState(undefined)
    setPending(false)
    setStatus('join')
    setFeedback({ OK: false, Message: message })
  }, [])
  const change = useCallback(() => setConnection((n) => n + 1), [])
  const join = useCallback(
    async (code: string) => {
      try {
        const result = await api<{ Key: string }>('join', { Code: code, Device: device })
        remember(result.Key)
        setStatus('loading')
        setPending(!!sessionStorage.getItem(pendingKey()))
        setFeedback(undefined)
        change()
      } catch (e) {
        setFeedback({
          OK: false,
          Message: e instanceof Rejected ? e.message : '无法连接主机，请检查局域网地址',
        })
        setStatus('join')
      }
    },
    [change],
  )
  const refresh = useCallback(async () => {
    if (!token) return
    const n = ++dirty.current
    try {
      const data = await api<Snapshot>('state')
      if (n !== dirty.current) return
      if (
        !latest.current ||
        latest.current.Session !== data.Session ||
        latest.current.Game.ID !== data.Game.ID ||
        latest.current.Game.Me.ID !== data.Game.Me.ID
      )
        note(data, '进入')
      else if (wasOffline.current) note(data, '重连')
      wasOffline.current = false
      latest.current = data
      setState(data)
      setStatus('online')
    } catch (e) {
      if (n !== dirty.current) return
      if (e instanceof Rejected && e.status === 401) {
        disconnect('会话已经结束或席位已重发，请向 Host 获取新的加入信息。')
        return
      }
      if (!wasOffline.current) note(latest.current, '离线')
      wasOffline.current = true
      setStatus('offline')
    }
  }, [disconnect])
  useEffect(() => {
    if (!storageReady) {
      setStatus('storage')
      return
    }
    if (window.ordivaWeb) {
      let closed = false
      let timer = 0
      void window.ordivaWeb.then((ready) => {
        if (closed) return
        if (!ready.key) {
          setFeedback({ OK: false, Message: ready.error || '无法加载存档' })
          setStatus('offline')
          return
        }
        remember(ready.key)
        const poll = async () => {
          if (closed || !token) return
          if (!latest.current || latest.current.Running || latest.current.Backlog) await refresh()
          if (!closed && token) timer = window.setTimeout(poll, 250)
        }
        void poll()
      })
      return () => {
        closed = true
        clearTimeout(timer)
      }
    }
    if (bootstrap) {
      const code = bootstrap
      bootstrap = null
      void join(code)
      return
    }
    if (!token) {
      setStatus('join')
      return
    }
    let disposed = false
    let socket: WebSocket | undefined
    let timer = 0
    const subscribe = () => {
      if (disposed || !token) return
      socket = new WebSocket(
        (location.protocol === 'https:' ? 'wss' : 'ws') + '://' + location.host + '/api/stream',
      )
      socket.onopen = () => {
        if (socket?.readyState === 1) socket.send(token)
      }
      socket.onmessage = (e) => {
        if (disposed || !token) return
        if (e.data === 'end') {
          disconnect('Host 已结束会话或重发席位。请使用新地址和邀请码重新加入。')
          return
        }
        if (e.data === 'changed') void refresh()
      }
      socket.onclose = () => {
        if (!disposed && token) {
          if (!wasOffline.current) note(latest.current, '离线')
          wasOffline.current = true
          setStatus('offline')
          timer = window.setTimeout(subscribe, 1800)
        }
      }
    }
    void refresh()
    subscribe()
    const handshake = window.setInterval(() => {
      if (!disposed && token) void refresh()
    }, 12000)
    return () => {
      disposed = true
      clearInterval(handshake)
      clearTimeout(timer)
      socket?.close()
    }
  }, [join, refresh, connection, disconnect])
  const submit = useCallback(
    async (body: { Cmd: Cmd; ID: string; World: string } & More): Promise<Result> => {
      if (busy.current) return { OK: false, Message: '等待上一次请求完成' }
      const key = pendingKey()
      if (sessionStorage.getItem(key) && JSON.parse(sessionStorage.getItem(key)!).ID !== body.ID) {
        const x = { OK: false, Message: '请先核对上次断线的回执' }
        setFeedback(x)
        return x
      }
      busy.current = true
      setWorking(true)
      const journal = ![
        'open',
        'create',
        'copy',
        'reset',
        'restore',
        'startLAN',
        'endLAN',
        'renewLAN',
        'viewer',
      ].includes(body.Cmd.Op)
      const view = latest.current
      if (journal) {
        note(view, sessionStorage.getItem(key) ? '重试' : '发送', body)
        try {
          sessionStorage.setItem(key, JSON.stringify(body))
        } catch {
          const res = { OK: false, Message: '浏览器没有空间保存待核对的请求。请释放存储空间后再发送。' }
          busy.current = false
          setWorking(false)
          setFeedback(res)
          return res
        }
      }
      try {
        const result = await api<Result>('action', body)
        if (journal) {
          sessionStorage.removeItem(key)
          setPending(false)
          note(view, result.Queued ? '已提交' : result.OK ? '已确认' : '拒绝', body, result)
        }
        setFeedback(result)
        await refresh()
        return result
      } catch (e) {
        const result = {
          OK: false,
          Message:
            e instanceof Rejected
              ? e.message
              : journal
                ? '回执中断。重新连接后请核对这笔请求。'
                : '连接中断，请核对当前存档和连接状态。',
        }
        if (e instanceof Rejected && e.status === 401) {
          disconnect('会话已结束，请向 Host 核对原席位。')
          return result
        }
        if (journal) {
          setPending(true)
          note(view, '回执中断', body)
        }
        setFeedback(result)
        return result
      } finally {
        busy.current = false
        setWorking(false)
      }
    },
    [refresh, disconnect],
  )
  const run = useCallback(
    (c: Cmd, more?: More) => submit({ ID: nonce(), World: state?.Game.ID || '', Cmd: c, ...more }),
    [state?.Game.ID, submit],
  )
  const retry = useCallback(() => {
    const item = sessionStorage.getItem(pendingKey())
    if (item) void submit(JSON.parse(item))
  }, [submit])
  const leave = async (stop = false) => {
    try {
      const res = await api<Result>(stop ? 'stop' : 'leave', {})
      if (res.OK) {
        disconnect('已退出席位。再次加入时，请向 Host 索取新的邀请码。')
        if (stop) setStatus('ended')
      }
    } catch {
      setFeedback({ OK: false, Message: '请检查连接状态' })
    }
  }
  useEffect(() => {
    if (!feedback || status === 'join' || (standalone && status === 'offline')) return
    const n = setTimeout(() => setFeedback(undefined), feedback.OK ? 3000 : 7500)
    return () => clearTimeout(n)
  }, [feedback, status])
  return { state, status, working, feedback, setFeedback, join, run, leave, refresh, pending, retry }
}
