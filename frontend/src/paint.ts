// Original isometric artwork. All primitives here use a 96 × 50 world rhombus.
export type Pen = CanvasRenderingContext2D
export type Dot = [number, number]
export const A = 48,
  B = 25
export const tau = Math.PI * 2
export function random(seed: number) {
  let v = seed | 0
  return () => {
    v = (Math.imul(1664525, v) + 1013904223) | 0
    return (v >>> 0) / 4294967296
  }
}
export function poly(c: Pen, pts: Dot[], fill: string, stroke?: string, w = 1) {
  c.beginPath()
  pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)))
  c.closePath()
  c.fillStyle = fill
  c.fill()
  if (stroke) {
    c.lineWidth = w
    c.strokeStyle = stroke
    c.stroke()
  }
}
export function line(c: Pen, pts: Dot[], color: string, w = 1) {
  c.beginPath()
  pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)))
  c.lineWidth = w
  c.strokeStyle = color
  c.stroke()
}
export function oval(c: Pen, x: number, y: number, rx: number, ry: number, color: string, s?: string, w = 1) {
  c.beginPath()
  c.ellipse(x, y, rx, ry, 0, 0, tau)
  c.fillStyle = color
  c.fill()
  if (s) {
    c.lineWidth = w
    c.strokeStyle = s
    c.stroke()
  }
}
export function halo(c: Pen, x: number, y: number, r: number, color: string) {
  const g = c.createRadialGradient(x, y, 0, x, y, r)
  g.addColorStop(0, color)
  g.addColorStop(1, color.slice(0, 7) + '00')
  c.fillStyle = g
  c.fillRect(x - r, y - r, r * 2, r * 2)
}
export function shadow(c: Pen, x: number, y: number, r: number) {
  c.save()
  c.translate(x, y)
  c.scale(1, 0.42)
  halo(c, 0, 0, r, '#062226af')
  c.restore()
}
export function rhomb(c: Pen, x: number, y: number, w: number, h: number, color: string, s?: string, d = 1) {
  poly(
    c,
    [
      [x - w, y],
      [x, y - h],
      [x + w, y],
      [x, y + h],
    ],
    color,
    s,
    d,
  )
}
export function slab(
  c: Pen,
  x: number,
  y: number,
  w: number,
  h: number,
  t: number,
  top: string,
  left: string,
  right: string,
) {
  poly(
    c,
    [
      [x - w, y - t],
      [x, y + h - t],
      [x, y + h],
      [x - w, y],
    ],
    left,
  )
  poly(
    c,
    [
      [x, y + h - t],
      [x + w, y - t],
      [x + w, y],
      [x, y + h],
    ],
    right,
  )
  rhomb(c, x, y - t, w, h, top)
}
export function ring(
  c: Pen,
  x: number,
  y: number,
  w: number,
  h: number,
  height: number,
  top: string,
  left: string,
  right: string,
  rim?: string,
) {
  const p: Dot[] = []
  for (let i = 0; i < 8; i++)
    p.push([x + Math.cos((i * tau) / 8) * w, y + Math.sin((i * tau) / 8) * h - height])
  for (let i = 0; i < 4; i++) {
    const [a, b] = p[i],
      [d, e] = p[i + 1]
    poly(
      c,
      [
        [a, b],
        [d, e],
        [d, e + height],
        [a, b + height],
      ],
      i >= 2 ? left : right,
    )
    if (i === 2 || i === 1)
      poly(
        c,
        [
          [a, b],
          [d, e],
          [d, e + height],
          [a, b + height],
        ],
        i === 2 ? '#fff2d313' : '#030a1e23',
      )
  }
  poly(c, p, top, rim, 1.4)
}
export function stone(c: Pen, x: number, y: number, r: number, h: number, dark = false) {
  c.save()
  c.translate(x, y)
  const pal = dark
    ? ['#55727a', '#38515f', '#203a4a', '#2d4653']
    : ['#b9c3a5', '#85988b', '#405d61', '#637e75']
  shadow(c, 2, 0, r * 1.5)
  poly(
    c,
    [
      [-r, 0],
      [-r * 0.83, -h * 0.54],
      [-r * 0.4, -h],
      [r * 0.52, -h * 0.94],
      [r, -h * 0.42],
      [r * 0.94, r * 0.15],
      [0, r * 0.41],
    ],
    pal[2],
  )
  poly(
    c,
    [
      [-r, 0],
      [-r * 0.83, -h * 0.54],
      [r * 0.05, -h * 0.58],
      [0, r * 0.41],
    ],
    pal[1],
  )
  poly(
    c,
    [
      [0, r * 0.41],
      [r * 0.05, -h * 0.58],
      [r * 0.52, -h * 0.94],
      [r * 0.6, r * 0.27],
    ],
    pal[3],
  )
  poly(
    c,
    [
      [-r * 0.83, -h * 0.54],
      [-r * 0.4, -h],
      [r * 0.52, -h * 0.94],
      [r * 0.05, -h * 0.58],
    ],
    pal[0],
  )
  c.restore()
}
function fir(c: Pen, x: number, y: number, s: number, blue: boolean) {
  c.save()
  c.translate(x, y)
  c.scale(s, s)
  const colors = blue
    ? ['#163c40', '#205455', '#36756b', '#689875', '#96aa68']
    : ['#143d39', '#225b43', '#418358', '#76a953', '#b5c760']
  shadow(c, 4, 1, 18)
  c.fillStyle = '#463c30'
  c.fillRect(-2, -12, 4, 14)
  for (let j = 0; j < 3; j++) {
    const w = 15 - j * 3,
      y = -8 - j * 12,
      h = 24 - j
    poly(
      c,
      [
        [-w, y],
        [-3, y - h * 0.8],
        [0, y - h],
        [w, y],
        [-2, y + 6],
      ],
      colors[0],
    )
    poly(
      c,
      [
        [-w, y],
        [0, y - h],
        [-3, y + 4],
      ],
      colors[2],
    )
    poly(
      c,
      [
        [-3, y + 4],
        [0, y - h],
        [w, y],
        [7, y + 1],
        [4, y + 3],
      ],
      colors[1],
    )
    poly(
      c,
      [
        [-w, y],
        [0, y - h],
        [-8, y - 1],
        [-9, y - 3],
      ],
      colors[3],
    )
    if (j === 2)
      poly(
        c,
        [
          [0, y - h],
          [4, y - 8],
          [-1, y - 12],
          [-6, y - 5],
        ],
        colors[4],
      )
  }
  c.restore()
}
export function cliff(c: Pen, x: number, y: number, dir: number, seed: number) {
  const r = random(seed + 734)
  c.save()
  c.translate(x, y)
  c.scale(dir, 1)
  const depth = 52 + r() * 27
  const edge = (t: number) => B * (1 - t)
  const p = (t: number, dy = 0): Dot => [t * A, edge(t) + dy]
  const palette =
    dir === 1
      ? ['#23374a', '#2a4256', '#192d40', '#344c59', '#1a323b']
      : ['#365363', '#496565', '#2c4b55', '#486261', '#253e52']
  const l = depth * (0.74 + r() * 0.26)
  poly(c, [p(0), p(1), p(1, 43), p(0.62, depth), p(0.25, l), p(0, 40)], palette[2])
  for (let i = 0; i < 4; i++) {
    const a = i / 4,
      b = (i + 1) / 4
    const end = depth * (0.48 + r() * 0.5)
    poly(
      c,
      [p(a, 4), p(b, 2), p(b, end - 7), p((a + b) / 2, end), p(a, end - 5)],
      palette[Math.floor(r() * palette.length)],
    )
    line(c, [p(a, 14), p(a + 0.04, end - 4)], '#11263878', 1.3)
    poly(c, [p(a, 2), p(b, 0), p(b, 7 + r() * 10), p(a, 12 + r() * 9)], dir === 1 ? '#355747' : '#507056')
    if (r() > 0.49) {
      const h = 22 + 28 * r()
      line(c, [p(a + 0.08, 3), p(a + 0.08, h)], '#24624b', 2)
      for (let j = 10; j < h; j += 6)
        oval(c, a * A + 4 + r() * 4 - 2, edge(a) + j, 2, 3, r() > 0.45 ? '#658852' : '#497d4e')
    }
  }
  poly(c, [p(0, -1), p(1, -1), p(1, 4), p(0.4, 9), p(0, 5)], dir === 1 ? '#527457' : '#77945a')
  line(c, [p(0), p(1)], '#b8c77791', 2)
  c.restore()
}
export function ground(
  c: Pen,
  x: number,
  y: number,
  gx: number,
  gy: number,
  known: boolean,
  rock: boolean,
  path: boolean,
  worldSeed: number,
) {
  c.save()
  c.translate(x, y)
  const seed = (gx + 5) * 33847 + (gy + 31) * 59281 + worldSeed * 119
  const r = random(seed)
  const palette = path
    ? ['#a2b77b', '#9fb173', '#8fa972', '#9fb779']
    : ['#729e68', '#78a267', '#82a96a', '#7fa567', '#86a969', '#78a16a', '#739d67']
  const col = known
    ? palette[Math.floor(r() * palette.length)]
    : ['#354f56', '#314e55', '#35555a'][Math.floor(r() * 3)]
  rhomb(c, 0, 0, A + 0.52, B + 0.52, col)
  c.save()
  c.clip()
  for (let j = 0; j < 13; j++) {
    const a = r() * A * (r() > 0.5 ? 1 : -1),
      b = (r() - 0.5) * 2 * B
    rhomb(c, a, b, r() * 21 + 4, r() * 6 + 3, r() > 0.52 ? '#e4e18813' : '#132d4a0a')
  }
  c.restore()
  if (known) {
    for (let j = 0; j < 20; j++) {
      const a = r() - 0.5,
        b = r() - 0.5,
        dx = (a - b) * 43,
        dy = (a + b) * 22
      rhomb(c, dx, dy, 1.1 + 2 * r(), 0.6 + r(), r() > 0.5 ? '#d8df904e' : '#27544036')
    }
    if (!rock && !path && r() > 0.3) {
      for (let j = 0; j < 4; j++) {
        const a = (r() - 0.5) * 45,
          b = (r() - 0.5) * 17
        line(
          c,
          [
            [a - 1, b],
            [a - 2, b - 4],
            [a + 1, b],
            [a + 2, b - 5],
          ],
          '#467e4ba1',
          1.3,
        )
        if (r() > 0.76) oval(c, a - 2, b - 5, 1.8, 1.5, r() > 0.45 ? '#f4dc87' : '#f5f1c3')
      }
    }
  }
  rhomb(c, 0, 0, A, B, '#00000000', known ? '#203f3e36' : '#839f952a', 1.35)
  if (known)
    line(
      c,
      [
        [-A + 1, 1],
        [0, -B + 1],
        [A - 1, 1],
      ],
      '#dcf59446',
      1,
    )
  c.restore()
}
export function decorate(
  c: Pen,
  x: number,
  y: number,
  gx: number,
  gy: number,
  known: boolean,
  rock: number,
  empty: boolean,
  side: number,
) {
  const r = random(2199 + gx * 4471 + gy * 9971)
  c.save()
  c.translate(x, y)
  if (!known) {
    c.restore()
    return
  }
  if (rock) {
    shadow(c, 5, 0, 42)
    stone(c, -10, 0, 22, 20 + rock * 4)
    stone(c, 11, 2, 16, 13 + rock * 4)
    stone(c, -4, 9, 9, 10)
    stone(c, 23, 1, 7, 7)
    line(
      c,
      [
        [-7, -9 - rock * 4],
        [-2, -13 - rock * 4],
        [3, -10 - rock * 4],
      ],
      '#5c6b5f',
      2,
    )
    for (let j = 0; j < 7; j++)
      oval(
        c,
        r() * 25 - 12,
        r() * 5 - 20 - rock * 4,
        2 + r() * 3,
        1.3 + r(),
        r() > 0.5 ? '#608d50' : '#97af58',
      )
  } else if (empty) {
    const u = gx % side,
      v = gy % side
    const border = Math.min(u, v, side - 1 - u, side - 1 - v)
    const canTree = Math.abs(u - side / 2) + Math.abs(v - side / 2) > 4 && v !== side / 2 && u !== side / 2
    const grove = canTree && r() > (border < 1 ? 0.4 : border < 3 ? 0.59 : 0.85)
    if (grove) {
      fir(c, -11, -3, 0.62 + r() * 0.48, r() > 0.45)
      if (r() > 0.22) fir(c, 11, 0, 0.55 + r() * 0.42, r() > 0.45)
      if (r() > 0.5) fir(c, -1, 8, 0.5 + r() * 0.18, true)
    } else if (r() > 0.56) {
      stone(c, -19, -1, 3 + r() * 5, 2 + r() * 4)
      stone(c, -12, 4, 3, 2)
    }
  }
  c.restore()
}
export function node(c: Pen, x: number, y: number, t: number, power: boolean, big = true) {
  c.save()
  c.translate(x, y)
  const scale = big ? 1 : 0.78
  c.scale(scale, scale)
  shadow(c, 0, 0, 40)
  ring(c, 0, 0, 28, 13, 5, '#565b4c', '#625745', '#434943')
  ring(c, 0, -5, 24, 11, 3, '#263e3b', '#d8994d', '#9c6931', '#ecaf56')
  oval(c, 0, -9, 20, 9, '#da912c', '#ffe199', 1.5)
  for (let j = 0; j < 4; j++) {
    const a = j * Math.PI * 0.5 + 0.5
    slab(c, Math.cos(a) * 23, Math.sin(a) * 11 - 4, 5, 2.6, 8, '#f6d592', '#c1914b', '#74573a')
  }
  halo(c, 0, -20, 46, power ? '#ffba338f' : '#d5b99a55')
  for (const [dx, dy, sc, rot] of [
    [-12, -6, 0.57, -0.32],
    [12, -8, 0.72, 0.32],
    [0, -8, 1, 0],
  ]) {
    c.save()
    c.translate(dx, dy + Math.sin(t * 1.9 + dx) * 1.4)
    c.rotate(rot)
    c.scale(sc, sc)
    poly(
      c,
      [
        [0, -43],
        [11, -28],
        [8, -9],
        [0, -2],
        [-9, -11],
        [-11, -28],
      ],
      power ? '#fc9721' : '#aa8858',
      '#ffe191',
      1.4,
    )
    poly(
      c,
      [
        [0, -43],
        [-2, -23],
        [-11, -28],
      ],
      '#fff9bf',
    )
    poly(
      c,
      [
        [0, -43],
        [11, -28],
        [-2, -23],
      ],
      '#ffd456',
    )
    poly(
      c,
      [
        [-11, -28],
        [-2, -23],
        [0, -2],
        [-9, -11],
      ],
      '#ffe687',
    )
    poly(
      c,
      [
        [-2, -23],
        [11, -28],
        [0, -2],
      ],
      '#ffb932',
    )
    c.restore()
  }
  if (power)
    for (let i = 0; i < 6; i++) {
      const h = (t * 13 + i * 11) % 55
      rhomb(c, Math.sin(i * 8) * 22, -h - 7, 1.7, 2.4, '#fff3a8')
    }
  c.restore()
}
export function core(c: Pen, x: number, y: number, t: number, friend: boolean, failed: boolean) {
  c.save()
  c.translate(x, y)
  const bright = failed ? '#9da7a6' : friend ? '#55f0dd' : '#ff8256',
    dark = friend ? '#176d72' : '#924734'
  shadow(c, 4, 4, 60)
  ring(c, 0, 0, 40, 21, 8, '#3e5f63', '#4a6063', '#233d4d', '#93b3a6')
  ring(c, 0, -8, 34, 17, 3, '#456d6d', '#a9c9b9', '#719b88', '#bddfc7')
  ring(c, 0, -11, 29, 15, 9, '#294354', '#254c54', '#183141', bright)
  for (let j = 0; j < 8; j++) {
    const a = ((j + 0.5) * tau) / 8,
      dx = Math.cos(a) * 32,
      dy = Math.sin(a) * 16
    slab(c, dx, dy - 5, 8, 4, 13, '#e9e8d5', '#aabbb3', '#67838a')
    slab(c, dx, dy - 18, 6.3, 3.3, 2, bright, '#3e6868', '#224451')
  }
  ring(c, 0, -20, 22, 11, 4, '#123946', '#548789', '#1b5154', '#c9e1cb')
  ring(c, 0, -24, 16, 8, 12, dark, '#b5cec1', '#629094')
  ring(c, 0, -36, 20, 10, 4, '#e3ecdc', '#b5cec1', '#629094')
  ring(c, 0, -40, 15.5, 7, 1, '#1a4e52', dark, dark, bright)
  halo(c, 0, -45, 43, bright + '6a')
  for (let j = 0; j < 3; j++) {
    const a = j * 2.1 + 2.6,
      dx = Math.cos(a) * 19,
      dy = Math.sin(a) * 10
    slab(c, dx, dy - 31, 4, 2, 15, '#dbe6d1', '#a1c3bd', '#5f7881')
    oval(c, dx, dy - 47, 2, 2, bright)
  }
  const f = Math.sin(t * 2.4) * 2
  c.translate(0, -48 + f)
  if (!failed) {
    halo(c, 0, -16, 40, bright + '6f')
    poly(
      c,
      [
        [0, -38],
        [14, -16],
        [0, 2],
        [-14, -16],
      ],
      bright,
      '#e0fff6',
      1.5,
    )
    poly(
      c,
      [
        [0, -38],
        [-2, -12],
        [-14, -16],
      ],
      '#edffff',
    )
    poly(
      c,
      [
        [0, -38],
        [14, -16],
        [-2, -12],
      ],
      '#ffffff5c',
    )
    poly(
      c,
      [
        [-2, -12],
        [14, -16],
        [0, 2],
      ],
      dark,
    )
    poly(
      c,
      [
        [-2, -12],
        [-14, -16],
        [0, 2],
      ],
      bright,
    )
    oval(c, 0, -13, 24, 8, '#00000000', bright + 'ad', 1.6)
    for (let i = 0; i < 3; i++) {
      const q = t * 0.9 + i * 2.1
      oval(c, Math.cos(q) * 24, -13 + Math.sin(q) * 8, 2, 2, '#f0fff6')
    }
  } else {
    line(
      c,
      [
        [-9, -16],
        [9, 3],
      ],
      '#f4946c',
      5,
    )
    line(
      c,
      [
        [9, -16],
        [-9, 3],
      ],
      '#f4946c',
      5,
    )
  }
  c.restore()
}
export function worldCore(c: Pen, x: number, y: number, t: number, disabled: boolean) {
  c.save()
  c.translate(x, y)
  shadow(c, 0, 1, 35)
  slab(c, 0, 2, 25, 13, 5, '#4b5771', '#454873', '#2d3b61')
  slab(c, 0, -4, 19, 10, 5, '#676691', '#554f83', '#313e5e')
  slab(c, 0, -9, 14, 7, 19, '#776caa', '#868caa', '#3d4a68')
  const accent = disabled ? '#8f919b' : '#c0adff'
  rhomb(c, 0, -28, 14, 7, '#4f437c', accent, 2)
  halo(c, 0, -37, 36, accent + '88')
  c.translate(0, -46 + Math.cos(t) * 2)
  c.rotate(0.26)
  oval(c, 0, 0, 11, 18, '#00000000', accent, 3)
  oval(c, 0, 0, 19, 7, '#00000000', '#ece8ff', 1.5)
  rhomb(c, 0, 0, 6, 10, accent)
  c.restore()
}
export function machine(
  c: Pen,
  x: number,
  y: number,
  t: number,
  kind: string,
  own: boolean,
  charge: number,
  carrying: boolean,
  dir = 1,
) {
  c.save()
  c.translate(x, y)
  shadow(c, 1, 2, 30)
  c.scale(dir, 1)
  const red = kind === 'raider' || !own
  const ac = red ? '#fc8969' : kind === 'worker' ? '#efb341' : '#5ae5e1'
  c.translate(0, -4 + Math.sin(t * 3) * 1.4)
  for (const j of [-1, 1]) {
    const px = j * 11
    oval(c, px, 0, 7, 3, ac + '8e')
    slab(c, px, -1, 9, 4.5, 6, '#264951', '#25404b', '#122745')
    line(
      c,
      [
        [px - 6, -2],
        [px, -0.5],
        [px + 7, -4],
      ],
      ac,
      1.5,
    )
  }
  slab(c, 0, -6, 20, 10, 7, '#386571', '#75979d', '#273a47')
  slab(c, 0, -11, 19, 9, 6, red ? '#ee7954' : '#f4f0d9', red ? '#b04740' : '#b8cdcd', '#587582')
  slab(c, 4, -15, 12, 6, 7, '#f5f2df', '#bfd5d3', '#47717a')
  poly(
    c,
    [
      [1, -12],
      [14, -19],
      [14, -14],
      [1, -7],
    ],
    '#163848',
  )
  line(
    c,
    [
      [5, -11],
      [11, -14],
    ],
    ac,
    2.8,
  )
  line(
    c,
    [
      [-9, -18],
      [-9, -31],
    ],
    '#354659',
    2,
  )
  oval(c, -9, -31, 2.8, 2.8, charge > 0 ? ac : '#fb8664')
  if (kind === 'raider' || kind === 'scout') {
    slab(c, 0, -22, 6.5, 3.2, 3, ac, '#375056', '#173744')
    line(
      c,
      [
        [4, -24],
        [18, -30],
      ],
      '#17353d',
      4,
    )
    oval(c, 18, -30, 2, 3, ac)
  }
  if (carrying) {
    slab(c, -10, -13, 9, 4, 11, '#ffeb86', '#f9b849', '#c7853b')
    line(
      c,
      [
        [-17, -24],
        [-10, -20],
        [-2, -24],
      ],
      '#fff9d9',
      1.5,
    )
  }
  c.restore()
}
export function building(c: Pen, x: number, y: number, t: number, kind: string, friendly: boolean) {
  c.save()
  c.translate(x, y)
  shadow(c, 0, 1, 36)
  const ac = friendly ? '#8be6d0' : '#ff8f72'
  if (kind === 'target') {
    oval(c, 0, 1, 19, 9, '#493e3b', '#ecb69a', 2)
    line(
      c,
      [
        [0, 0],
        [0, -29],
      ],
      '#59433f',
      6,
    )
    for (let i = 0; i < 5; i++) oval(c, 0, -26, 14 - 3 * i, 17 - 3.6 * i, i % 2 === 1 ? '#f6e4c9' : '#bd5649')
    for (const j of [-1, 1])
      line(
        c,
        [
          [j * 20, -26],
          [j * 9, -26],
        ],
        '#faffdd',
        2,
      )
  } else if (kind === 'wall') {
    for (let i = 0; i < 3; i++) {
      slab(c, 0, -i * 9, 36, 15, 9, '#c5c8ba', '#8699a3', '#435a6c')
      rhomb(c, 0, -i * 9 - 9, 34, 13, '#96a5a7', '#d7e1d3', 1.4)
    }
    for (let j = -1; j <= 1; j++) slab(c, j * 12, j * 5 - 26, 9, 4, 6, '#c5cabc', '#74858c', '#425969')
  } else if (kind === 'tower') {
    ring(c, 0, 0, 27, 14, 7, '#b2cbca', '#799897', '#394f59')
    slab(c, 0, -7, 18, 9, 29, '#586c72', '#97adb2', '#324960')
    ring(c, 0, -35, 23, 11, 10, '#e5e5cb', '#5a7179', '#40576a', ac)
    ring(c, 0, -46, 13, 7, 7, '#647b83', '#354959', '#1d3341')
    const px = Math.cos(t * 0.4) * 26
    line(
      c,
      [
        [0, -51],
        [px, -59],
      ],
      '#1b364a',
      7,
    )
    oval(c, px, -59, 3, 4, ac)
  } else {
    slab(c, 0, 0, 31, 15, 21, '#9caba0', '#798c90', '#3d5361')
    slab(c, 0, -20, 33, 16, 4, '#eddeb4', '#c29a58', '#a17947')
    slab(c, 0, -25, 23, 10, 3, '#4a605d', '#4a524d', '#263c46')
    rhomb(c, 0, -29, 11, 6, '#f6cb6d', '#fff2c2', 2)
    for (let j = 0; j < 3; j++)
      line(
        c,
        [
          [6, -5 - j * 4],
          [20, -11 - j * 4],
        ],
        '#f9c872',
        2,
      )
  }
  c.restore()
}
export function tinyIsland(c: Pen, x: number, y: number, s: number, flip: number) {
  c.save()
  c.translate(x, y)
  c.scale(s * flip, s)
  poly(
    c,
    [
      [-53, 1],
      [48, -1],
      [25, 48],
      [4, 84],
      [-12, 58],
      [-26, 48],
    ],
    '#29495b',
  )
  poly(
    c,
    [
      [-53, 1],
      [4, 19],
      [4, 84],
      [-26, 48],
    ],
    '#365865',
  )
  poly(
    c,
    [
      [4, 19],
      [24, 6],
      [16, 45],
      [4, 84],
    ],
    '#1b364c',
  )
  poly(
    c,
    [
      [-53, 1],
      [-11, -19],
      [48, -1],
      [5, 22],
    ],
    '#6e9766',
  )
  line(
    c,
    [
      [-32, 11],
      [-32, 36],
    ],
    '#568456',
    4,
  )
  line(
    c,
    [
      [-27, 11],
      [-27, 24],
    ],
    '#90aa62',
    3,
  )
  stone(c, 17, 1, 12, 17)
  fir(c, -7, -3, 0.9, true)
  fir(c, -22, 4, 0.6, false)
  stone(c, 40, 42, 7, 6, true)
  c.restore()
}
