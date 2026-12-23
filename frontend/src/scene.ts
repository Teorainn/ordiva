import 'pixi.js/unsafe-eval'
import { Application, Sprite, Texture } from 'pixi.js'
import type { Entity, Game, Pos } from './types'
import { at, idx, inside, center, roomId, toLocal, toWorld, eq } from './types'
import {
  A,
  B,
  tau,
  cliff,
  decorate,
  ground,
  core,
  worldCore,
  building,
  machine,
  node,
  line,
  rhomb,
  halo,
  oval,
  tinyIsland,
  random,
} from './paint'
import type { Pen, Dot } from './paint'

export type Camera = { room: number; world: boolean; w: number; h: number; zoom: number; pan: Dot }
export type Picture = {
  game: Game
  cam: Camera
  focus?: Pos
  actor?: Entity
  hover?: Pos
  layer: string
  inventory: boolean
  labels: boolean
}
export function camera(g: Game, v: Camera) {
  const width = v.world ? g.Width : g.Side,
    height = v.world ? g.Height : g.Side
  // Frame the entire grid in overview, or the exact local origin in a room.
  const { X, Y } = v.world
    ? { X: g.Min.X + (width - 1) / 2, Y: g.Min.Y + (height - 1) / 2 }
    : center(g, v.room)
  const narrow = v.w < 620
  const s =
    Math.min(
      Math.max(1, v.w - (narrow ? 14 : 48)) / ((width + height) * A),
      Math.max(1, v.h - (narrow ? 84 : 110)) / ((width + height) * B + 94),
    ) * v.zoom
  const cx = v.w * 0.5 + v.pan[0],
    cy = v.h * 0.49 + v.pan[1] - 12 * s
  return {
    s,
    cx,
    cy,
    X,
    Y,
    to: (p: Pos): Dot => [cx + (p.X - X - (p.Y - Y)) * A * s, cy + (p.X - X + (p.Y - Y)) * B * s],
    from: (x: number, y: number): Pos | undefined => {
      const dx = ((x - cx) / (A * s) + (y - cy) / (B * s)) * 0.5
      const dy = ((y - cy) / (B * s) - (x - cx) / (A * s)) * 0.5
      if (!v.world) return toWorld(g, v.room, { X: Math.round(dx), Y: Math.round(dy) })
      const p = { X: Math.round(X + dx), Y: Math.round(Y + dy) }
      return inside(g, p) ? p : undefined
    },
  }
}
export function included(g: Game, v: Camera, p: Pos) {
  return inside(g, p) && (v.world || roomId(g, p) === v.room)
}
function region(g: Game, v: Camera) {
  const all: Pos[] = []
  for (let i = 0; i < g.Width * g.Height; i++) {
    const p = at(g, i)
    if (included(g, v, p)) all.push(p)
  }
  all.sort((a, b) => a.X + a.Y - b.X - b.Y)
  return all
}
type Surface = { c: Pen; s: Sprite; tx: Texture }
function surface(app: Application, w: number, h: number, res: number): Surface {
  const source = document.createElement('canvas')
  source.width = Math.ceil(w * res)
  source.height = Math.ceil(h * res)
  const c = source.getContext('2d')!
  c.scale(res, res)
  c.lineCap = 'round'
  c.lineJoin = 'round'
  const tx = Texture.from(source)
  const s = new Sprite(tx)
  s.width = w
  s.height = h
  app.stage.addChild(s)
  return { c, s, tx }
}
function backdrop(c: Pen, v: Camera) {
  const { w, h } = v
  const rand = random(3415)
  c.clearRect(0, 0, w, h)
  const bg = c.createRadialGradient(w * 0.52, h * 0.45, 0, w * 0.5, h * 0.5, Math.max(w * 0.73, h * 0.76))
  bg.addColorStop(0, '#1c4351')
  bg.addColorStop(0.68, '#122b38')
  bg.addColorStop(1, '#0c1b28')
  c.fillStyle = bg
  c.fillRect(0, 0, w, h)
  c.save()
  c.globalAlpha = 0.39
  for (let j = 0; j < 12; j++) {
    const x = j % 2 === 0 ? rand() * w * 0.32 : w - rand() * w * 0.28,
      y = rand() * h
    halo(c, x, y, 70 + rand() * 140, j % 3 === 0 ? '#488f9640' : '#39668a40')
  }
  c.restore()
  // Fine cartographic contours, fixed to camera rather than world geometry.
  for (let j = 0; j < 3; j++) {
    const xx = j === 0 ? -w * 0.05 : j === 1 ? w * 0.97 : w * 0.27,
      yy = j === 0 ? h * 0.38 : j === 1 ? h * 0.72 : h * 1.09
    c.save()
    c.translate(xx, yy)
    c.scale(1, 0.74)
    for (let n = 0; n < 15; n++) {
      const points: Dot[] = []
      for (let k = 0; k <= 220; k++) {
        const a = (k / 220) * tau,
          r =
            46 + n * 15 + Math.sin(a * 4 + 0.2 * n) * 9 + Math.cos(a * 7) * 4 + Math.cos(a * 3 + 0.8 * n) * 12
        points.push([Math.cos(a) * r, Math.sin(a) * r])
      }
      line(c, points, '#79c7c311', 0.85)
    }
    c.restore()
  }
  for (let j = 0; j < (w * h) / 4100; j++) {
    const x = rand() * w,
      y = rand() * h,
      r = 0.3 + rand() * 0.9
    oval(c, x, y, r, r, '#9fefee45')
    if (rand() > 0.94) {
      line(
        c,
        [
          [x - 3, y],
          [x + 3, y],
        ],
        '#adf0e070',
        0.9,
      )
      line(
        c,
        [
          [x, y - 3],
          [x, y + 3],
        ],
        '#adf0e070',
        0.9,
      )
    }
  }
  if (w > 600) {
    c.save()
    c.globalAlpha = 0.47
    tinyIsland(c, w * 0.135, h * 0.29, 0.46, 1)
    tinyIsland(c, w * 0.84, h * 0.79, 0.49, 1)
    c.globalAlpha = 0.59
    tinyIsland(c, w * 0.162, h * 0.745, 0.28, -1)
    tinyIsland(c, w * 0.875, h * 0.238, 0.36, -1)
    c.restore()
  }
}
function baseline(c: Pen, img: Picture, tiles: Pos[]) {
  const { game: g, cam: v } = img,
    { s, to, cy, cx } = camera(g, v)
  c.clearRect(0, 0, v.w, v.h)
  c.save()
  c.translate(cx, cy + 55 * s)
  c.scale(1, 0.54)
  halo(c, 0, 0, s * A * (v.world ? g.Width + g.Height : g.Side * 2) * 0.53, '#071428ec')
  c.restore()
  for (const p of tiles) {
    const [x, y] = to(p)
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    if (!included(g, v, { X: p.X + 1, Y: p.Y })) cliff(c, 0, 0, 1, 238 + p.Y * 1143)
    if (!included(g, v, { X: p.X, Y: p.Y + 1 })) cliff(c, 0, 0, -1, 240 + p.X * 394)
    c.restore()
  }
  for (const p of tiles) {
    const [x, y] = to(p)
    const d = g.Cells[idx(g, p)]
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    const home = g.Units[g.Rooms[roomId(g, p)].Core]
    const road = home && home.At.Y === p.Y && p.X >= home.At.X && p.X <= home.Source.X
    ground(c, 0, 0, p.X, p.Y, !!d, !!d?.['障碍耐久'], !!road, 731)
    c.restore()
  }
  for (const p of tiles) {
    const [x, y] = to(p),
      d = g.Cells[idx(g, p)]
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    decorate(
      c,
      0,
      0,
      p.X,
      p.Y,
      !!d,
      d?.['障碍耐久'] || 0,
      !d?.['负熵点'] && !Object.values(g.Units).some((e) => e.Fixed && eq(e.At, p)),
      g.Side,
      toLocal(g, p),
    )
    c.restore()
  }
}
// In overview the shared edges separate two fully managed tiles. No extra
// ground is drawn or selected between the last and first cells of two rooms.
function roomEdges(c: Pen, g: Game, v: Camera) {
  const { to } = camera(g, v)
  const left = g.Min.X - 0.5,
    top = g.Min.Y - 0.5,
    right = left + g.Width,
    bottom = top + g.Height
  for (let x = left + g.Side; x < right; x += g.Side)
    line(c, [to({ X: x, Y: top }), to({ X: x, Y: bottom })], '#99eddfb0', 1.5)
  for (let y = top + g.Side; y < bottom; y += g.Side)
    line(c, [to({ X: left, Y: y }), to({ X: right, Y: y })], '#99eddfb0', 1.5)
}
export function quantity(g: Game, p: Pos, layer: string, inventory: boolean) {
  const d = g.Cells[idx(g, p)]
  if (!d || !g.Defs[layer]) return undefined
  if (!inventory) return d[layer] ?? g.Defs[layer].Default
  const list = Object.values(g.Units).filter((u) => u.At.X === p.X && u.At.Y === p.Y)
  if (list.some((u) => !u.VisibleInfo)) return undefined
  return list.reduce((a, u) => a + (u.Bag?.[layer] ?? 0), 0)
}
function overlay(c: Pen, img: Picture, tiles: Pos[]) {
  const { game: g, cam: v, layer, inventory } = img,
    { s, to } = camera(g, v)
  if (!layer || !g.Defs[layer]) return
  const values = tiles.map((p) => quantity(g, p, layer, inventory))
  const peak = Math.max(1, ...values.map((v) => Math.abs(v ?? 0)))
  for (let j = 0; j < tiles.length; j++) {
    const [x, y] = to(tiles[j]),
      n = values[j]
    c.save()
    c.globalAlpha = 0.75
    rhomb(
      c,
      x,
      y,
      A * s,
      B * s,
      n === undefined
        ? '#1a2b3b'
        : n === 0
          ? '#203b43'
          : n < 0
            ? '#dd615d'
            : layer === 'credit'
              ? '#db952d'
              : '#18bca2',
      '#0a253886',
      1,
    )
    if (n) {
      c.globalAlpha = (0.7 * Math.abs(n)) / peak
      rhomb(c, x, y, A * s, B * s, '#fffba4')
    }
    c.restore()
  }
}
function amounts(c: Pen, img: Picture, tiles: Pos[]) {
  const { game: g, cam: v, layer, inventory } = img,
    { s, to } = camera(g, v)
  if (!layer || !g.Defs[layer] || s < 0.27) return
  c.save()
  c.textAlign = 'center'
  c.textBaseline = 'middle'
  c.font = 'bold ' + Math.max(9, Math.min(s * 18, 15)) + 'px monospace'
  for (const p of tiles) {
    const [x, y] = to(p),
      n = quantity(g, p, layer, inventory)
    c.strokeStyle = '#142735bf'
    c.lineWidth = 3
    c.fillStyle = n === undefined ? '#7a9199' : n === 0 ? '#bed4d0' : '#ffffdb'
    const text = n === undefined ? '?' : String(n)
    c.strokeText(text, x, y)
    c.fillText(text, x, y)
  }
  c.restore()
}
export function trainingUnit(e: Entity) {
  return e.Level === 'T2' && e.Owner === 'training'
}

