import { useState, useEffect, useRef, useLayoutEffect } from 'react'
import type { PointerEvent } from 'react'
import {
  Grid2X2,
  Map as MapIcon,
  Layers3,
  ChevronDown,
  Check,
  Plus,
  Minus,
  LocateFixed,
  Eye,
  EyeOff,
  Clock3,
  Pause,
  Play,
  StepForward,
  Globe2,
  X,
  Diamond,
  Hexagon,
  Boxes,
  Waypoints,
  Focus,
} from './icons'
import { local } from './language'
import { coordinates, t } from './i18n/display'
import { IconButton, usePlay } from './context'
import { at, idx, inside, roomId, center, tileValues, xy, posKey, pad, eq, dist } from './types'
import type { Pos } from './types'
import { A, type Dot } from './paint'
import { camera, included, startScene, quantity, trainingUnit } from './scene'
import type { Camera, Picture } from './scene'

export default function MapView() {
  const {
    g,
    snap,
    room,
    changeRoom,
    unit,
    focus,
    select,
    world,
    setWorld,
    run,
    layer,
    setLayer,
    inventory,
    setInventory,
    open,
    pick,
    choose,
  } = usePlay()
  const count = Object.values(g.Units).filter(
    (u) => u.Level === 'T2' && u.Owner === g.Me.ID && dist(u.At, focus) < g.Width + g.Height,
  ).length
  const box = useRef<HTMLDivElement>(null),
    paper = useRef<HTMLCanvasElement>(null)
  const [{ w, h }, resize] = useState({ w: 0, h: 0 })
  const [pan, move] = useState<Dot>([0, 0]),
    [zoom, scale] = useState(1)
  const [hover, point] = useState<Pos>(),
    [error, setError] = useState(false)
  const [menu, drop] = useState(false),
    [labels, labelsOn] = useState(true)
  const drag = useRef<{ x: number; y: number; offset: Dot; moved: boolean } | null>(null)
  const cam: Camera = { room, world, w, h, zoom, pan }
  const picture = useRef<Picture>({ game: g, cam, layer, inventory, labels })
  picture.current = { game: g, cam, focus, actor: unit, hover, layer, inventory, labels }
  const { to, from, s } = camera(g, cam)
  // Adjacent room centres differ by this many horizontal pixels. Zoom and
  // the shape of the world both affect the space available for labels.
  const spacing = A * s * g.Side
  const density = spacing < 55 ? 'badge' : spacing < 94 ? 'small' : spacing < 146 ? 'compact' : 'full'
  const short = density === 'badge' || density === 'small'
  const restore = () => {
    move([0, 0])
    scale(1)
    point(undefined)
  }
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([e]) =>
      resize({ w: Math.round(e.contentRect.width), h: Math.round(e.contentRect.height) }),
    )
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  useEffect(() => {
    restore()
  }, [room, world, g.ID])
  useEffect(() => {
    let destroy: (() => void) | undefined,
      disposed = false
    startScene(paper.current!, () => picture.current)
      .then((fn) => {
        if (disposed) fn()
        else destroy = fn
      })
      .catch((err) => {
        console.error(err)
        setError(true)
      })
    return () => {
      disposed = true
      destroy?.()
    }
  }, [])
  useEffect(() => {
    const cv = paper.current!
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const v = picture.current.cam
      const Z = Math.min(3.5, Math.max(0.68, v.zoom * Math.exp(-e.deltaY * 0.0014)))
      const r = cv.getBoundingClientRect(),
        a = e.clientX - r.left - v.w / 2,
        b = e.clientY - r.top - v.h * 0.49
      const px = a - ((a - v.pan[0]) * Z) / v.zoom,
        py = b - ((b - v.pan[1]) * Z) / v.zoom
      move([px, py])
      scale(Z)
    }
    cv.addEventListener('wheel', wheel, { passive: false })
    return () => cv.removeEventListener('wheel', wheel)
  }, [])
  const getPos = (e: PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    return from(e.clientX - r.left, e.clientY - r.top)
  }
  const trainees = Object.values(g.Units).filter((e) => trainingUnit(e) && included(g, cam, e.At))
  const click = (p: Pos, id?: string) => {
    if (pick) {
      pick.cb(p)
      choose()
      return
    }
    if (world) {
      changeRoom(roomId(g, p))
      setWorld(false)
      return
    }
    select(p, id ?? trainees.find((e) => eq(e.At, p))?.ID, true)
  }
  const pointerMove = (e: PointerEvent<HTMLCanvasElement>) => {
    const d = drag.current
    if (d) {
      const dx = e.clientX - d.x,
        dy = e.clientY - d.y
      if (d.moved || Math.hypot(dx, dy) > 5) {
        d.moved = true
        move([
          Math.max(-w * zoom * 0.66, Math.min(w * zoom * 0.66, d.offset[0] + dx)),
          Math.max(-h * zoom * 0.68, Math.min(h * zoom * 0.68, d.offset[1] + dy)),
        ])
        point(undefined)
        return
      }
    }
    const p = getPos(e)
    if (!eq(p, hover)) point(p)
  }
  const setZoom = (delta: number) => scale((z) => Math.max(0.68, Math.min(3.5, z + delta)))
  const layerList = tileValues(g)
  const isStock = g.Defs[layer]?.Scope === 'stock'
  const known = Object.keys(g.Cells).length
  const hoverText = (p: Pos) => {
    if (!inside(g, p)) return ''
    const d = g.Cells[idx(g, p)]
    if (!d) return '视野以外'
    if (layer) return layer + ' ' + (quantity(g, p, layer, inventory) ?? '未知')
    const n = Object.values(g.Units)
      .filter((e) => eq(e.At, p))
      .map((e) => e.Name)
    if (d['障碍耐久']) n.push('障碍 · ' + d['障碍耐久'])
    if (d['负熵点']) n.push('负熵点 · ' + (d.credit || 0))
    return n.join(' / ') || '草地'
  }
  const [hx, hy] = hover ? to(hover) : [0, 0]
  const step = (op: string, n?: number) => void run({ Op: op, Amount: n })
  return (
    <section className="map" ref={box} aria-label="群岛地图">
      <canvas
        ref={paper}
        tabIndex={0}
        aria-label={world ? '世界地图，点选房间' : '房间地块，可拖动、滚轮缩放或用方向键选择'}
        onPointerDown={(e) => {
          drop(false)
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture(e.pointerId)
          drag.current = { x: e.clientX, y: e.clientY, offset: pan, moved: false }
        }}
        onPointerMove={pointerMove}
        onPointerLeave={() => point(undefined)}
        onPointerUp={(e) => {
          const p = getPos(e)
          if (!drag.current?.moved && p && drag.current) click(p)
          drag.current = null
        }}
        onPointerCancel={() => {
          drag.current = null
        }}
        onKeyDown={(e) => {
          const dir: Record<string, Dot> = {
            ArrowUp: [0, -1],
            ArrowDown: [0, 1],
            ArrowRight: [1, 0],
            ArrowLeft: [-1, 0],
          }
          if (e.key === 'Enter') {
            click(hover || focus)
            return
          }
          if (!dir[e.key]) return
          e.preventDefault()
          const [dx, dy] = dir[e.key]
          const p = { X: (hover || focus).X + dx, Y: (hover || focus).Y + dy }
          if (included(g, cam, p)) point(p)
        }}
      />
      {error && <div className="map-error">地图初始化失败，请重新打开存档</div>}
      {w > 0 && h > 0 && labels && !world && !layer && !pick && (
        <>
          {Object.values(g.Units)
            .filter((e) => included(g, cam, e.At) && e.Kind === 'core')
            .map((e) => {
              const [x, y] = to(e.At)
              return (
                <button
                  key={e.ID}
                  className={'pin core ' + (e.Disabled ? 'danger' : '')}
                  style={{ left: x, top: y - 92 * s }}
                  onClick={() => click(e.At, e.ID)}
                >
                  <Hexagon size={13} />
                  {e.Disabled ? '失能' : e.Owner === g.Me.ID ? '生产点' : e.Name}
                </button>
              )
            })}
          {Object.entries(g.Cells)
            .filter(([i, d]) => !!d['负熵点'] && included(g, cam, at(g, +i)))
            .map(([i, d]) => {
              const p = at(g, +i)
              const [x, y] = to(p)
              return (
                <button
                  key={i}
                  className="pin node"
                  style={{ left: x + 25 * s, top: y - 55 * s }}
                  onClick={() => click(p)}
                >
                  <Diamond size={12} />
                  负熵点 <b>{d.credit ?? 0}</b>
                </button>
              )
            })}
          {trainees.map((e) => {
            const [x, y] = to(e.At)
            return (
              <button
                key={e.ID}
                className="training-unit"
                aria-label={e.Name}
                title={e.Name}
                style={{ left: x + 23 * s, top: y - 17 * s }}
                onClick={() => click(e.At, e.ID)}
              >
                T2
              </button>
            )
          })}
          {unit && unit.Level === 'T2' && included(g, cam, unit.At) && (
            <button
              className="pin machine"
              style={{ left: to(unit.At)[0], top: to(unit.At)[1] + 25 * s }}
              onClick={() => click(unit.At, unit.ID)}
            >
              {unit.Name}
            </button>
          )}
        </>
      )}
      {world &&
        (labels || layer) &&
        g.Rooms.map((r) => {
          const p = center(g, r.ID),
            [x, y] = to(p)
          const data = layer
            ? Object.keys(g.Cells)
                .map((i) => at(g, +i))
                .filter((q) => roomId(g, q) === r.ID)
                .map((q) => quantity(g, q, layer, inventory))
                .filter((n): n is number => n !== undefined)
            : []
          const total = data.reduce((a, b) => a + b, 0)
          const count = r.Known + '/' + g.Side * g.Side
          const name = t('房间') + ' ' + pad(r.ID + 1)
          const disabled = r.Mine && g.Units[r.Core]?.Disabled
          const summary = !layer
            ? '已知 ' + count
            : data.length === 0
              ? '尚未覆盖'
              : g.Defs[layer]?.Type === 'bool'
                ? '命中 ' + data.filter(Boolean).length + ' 格'
                : isStock
                  ? layer + ' ' + total
                  : '范围 ' + Math.min(...data) + '–' + Math.max(...data)
          const description = [name, disabled && t('失能'), coordinates(g, p), t(summary)]
            .filter(Boolean)
            .join(' · ')
          return (
            <button
              key={r.ID}
              className={'district ' + density + (r.Mine ? ' mine' : '')}
              style={{ left: x, top: y, maxWidth: spacing - 4 }}
              onClick={() => click(p)}
              title={description}
              aria-label={description}
            >
              <b>
                {r.Mine ? '◆ ' : ''}
                {short ? pad(r.ID + 1) : name} {disabled && (short ? '×' : '· 失能')}
              </b>
              {density !== 'badge' && (
                <>
                  <span className="district-center">
                    {short ? posKey(p) : density === 'compact' ? xy(p) : t('世界') + ' ' + xy(p)}
                  </span>
                  <span>{short && !layer ? count : summary}</span>
                  {layer && !short && data.length < g.Side * g.Side && <small>{data.length} 格已覆盖</small>}
                </>
              )}
            </button>
          )
        })}
      {hover && !drag.current?.moved && (!world || !labels) && (
        <div
          className="map-hint"
          style={{ left: Math.max(130, Math.min(w - 130, hx)), top: Math.min(h - 58, hy + 28 * s + 6) }}
        >
          <span>{coordinates(g, hover)}</span>
          {hoverText(hover)}
        </div>
      )}
      <div className="map-tools">
        <div className="toolglass tabs-map">
          <button className={!world ? 'on' : ''} onClick={() => setWorld(false)}>
            <Grid2X2 />
            房间
          </button>
          <button className={world ? 'on' : ''} onClick={() => setWorld(true)}>
            <MapIcon />
            世界
          </button>
        </div>
        <div className="layer-menu">
          <button className={'toolglass layer ' + (layer ? 'active' : '')} onClick={() => drop(!menu)}>
            <Layers3 />
            {layer || '图层'} <ChevronDown size={14} />
          </button>
          {menu && (
            <div className="popover">
              <small>地表与已登记变量</small>
              {[{ Name: '', Scope: 'none' }, ...layerList].map((d) => (
                <button
                  key={d.Name}
                  className={d.Name === layer ? 'sel' : ''}
                  onClick={() => {
                    setLayer(d.Name)
                    setInventory(false)
                    drop(false)
                  }}
                >
                  {d.Name || '自然地貌'}
                  {layer === d.Name && <Check />}
                </button>
              ))}
              <hr />
              <button
                onClick={() => {
                  open('globals')
                  drop(false)
                }}
              >
                <Globe2 />
                全局变量
              </button>
            </div>
          )}
        </div>
        <span className="toolgap" />
        <div className="toolglass">
          <IconButton label="定位实体" onClick={() => open('entities')}>
            <Focus />
          </IconButton>
          <IconButton
            label={labels ? '隐藏名称' : '显示名称'}
            cls={!labels ? 'dim' : ''}
            onClick={() => labelsOn(!labels)}
          >
            {labels ? <Eye /> : <EyeOff />}
          </IconButton>
        </div>
      </div>
      {layer && !pick && (
        <div className="layer-caption toolglass">
          {isStock && (
            <>
              <button className={!inventory ? 'on' : ''} onClick={() => setInventory(false)}>
                地面
              </button>
              <button className={inventory ? 'on' : ''} onClick={() => setInventory(true)}>
                实体
              </button>
            </>
          )}
          <span>已知 {known} 格 · ? 未知</span>
          <IconButton label="退出图层" onClick={() => setLayer('')}>
            <X />
          </IconButton>
        </div>
      )}
      {pick && (
        <div className="toolglass picking">
          <Waypoints />
          {pick.name}
          <button onClick={() => choose()}>取消</button>
        </div>
      )}
      <div className="scale-keys toolglass">
        <IconButton label="放大地图" onClick={() => setZoom(0.2)}>
          <Plus />
        </IconButton>
        <IconButton label="缩小地图" onClick={() => setZoom(-0.2)}>
          <Minus />
        </IconButton>
        <IconButton label="复位视角" onClick={restore}>
          <LocateFixed />
        </IconButton>
      </div>
      <div className="map-bottom">
        <div className="place">
          <span className="eyebrow">{world ? '世界' : 'T3V ' + pad(room + 1)}</span>
          <b>{world ? '群岛全图' : '房间 ' + pad(room + 1)}</b>
          <span>{world ? g.Width + ' × ' + g.Height : g.Side + ' × ' + g.Side}</span>
        </div>
        <div className="timebar toolglass">
          <button className="tick" onClick={() => open('globals')} title="查看全局变量">
            <Clock3 />
            {g.Tick === undefined ? (
              '受限'
            ) : (
              <>
                <b>{String(g.Tick).padStart(4, '0')}</b>
                <small>tick</small>
              </>
            )}
          </button>
          {g.Sandbox && snap.Host ? (
            <>
              <i />
              <IconButton
                label={snap.Running ? '暂停演练' : '开始演练'}
                cls="play"
                onClick={() => step(snap.Running ? 'pause' : 'play')}
              >
                {snap.Running ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
              </IconButton>
              <IconButton label="推进一步" disabled={snap.Running} onClick={() => step('step', 1)}>
                <StepForward />
              </IconButton>
              <button
                className="speed"
                onClick={() => step('speed', snap.Speed >= 8 ? 1 : snap.Speed * 2)}
                title="调整演练速度"
              >
                {snap.Speed}×
              </button>
            </>
          ) : (
            <span className="live">
              <i />
              持续运行
            </span>
          )}
        </div>
        <button className="right-info" onClick={() => open('entities')}>
          <Boxes />
          {count} {local('个单位', count === 1 ? 'unit' : 'units')}
        </button>
      </div>
    </section>
  )
}
