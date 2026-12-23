import { local } from './language'
import { t, cardTitle, cardTextIsCustom, coordinates, unitsLabel } from './i18n/display'
import { useState } from 'react'
import { Authoring } from './Authoring'
import PricePreview from './PricePreview'
import {
  Boxes,
  Check,
  CornerDownRight,
  FlaskConical,
  Layers,
  MapPin,
  Play,
  Plus,
  Scan,
  ShieldCheck,
  Truck,
  Waypoints,
  Wrench,
} from './icons'
import { RulePreview, Field, NumberField, Pair, Switch, Tip, usePlay } from './context'
import type { Card, Entity, Game, Pos, Result } from './types'
import {
  tileValues,
  owned,
  at,
  dist,
  idx,
  eq,
  roomId,
  stock,
  credits,
  explain,
  hasFamily,
  upper,
  posKey,
  keyPos,
} from './types'

function SelectUnit({
  list,
  id,
  set,
  label = '当前实体',
}: {
  list: Entity[]
  id: string
  set: (s: string) => void
  label?: string
}) {
  const { g } = usePlay()
  return (
    <Field label={label}>
      <select value={id} onChange={(e) => set(e.target.value)}>
        {list.map((e) => (
          <option key={e.ID} value={e.ID}>
            {unitsLabel(g, e)}
            {e.Disabled ? ' · 失能' : ''}
          </option>
        ))}
      </select>
    </Field>
  )
}
function selectOwn(g: Game, e?: Entity) {
  return e?.Owner === g.Me.ID ? e : undefined
}
function Blocked({ msg = '没有可用的己方生产点。失能后不能自行恢复。' }: { msg?: string }) {
  return <div className="empty">{msg}</div>
}
export function Feedback({ value }: { value?: Result }) {
  return value ? (
    <p className={value.OK ? 'good' : 'warn'} role="status">
      {value.Message}
    </p>
  ) : null
}
function pickable(g: Game, h: Entity, fixed: boolean) {
  return Object.keys(g.Cells)
    .map((n) => at(g, +n))
    .filter(
      (p) =>
        roomId(g, p) === roomId(g, h.At) &&
        dist(p, h.At) > 0 &&
        dist(p, h.At) <= (fixed ? 5 : 1) &&
        !g.Cells[idx(g, p)]?.['障碍耐久'] &&
        !Object.values(g.Units).some((e) => eq(e.At, p) && e.Level === 'T2'),
    )
    .sort((a, b) => dist(a, h.At) - dist(b, h.At) || dist(a, h.Source) - dist(b, h.Source))
}
function Production() {
  const { g, guide, home, open, run, select, choose, working } = usePlay()
  const bases = owned(g).filter((e) => e.Level === 'T3' && !e.Disabled)
  const [base, setBase] = useState(home?.ID || '')
  const [kind, change] = useState(guide === 6 ? 'wall' : guide === 4 ? 'worker' : 'courier')
  const [custom, modify] = useState(guide === 2)
  const [chosen, setChosen] = useState<string[]>(() =>
    guide === 2 ? ['route', 'break'] : (g.Plans.find((p) => p.Kind === kind)?.Cards ?? []),
  )
  const [position, place] = useState<Pos>()
  const [amount, fuel] = useState(0)
  const [result, report] = useState<Result>()
  const h = bases.find((e) => e.ID === base) || bases[0]
  if (!h) return <Blocked />
  const fixed = ['wall', 'tower', 'bank'].includes(kind)
  const plan = g.Plans.find((b) => b.Kind === kind)!
  const options = pickable(g, h, fixed)
  const pos = position || options[0]
  const ids = custom && !fixed ? chosen : plan.Cards
  const chips = Object.values(g.Cards).filter((c) => c.Scope === 'T2' && !['wall', 'storage'].includes(c.Do))
  const chipCost = ids.length * g.Config.LoadFee
  const initial = amount || plan.Fuel
  const fee = (plan.BOM?.credit || 0) + initial + g.Config.Fee
  const launch = async () => {
    if (!pos) return
    const r = await run({ Op: 'produce', Actor: h.ID, Kind: kind, At: pos, Cards: ids, Amount: amount })
    report(r)
    if (r.OK) {
      place(undefined)
      if (r.ID) select(pos, r.ID, true)
    }
  }
  return (
    <div className="stack">
      <SelectUnit
        list={bases}
        id={h.ID}
        set={(id) => {
          setBase(id)
          place(undefined)
        }}
        label="生产点"
      />
      <div className="seg">
        {[
          ['courier', '移动单位'],
          ['wall', '固定设施'],
        ].map(([id, name], j) => (
          <button
            key={id}
            className={fixed === !!j ? 'selected' : ''}
            onClick={() => {
              change(id)
              setChosen(g.Plans.find((p) => p.Kind === id)?.Cards ?? [])
              place(undefined)
              fuel(0)
              report(undefined)
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="plan-grid">
        {g.Plans.filter((b) => ['wall', 'tower', 'bank'].includes(b.Kind) === fixed).map((b) => (
          <button
            className={'plan ' + (b.Kind === kind ? 'selected' : '')}
            key={b.Kind}
            onClick={() => {
              change(b.Kind)
              setChosen(b.Cards)
              fuel(0)
              place(undefined)
              report(undefined)
            }}
          >
            {b.Kind === 'courier' ? (
              <Truck />
            ) : b.Kind === 'worker' ? (
              <Wrench />
            ) : b.Kind === 'raider' ? (
              <Scan />
            ) : (
              <Boxes />
            )}
            <b>{b.Name}</b>
            <small>{b.HP} 耐久</small>
          </button>
        ))}
      </div>
      {!fixed && <Switch label="自选已生成的策略卡" value={custom} set={modify} />}
      {custom && !fixed ? (
        <div className="chips">
          {chips.map((c) => (
            <button
              key={c.ID}
              className={chosen.includes(c.ID) ? 'selected' : ''}
              onClick={() =>
                setChosen((x) =>
                  x.includes(c.ID)
                    ? x.filter((id) => id !== c.ID)
                    : [...x.filter((id) => g.Cards[id]?.Family !== c.Family), c.ID],
                )
              }
            >
              {chosen.includes(c.ID) && <Check />}
              <span translate="no">{cardTitle(c)}</span> v{c.Version}
            </button>
          ))}
        </div>
      ) : null}
      <details className="well">
        <summary>
          装载 {ids.length} 份策略 · {ids.map((id) => g.Cards[id]?.Name).join('、')}
        </summary>
        {ids.map((k) => (
          <div className="detail-text" key={k}>
            <b>
              {g.Cards[k]?.Name} · v{g.Cards[k]?.Version}
            </b>
            <p>{g.Cards[k]?.Desc}</p>
          </div>
        ))}
      </details>
      <div className="row wrap">
        <div className="flex">
          <Field label={fixed ? '建筑位置 · 五格内' : '出生位 · 相邻空格'}>
            <select value={pos ? posKey(pos) : ''} onChange={(e) => place(keyPos(e.target.value))}>
              {!options.length && <option value="">没有空位</option>}
              {position && !options.some((p) => eq(p, position)) && (
                <option value={posKey(position)}>{coordinates(g, position)} · 待校验</option>
              )}
              {options.map((p) => (
                <option key={posKey(p)} value={posKey(p)}>
                  {coordinates(g, p)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <button onClick={() => choose('选定一个出生格', (p) => place(p))}>
          <MapPin />
          地图选格
        </button>
        {!fixed && (
          <NumberField label="启动资金" value={initial} set={fuel} min={1} max={upper(g.Defs.credit)} />
        )}
      </div>
      <div className="well">
        <Pair label="制造投入">{stock(plan.BOM)}</Pair>
        <Pair label="单位内含价值 · 不可支取">{plan.Value} credit</Pair>
        <Pair label="生产行动费 / 启动转账">
          {g.Config.Fee} / {initial} credit
        </Pair>
        <Pair label="本地总扣款 / 现有">
          {fee} / {h.Bag?.credit || 0} credit
        </Pair>
        <Pair label="装载所需 / 可用 Chip">
          {chipCost} / {g.Me.Chip}
        </Pair>
      </div>
      {!pos ? (
        <Tip>没有可用位置。请先移开占位单位或破除障碍。</Tip>
      ) : !ids.length ? (
        <Tip>选择至少一张策略卡后才能生产。</Tip>
      ) : h.Bag &&
        ((h.Bag.credit || 0) < fee ||
          Object.entries(plan.BOM || {}).some(([k, n]) => (h.Bag?.[k] || 0) < n)) ? (
        <Tip>本地投入不足。可运入 credit 或先在这里制造缺少的原料。</Tip>
      ) : chipCost > g.Me.Chip ? (
        <Tip>Chip 不足。可减少卡数或等待下一次补发。</Tip>
      ) : null}
      {fixed && <Tip>设施占有小格，不可移动。建造前在制造页准备原料。</Tip>}
      <Feedback value={result} />
      <div className="row wrap">
        <button onClick={() => open('resources')}>制造原料</button>
        <button
          onClick={() => {
            select(h.At, h.ID)
            open('cards')
          }}
        >
          自动再生产
        </button>
        <button
          className="primary flex"
          disabled={working || !pos || !ids.length || !plan.BOM}
          onClick={launch}
        >
          <Plus />
          {local('生产', 'Build ')}
          {plan.Name}
        </button>
      </div>
    </div>
  )
}

function Resources() {
  const { g, home, run, open, setLayer, setInventory, working } = usePlay()
  const bases = owned(g).filter((e) => e.Level === 'T3' && !e.Disabled)
  const [base, setBase] = useState(home?.ID || '')
  const [name, set] = useState('木材')
  const [result, report] = useState<Result>()
  const h = bases.find((e) => e.ID === base) || bases[0]
  if (!h) return <Blocked />
  const recipes = Object.values(g.Recipes),
    r = g.Recipes[name] || recipes[0]
  const valuation = (s: Record<string, number>) =>
    Object.entries(s).reduce((v, [key, n]) => v + (g.Defs[key]?.Cents || 0) * n, 0)
  const layer = (key: string) => {
    setLayer(key)
    setInventory(true)
    open('')
  }
  return (
    <div className="stack">
      <SelectUnit list={bases} id={h.ID} set={setBase} label="制造位置" />
      <div className="well">
        <h3>此处库存</h3>
        <div className="chips">
          {tileValues(g)
            .filter((x) => x.Scope === 'stock')
            .map((d) => (
              <button key={d.Name} onClick={() => layer(d.Name)}>
                <Layers />
                {d.Name} · {h.Bag?.[d.Name] || 0}
              </button>
            ))}
        </div>
        <Tip>点击资源查看实体图层。地面和随身独立计量。</Tip>
      </div>
      {r ? (
        <>
          <div className="chips">
            {recipes.map((x) => (
              <button
                className={x.Name === r.Name ? 'selected' : ''}
                key={x.Name}
                onClick={() => {
                  set(x.Name)
                  report(undefined)
                }}
              >
                {x.Name}
              </button>
            ))}
          </div>
          <div className="well">
            <h3>
              {r.Name} · {r.Use}
            </h3>
            <Pair label="实际投入">{stock(r.In)}</Pair>
            <Pair label="全部产物">{stock(r.Out)}</Pair>
            <Pair label="输入估值 / 产值">
              {credits(valuation(r.In))} / {credits(valuation(r.Out))}
            </Pair>
            <Pair label="配方最低损耗">{credits(r.Loss)} credit</Pair>
            <Pair label="独立行动费">{g.Config.Fee} credit</Pair>
            <Tip>
              {Object.keys(r.Out)
                .map((k) => k + ' · 登记价 ' + credits(g.Defs[k]?.Cents) + ' · ' + g.Defs[k]?.Use)
                .join('，')}
            </Tip>
          </div>
          <Feedback value={result} />
          <button
            disabled={working}
            className="primary"
            onClick={async () => report(await run({ Op: 'craft', Actor: h.ID, Name: r.Name }))}
          >
            <Wrench />
            执行配方 · {r.Name}
          </button>
        </>
      ) : (
        <Tip>还没有可用配方。可提交原料与配方定义。</Tip>
      )}
      <PricePreview />
      <div className="row wrap">
        <button onClick={() => open('variables')}>
          <FlaskConical />
          新资源与配方
        </button>
        <button onClick={() => open('production')}>
          <Boxes />
          返回生产台
        </button>
      </div>
    </div>
  )
}
function CardInfo({ c }: { c: Card }) {
  const { g } = usePlay()
  return (
    <div className="well">
      <h3>
        <span translate="no">{cardTitle(c)}</span>{' '}
        <span className="badge">
          {c.Source} · v{c.Version}
        </span>
      </h3>
      <p translate={cardTextIsCustom(c) ? 'no' : undefined}>{c.Desc}</p>
      <Pair label="触发条件">{explain(c.When)}</Pair>
      <Pair label="适用范围">
        {c.Scope} · {c.Owner ? g.Seats[c.Owner] : '通用'}
      </Pair>
      <Pair label="引用">{c.Uses?.map((k) => g.Cards[k]?.Name).join('、') || '无'}</Pair>
      <Pair label="装载费 / 运行费">{g.Config.LoadFee} / 0 Chip</Pair>
      <Tip>实际行动逐次另付 {g.Config.Fee} credit。装载新版本将替换同类旧版。</Tip>
      {g.View.Debug && <RulePreview key={c.ID} card={c} />}
    </div>
  )
}
function Cards() {
  const { g, unit, home, guide, run, working, open } = usePlay()
  const all = owned(g).filter((e) => ['T2', 'T3'].includes(e.Level))
  const [id, set] = useState(selectOwn(g, unit)?.ID || home?.ID || '')
  const [pane, show] = useState<'library' | 'mock' | 'external' | 'api'>(guide === 3 ? 'external' : 'library')
  const generated = pane === 'mock'
  const [selected, select] = useState('')
  const [customGoal, request] = useState<string>()
  const goal = customGoal ?? t('有 30 就交回生产点，来源空了时有货也先回来')
  const [result, report] = useState<Result>()
  const [fault, fail] = useState('')
  const u = g.Units[id] || all[0]
  if (!u) return <Blocked />
  const cards = Object.values(g.Cards)
    .filter((c) => c.Scope === u.Level)
    .sort((a, b) => b.Version - a.Version)
  const c = cards.find((x) => x.ID === selected) || cards.find((x) => u.Cards?.includes(x.ID)) || cards[0]
  const loaded = u.Cards?.includes(c?.ID),
    isBase = u.Level === 'T3'
  const generate = async () => {
    const r = await run({ Op: 'generate', Actor: u.ID, Mode: 'mock', Goal: goal, Fault: fault })
    if (r.OK && r.Card) select(r.Card)
    report(r)
  }
  return (
    <div className="stack">
      <SelectUnit
        list={all}
        id={u.ID}
        set={(v) => {
          set(v)
          select('')
          report(undefined)
        }}
        label="装载对象"
      />
      <div className="seg card-tabs">
        {(
          [
            ['library', '已有策略'],
            ['api', '个人接口'],
            ['external', '异地导入'],
            ['mock', '模拟生成'],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            className={pane === key ? 'selected' : ''}
            onClick={() => {
              show(key)
              report(undefined)
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {pane === 'api' || pane === 'external' ? (
        <Authoring
          key={[g.ID, g.Me.ID, u.ID, pane].join('.')}
          mode={pane}
          actor={u}
          onResult={(r) => {
            report(r)
            if (r.OK && r.Card) {
              select(r.Card)
              show('library')
            }
          }}
        />
      ) : generated ? (
        <>
          <Field label="本地模拟 · 一个回运条件">
            <textarea value={goal} maxLength={240} onChange={(e) => request(e.target.value)} />
          </Field>
          <Tip>
            首次校验并保存扣 {g.Config.GenFee} Token，复用不扣。已装卡运行不再请求模型。当前余额 {g.Me.Token}{' '}
            Token。
          </Tip>
          {g.View.Debug && (
            <Field label="返回场景">
              <select value={fault} onChange={(e) => fail(e.target.value)}>
                <option value="">合法规则</option>
                <option value="invalid">结构无效</option>
                <option value="denied">越权写入</option>
                <option value="timeout">请求超时</option>
                <option value="deep">表达式过深</option>
              </select>
            </Field>
          )}
          {isBase ? (
            <Tip>请在上方选一台 T2 作为回运卡的装载对象。</Tip>
          ) : (
            <button className="primary" onClick={generate} disabled={working || u.Disabled}>
              <FlaskConical />
              用模拟数据生成
            </button>
          )}
        </>
      ) : (
        <div className="chips">
          {cards.map((a) => (
            <button
              key={a.ID}
              className={a.ID === c?.ID ? 'selected' : ''}
              onClick={() => {
                select(a.ID)
                report(undefined)
              }}
            >
              {u.Cards?.includes(a.ID) && <Check />}
              <span translate="no">{cardTitle(a)}</span> · v{a.Version}
            </button>
          ))}
        </div>
      )}
      <Feedback value={result} />
      {c && (pane === 'library' || (generated && c.Owner === g.Me.ID)) && (
        <>
          <CardInfo c={c} />
          <div className="row wrap">
            {g.View.Debug && <button onClick={() => open('rules')}>编辑与试跑</button>}
            {loaded ? (
              <button
                className="flex"
                disabled={working || u.Disabled || (u.Fixed && !isBase) || c.ID === 'base'}
                onClick={async () => report(await run({ Op: 'unload', Actor: id, Card: c.ID }))}
              >
                已装载 · 卸下
              </button>
            ) : (
              <button
                className="primary flex"
                disabled={working || u.Disabled}
                onClick={async () => report(await run({ Op: 'load', Actor: id, Cards: [c.ID] }))}
              >
                <CornerDownRight />
                装载到{u.Name} · {g.Config.LoadFee} Chip
              </button>
            )}
          </div>
        </>
      )}
      {isBase && (
        <Switch
          label="自动保留余额再生产"
          value={u.Auto}
          disabled={!hasFamily(g, u, 'factory')}
          set={(v) => run({ Op: 'setAuto', Actor: id, Enable: v })}
        />
      )}
      <Tip>
        优先处理明确的指派，其次是可触达的攻击。运输已进入回程时不会中途折返。实际装载消耗 Chip，卸载不返还。
      </Tip>
    </div>
  )
}
function Dispatch() {
  const { g, unit, run, choose, working, open, guide } = usePlay()
  const actors = owned(g).filter((e) => e.Level === 'T2' && !e.Fixed)
  const [id, set] = useState(actors.find((e) => e.ID === unit?.ID)?.ID || actors[0]?.ID || '')
  const [mode, change] = useState(guide === 4 ? 'break' : 'navigate')
  const [p, place] = useState<Pos>()
  const [target, aim] = useState('')
  const [item, material] = useState('credit'),
    [amount, num] = useState(1)
  const [result, report] = useState<Result>()
  const e = g.Units[id]
  if (!e)
    return (
      <>
        <Blocked msg="先生产一台可移动单位。" />
        <button className="primary full" onClick={() => open('production')}>
          打开生产台
        </button>
      </>
    )
  const actions: Record<string, string> = {
    navigate: '行进',
    source: '产点',
    break: '破障',
    collect: '采集',
    deposit: '交付',
    withdraw: '取货',
    attack: '攻击',
    invade: '投放',
    scan: '获取信息',
    guard: '护卫',
  }
  const direct = ['collect', 'deposit', 'withdraw', 'scan'].includes(mode)
  const goalMode = ['deposit', 'withdraw', 'attack', 'invade'].includes(mode)
  const targets = Object.values(g.Units).filter(
    (u) =>
      u.ID !== e.ID &&
      (['attack', 'invade'].includes(mode)
        ? (mode === 'attack' ? u.Level === 'T2' : u.Level === 'T3' || u.Level === 'T4') && u.Owner !== g.Me.ID
        : ['T2', 'T3'].includes(u.Level)),
  )
  const filtered = mode === 'break' || mode === 'source'
  const walls = new Map(
    Object.values(g.Units)
      .filter((u) => mode === 'break' && u.Kind === 'wall' && u.Owner && u.Owner !== g.Me.ID)
      .map((u) => [idx(g, u.At), u]),
  )
  const options = Object.keys(g.Cells)
    .map((k) => at(g, +k))
    .filter(
      (q) =>
        !filtered || walls.has(idx(g, q)) || g.Cells[idx(g, q)][mode === 'break' ? '障碍耐久' : '负熵点'],
    )
  const location = p || (filtered ? options[0] : undefined) || e.At
  const invalid = filtered && !options.some((q) => eq(q, location))
  const goods =
    mode === 'scan'
      ? ['tick', ...tileValues(g).map((d) => d.Name)]
      : mode === 'collect'
        ? ['credit']
        : tileValues(g)
            .filter((d) => d.Scope === 'stock')
            .map((d) => d.Name)
  const chooseGoal = (p: Pos) => {
    place(p)
    if (goalMode) {
      const t = targets.find((x) => eq(x.At, p))
      aim(t?.ID || '')
    }
  }
  const send = async () => {
    if (mode === 'guard') {
      report(await run({ Op: 'defense', Mode: e.Intercept ? 'open' : 'intercept', Actor: id }))
      return
    }
    const op = direct ? mode : 'assign'
    const r = await run({
      Op: op,
      Mode: mode,
      Actor: id,
      At: target
        ? g.Units[target]?.At || location
        : mode === 'deposit' || mode === 'collect'
          ? e.At
          : location,
      Name: item,
      Target: walls.get(idx(g, location))?.ID || target,
      Item: item,
      Amount: amount,
    })
    report(r)
  }
  return (
    <div className="stack">
      <SelectUnit
        list={actors}
        id={id}
        set={(v) => {
          set(v)
          place(undefined)
          aim('')
        }}
      />
      <div className="chips">
        {Object.entries(actions).map(([key, label]) => (
          <button
            className={mode === key ? 'selected' : ''}
            key={key}
            onClick={() => {
              change(key)
              report(undefined)
              aim('')
              place(undefined)
              material('credit')
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="well">
        <Pair label="随身">{stock(e.Bag)}</Pair>
        <Pair label="最近状态">{e.Why || e.Hint}</Pair>
        <Pair label="所在格">{coordinates(g, e.At)}</Pair>
        <Pair label="每次成功动作">{g.Config.Fee} credit</Pair>
      </div>
      {goalMode && (
        <Field label="目标">
          <select value={target} onChange={(evt) => aim(evt.target.value)}>
            <option value="">{mode === 'deposit' ? '脚下地面' : '选择目标'}</option>
            {targets.map((t) => (
              <option key={t.ID} value={t.ID}>
                {unitsLabel(g, t)} · 距离 {dist(e.At, t.At)}
              </option>
            ))}
          </select>
        </Field>
      )}
      {mode !== 'guard' && mode !== 'collect' && (
        <div className="row wrap">
          <span className="flex">
            {target
              ? g.Units[target]?.Name || '目标已离场'
              : coordinates(g, mode === 'deposit' ? e.At : location)}
          </span>
          <button onClick={() => choose('点选地图上的行动目标', chooseGoal)}>
            <MapPin />
            地图选目标
          </button>
          {!goalMode && (
            <select
              aria-label="选择行动坐标"
              value={posKey(location)}
              onChange={(evt) => place(keyPos(evt.target.value))}
            >
              {!options.some((q) => eq(q, location)) && (
                <option value={posKey(location)}>
                  {invalid ? '无有效目标' : coordinates(g, location) + ' · 未知'}
                </option>
              )}
              {options.map((q) => (
                <option key={posKey(q)} value={posKey(q)}>
                  {coordinates(g, q)} {walls.get(idx(g, q))?.Name}
                </option>
              ))}
            </select>
          )}
        </div>
      )}
      {direct && (
        <div className="cols">
          <Field label="资源或变量">
            <select value={item} onChange={(evt) => material(evt.target.value)}>
              {goods.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </Field>
          {mode !== 'scan' && <NumberField label="明确请求数量" value={amount} set={num} min={1} />}
        </div>
      )}
      {mode === 'deposit' && (
        <Tip>不选实体时卸到脚下。交接需抵达相邻位置。货物与手续费须同时足够，超量整笔取消。</Tip>
      )}
      {mode === 'break' && (
        <Tip>需要寻路和破障策略。选择岩石或敌方城墙，单位会靠近并逐步破障。己方城墙可在检查器中拆除。</Tip>
      )}
      {mode === 'source' && <Tip>从负熵点中选定路线。换产点只影响此单位。</Tip>}
      <Feedback value={result} />
      <div className="row wrap">
        <button onClick={() => run({ Op: 'assign', Mode: 'auto', Actor: id })}>恢复自动</button>
        <button
          className="primary flex"
          disabled={working || invalid || (goalMode && mode !== 'deposit' && !target)}
          onClick={send}
        >
          <Waypoints />
          {mode === 'guard' && e.Intercept ? '撤销护卫' : '下令 · ' + actions[mode]}
        </button>
      </div>
    </div>
  )
}

function Defense() {
  const { g, home, run, working, open, snap, choose } = usePlay()
  const [points, mark] = useState<Pos[]>([])
  const beacon = owned(g).find((e) => e.Level === 'T1' && e.Home === home?.ID && e.Cards?.includes('beacon'))
  const h = home
  const couriers = owned(g).filter((e) => e.Level === 'T2' && !e.Fixed)
  const [id, set] = useState(couriers[0]?.ID || '')
  const [result, report] = useState<Result>()
  if (!h || h.Disabled) return <Blocked />
  const act = async (mode: string) =>
    report(await run({ Op: 'defense', Actor: h.ID, Mode: mode, Target: mode === 'allow' ? id : '' }))
  const needed = ['lock', 'allow', 'intercept', 'factory'].filter((k) => !hasFamily(g, h, k))
  const train = () => run({ Op: 'train' }).then(report)
  return (
    <div className="stack">
      <div className="well">
        <h3>{h.Name}</h3>
        <Pair label="本地库存">{h.Bag?.credit || 0} credit</Pair>
        <Pair label="库存交接">
          {!h.Block
            ? '开放'
            : !h.Maintained
              ? '停缴失效'
              : h.Allowed
                ? '仅放行 ' + (g.Units[h.Allowed]?.Name || h.Allowed)
                : '封锁'}
        </Pair>
        <Pair label="投放拦截">{h.Intercept && h.Maintained ? '生效' : '未开启'}</Pair>
        <Pair label="维护费">
          {g.Config.Upkeep} credit / {g.Config.MaintainEvery} 步
        </Pair>
      </div>
      <Tip>
        先装载再布防。设置消耗行动费，首次启用另付首期维护费。完成投放后，此生产点将失能，无法自行解救。
      </Tip>
      <div className="chips">
        {needed.map((k) => (
          <button key={k} onClick={async () => report(await run({ Op: 'load', Actor: h.ID, Cards: [k] }))}>
            <Plus />
            {g.Cards[k].Name} · {g.Config.LoadFee} Chip
          </button>
        ))}
      </div>
      {couriers.length > 0 && <SelectUnit list={couriers} id={id} set={set} label="白名单 · 仅交付到此处" />}
      <div className="cols">
        <button disabled={working} onClick={() => act('open')}>
          开放并撤防
        </button>
        <button disabled={working} onClick={() => act('lock')}>
          封锁外部写入
        </button>
        <button disabled={working || !id} onClick={() => act('allow')}>
          封锁并放行交付
        </button>
        <button disabled={working} onClick={() => act('intercept')}>
          <ShieldCheck />
          拦截投放
        </button>
      </div>
      <Switch
        value={h.Auto}
        set={(v) => run({ Op: 'setAuto', Actor: h.ID, Enable: v }).then(report)}
        label="启用保留再生产"
      />
      <details className="well">
        <summary>房间调度 · 全房或选格</summary>
        <Tip>
          不选格时覆盖本房全部 225 格。仅控制本方移动单位，指令保存在地面调度信号中。每次成功设置消耗{' '}
          {g.Config.Fee} credit。
        </Tip>
        <div className="chips">
          {points.map((p) => (
            <button key={posKey(p)} onClick={() => mark((ps) => ps.filter((q) => !eq(q, p)))}>
              {coordinates(g, p)} ×
            </button>
          ))}
          <button
            onClick={() =>
              choose('选择本房小格，可重复添加', (p) => {
                if (roomId(g, p) !== roomId(g, h.At)) {
                  report({ OK: false, Message: '只能选择本房的小格' })
                  return
                }
                mark((ps) => (ps.some((q) => eq(q, p)) ? ps : [...ps, p]))
              })
            }
          >
            <Plus />
            地图选格
          </button>
          {!!points.length && <button onClick={() => mark([])}>清空</button>}
        </div>
        <div className="row wrap">
          {['hold', 'resume'].map((mode) => (
            <button
              key={mode}
              onClick={() => run({ Op: 'regulate', Actor: h.ID, Targets: points, Mode: mode }).then(report)}
            >
              {points.length ? points.length + ' 格' : '全房'}
              {mode === 'hold' ? '待命' : '行动'}
            </button>
          ))}
        </div>
        {beacon && (
          <>
            <Tip>
              试验信标位于 {coordinates(g, beacon.At)}，剩余 {beacon.Bag?.credit}{' '}
              credit。信标只能调整同格。测试中心 R03 可同时提交两级指令。
            </Tip>
            <div className="row">
              {['hold', 'resume'].map((mode) => (
                <button
                  key={mode}
                  onClick={() =>
                    run({
                      Op: 'write',
                      Name: '调度信号',
                      Actor: beacon.ID,
                      Target: h.ID,
                      At: beacon.At,
                      Mode: mode,
                    }).then(report)
                  }
                >
                  信标{mode === 'hold' ? '待命' : '行动'}
                </button>
              ))}
            </div>
          </>
        )}
      </details>
      {snap.Host && g.Sandbox && (
        <button className="primary" onClick={train}>
          <Play />
          启动本体投放训练
        </button>
      )}
      <Feedback value={result} />
      <button onClick={() => open('logs')}>查看拦截记录</button>
    </div>
  )
}
export default function Workshop() {
  const { panel } = usePlay()
  switch (panel) {
    case 'production':
      return <Production />
    case 'resources':
      return <Resources />
    case 'cards':
      return <Cards />
    case 'send':
      return <Dispatch />
    default:
      return <Defense />
  }
}