function activity(c: Pen, img: Picture, tiles: Pos[], t: number, positions: Map<string, Dot>) {
  const { game: g, cam: v, hover, focus, actor, layer } = img,
    { s, to } = camera(g, v)
  c.clearRect(0, 0, v.w, v.h)
  overlay(c, img, tiles)
  if (v.world) roomEdges(c, g, v)
  // A training unit can approach from behind a tall core and occupy its tile.
  const team = Object.values(g.Units).sort(
    (a, b) =>
      Number(trainingUnit(a)) - Number(trainingUnit(b)) ||
      a.At.X + a.At.Y - (b.At.X + b.At.Y) ||
      Number(b.Level === 'T3') - Number(a.Level === 'T3'),
  )
  const route = actor?.Path
  if (route?.length && actor) {
    const path = [to(actor.At), ...route.map(to)]
    c.save()
    line(c, path, '#2b514cb0', 7 * s)
    c.setLineDash([7 * s, 5 * s])
    c.lineDashOffset = -t * 16 * s
    line(c, path, '#f9fff4', 3.1 * s)
    c.restore()
    for (const [x, y] of path.slice(1)) oval(c, x, y, s * 4, s * 3, '#d8ffa8', '#355546', s)
  }
  for (const [p, selected] of [
    [hover, false],
    [focus, true],
  ] as const) {
    if (!p || !included(g, v, p)) continue
    const [x, y] = to(p)
    rhomb(
      c,
      x,
      y,
      A * s,
      B * s,
      selected ? '#b3ffff35' : '#fffeda2d',
      selected ? '#0a4444' : '#f8ffe2c5',
      selected ? 5 * s : 1.4,
    )
    if (selected) {
      rhomb(c, x, y, A * s, B * s, '#91fffd28', '#adfff0', 2.8 * s)
      for (const h of [-1, 1])
        for (const j of [-1, 1])
          line(
            c,
            [
              [x + A * h * s, y],
              [x + A * h * s * 0.72, y + j * B * s * 0.28],
            ],
            '#ffffff',
            3 * s,
          )
    }
  }
  if (layer) c.globalAlpha = 0.3
  for (const p of tiles) {
    const d = g.Cells[idx(g, p)]
    if (!d?.['负熵点']) continue
    const [x, y] = to(p)
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    node(
      c,
      0,
      0,
      t,
      !!d.credit,
      team.some((e) => e.Level === 'T3' && eq(e.Source, p)),
    )
    c.restore()
  }
  for (const e of team) {
    if (!included(g, v, e.At)) continue
    const [tx, ty] = to(e.At)
    const current = positions.get(e.ID) || [e.At.X, e.At.Y]
    const dx = e.At.X - current[0],
      dy = e.At.Y - current[1]
    const vel = Math.max(Math.abs(dx), Math.abs(dy)) > 1.04 ? 1 : 0.38
    current[0] += dx * vel
    current[1] += dy * vel
    positions.set(e.ID, current)
    const [x, y] = e.Fixed ? [tx, ty] : to({ X: current[0], Y: current[1] })
    const friend = e.Owner === g.Me.ID
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    if (e.Kind === 'core') core(c, 0, 0, t, friend, e.Disabled)
    else if (e.Kind === 'world') worldCore(c, 0, 0, t, e.Disabled)
    else if (e.Level === 'T1') rhomb(c, 17, -36, 12, 15, '#f97487', '#fff', 2)
    else if (e.Fixed) building(c, 0, 0, t, e.Kind, friend)
    else machine(c, 0, 0, t, e.Kind, friend, e.Bag?.credit ?? 1, e.Cargo > 0, e.Returning ? -1 : 1)
    if (e.MaxHP && e.HP < e.MaxHP) {
      c.fillStyle = '#102435'
      c.fillRect(-19, 9, 38, 5)
      c.fillStyle = friend ? '#62efd7' : '#ff8668'
      c.fillRect(-18, 10, (36 * e.HP) / e.MaxHP, 3)
    }
    c.restore()
  }
  if (!layer) {
    const event = g.Events.slice()
      .reverse()
      .find((e) => e.Tick === g.Tick && e.OK && e.Action === '攻击')
    if (event && g.Units[event.Actor] && g.Units[event.Target]) {
      const a = to(g.Units[event.Actor].At),
        b = to(g.Units[event.Target].At)
      line(
        c,
        [
          [a[0], a[1] - 16],
          [b[0], b[1] - 12],
        ],
        '#ffdb83',
        2,
      )
      halo(c, b[0], b[1] - 12, 24, '#ff703eab')
    }
  }
  c.globalAlpha = 1
  amounts(c, img, tiles)
  for (let j = 0; j < 22; j++) {
    const x = (j * 171.31 + t * (3 + (j % 4))) % v.w,
      y = (j * 63.8 + 7 * Math.sin(t + j)) % v.h
    c.globalAlpha = 0.33 + 0.23 * Math.sin(t * 1.3 + j)
    oval(c, x, y, 1.4, 1.4, '#9affec')
  }
  c.globalAlpha = 1
}

export async function startScene(canvas: HTMLCanvasElement, data: () => Picture) {
  const pixi = new Application()
  const dpr = Math.min(devicePixelRatio || 1, 2)
  await pixi.init({
    canvas,
    preference: 'canvas',
    antialias: true,
    width: 1,
    height: 1,
    resolution: dpr,
    autoDensity: true,
    autoStart: false,
    backgroundAlpha: 0,
    manageImports: true,
  })
  let a: Surface,
    b: Surface,
    m: Surface,
    prev = '',
    vis = '',
    lastGame: Game | undefined,
    oldSubject = ''
  let geo: Pos[] = []
  const points = new Map<string, Dot>()
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
  const draw = () => {
    const p = data(),
      { game: g, cam: v } = p
    if (!v.w || !v.h) return
    const k = [v.w, v.h].join('x')
    if (prev !== k) {
      if (a)
        for (const q of [a, b, m]) {
          pixi.stage.removeChild(q.s)
          q.s.destroy()
          q.tx.destroy(true)
        }
      pixi.renderer.resize(v.w, v.h)
      a = surface(pixi, v.w, v.h, dpr)
      b = surface(pixi, v.w, v.h, dpr)
      m = surface(pixi, v.w, v.h, dpr)
      backdrop(a.c, v)
      a.tx.source.update()
      prev = k
      vis = ''
    }
    if (g !== lastGame) {
      oldSubject = Object.entries(g.Cells)
        .map(([i, n]) => i + ':' + (n['障碍耐久'] || 0) + ':' + (n['负熵点'] || 0))
        .join('.')
      if (lastGame?.ID !== g.ID || lastGame?.Me.ID !== g.Me.ID) points.clear()
      lastGame = g
    }
    const key = g.ID + '|' + JSON.stringify(v) + '|' + oldSubject
    if (vis !== key) {
      geo = region(g, v)
      baseline(b.c, p, geo)
      b.tx.source.update()
      vis = key
    }
    activity(m.c, p, geo, reduce ? 0 : performance.now() / 1000, points)
    m.tx.source.update()
    if (!canvas.dataset.ready) {
      pixi.render()
      canvas.dataset.ready = 'true'
    }
  }
  pixi.ticker.maxFPS = reduce ? 12 : 30
  pixi.ticker.add(draw)
  draw()
  pixi.start()
  return () => {
    delete canvas.dataset.ready
    pixi.stop()
    pixi.destroy({ removeView: false }, { children: true, texture: true, textureSource: true })
  }
}
