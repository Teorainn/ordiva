import { ownerLabel, worldTitle, cardTitle, cardTextIsCustom } from './i18n/display'
import { local } from './language'
import {
  ArrowRight,
  ArrowLeft,
  Check,
  Play,
  Pause,
  RotateCcw,
  Boxes,
  CircuitBoard,
  Anvil,
  Route,
  ChevronRight,
  ShieldCheck,
  Crosshair,
  Diamond,
  MapPin,
  Layers,
  ScrollText,
  BookOpen,
  SlidersHorizontal,
  Truck,
  Target,
  Globe2,
  ListTree,
  ChevronDown,
  MousePointer2,
  Factory,
} from './icons'
import { ConfirmButton, RulePreview, IconButton, Pair, Tip, usePlay, XY, labelScope } from './context'
import type { Panel } from './context'
import type { Entity } from './types'
import { eq, idx, owned, pad, tileValues, upper, explain, roomId, toLocal } from './types'

export const lessons: { goal: string; title: string; body: string; action: string; panel: Panel }[] = [
  {
    goal: '将货物送到生产点',
    title: '完成首次交付',
    body: '启动默认策略。采运机会前往金色的负熵点，采集 credit 并送回生产点。',
    action: '运行默认策略',
    panel: '',
  },
  {
    goal: '生产一台预设移动单位',
    title: '生产预设单位',
    body: '打开生产台，检查配方、启动资金和出生格。推荐先用预设采运机。',
    action: '选择预设机型',
    panel: 'production',
  },
  {
    goal: '生产一台自选策略的移动单位',
    title: '组装新策略',
    body: '在生产台自选策略卡，组合一台新单位。给生产点装载「保留再生产」后，还能让它自己生产。',
    action: '自由组装',
    panel: 'production',
  },
  {
    goal: '装载一张自建回运卡',
    title: '创建一张回运卡',
    body: '选择采运机，通过个人接口、异地导入或本地模拟创建回运卡。校验后装载，运行时不会再次请求模型。',
    action: '生成或导入并装载',
    panel: 'cards',
  },
  {
    goal: '清除一处岩石',
    title: '打通受阻路线',
    body: '先造工程机或全能机，选中它后指定岩石。每次破障都会扣费，耐久归零时恢复通行和视线。',
    action: '下达破障指令',
    panel: 'send',
  },
  {
    goal: '加工一份木板',
    title: '制造与再加工',
    body: '先制造三份木材和一份石材，再用两份木材加工一份木板。留一份木材给下一课建墙。',
    action: '查看资源与配方',
    panel: 'resources',
  },
  {
    goal: '建造一座固定设施',
    title: '建造与交接',
    body: '用剩下的木材建墙，石材造塔，木板造库。靠近设施才能交接物资。选中己方城墙可让原生产点拆除。',
    action: '建造固定设施',
    panel: 'production',
  },
  {
    goal: '注册一种新的实物资源',
    title: '定义新资源',
    body: '选择「实物」，填写新名称和用途，例如铜矿和冶炼。保留正单价和零初始库存，提交给 T4 注册。',
    action: '打开资源登记',
    panel: 'variables',
  },
  {
    goal: '放行指定运输员',
    title: '封锁与放行',
    body: '封锁生产点的外部写入，观察运输员停在哪里。只放行它的交付。布防后再发起投放训练。',
    action: '配置本体防御',
    panel: 'defense',
  },
  {
    goal: '在独立练习中完成两次交付',
    title: '独立完成两轮',
    body: '进入独立练习，亲手生产、选卡和派遣。完成两次交付后，用本地收入生产下一台单位。',
    action: '新建独立练习',
    panel: 'worlds',
  },
]
function Coach() {
  const { g, snap, run, guide, lesson, open, working, select, setInspect } = usePlay()
  const l = lessons[guide]
  const achieved = g.Lessons ?? []
  const me = owned(g),
    first = me.find((u) => u.Kind === 'courier'),
    trips = me.reduce((a, u) => a + u.Trips, 0)
  if (!l) {
    return (
      <section className="coach">
        <h1>引导结束</h1>
        <p>
          已达成 {achieved.filter(Boolean).length} / {lessons.length} · 可随时回顾或继续自由练习。
        </p>
        <button className="primary" onClick={() => open('guide')}>
          <BookOpen /> 回顾课程
        </button>
      </section>
    )
  }
  const advance = () => lesson(guide + 1)
  const runLesson = () => {
    if (guide === 0) {
      if (!first) {
        open('production')
        return
      }
      void run({ Op: snap.Running ? 'pause' : 'play' })
    } else if (guide === 3 && first) {
      select(first.At, first.ID, false)
      open(l.panel)
    } else if (guide === lessons.length - 1 && g.Mode === 'practice') {
      open('production')
    } else open(l.panel)
  }
  const reset = async () => {
    const r = await run({ Op: 'reset' })
    if (r.OK) setInspect(false)
  }
  return (
    <>
      <section className="coach">
        <div className="guide-top">
          <button className="eyebrow" onClick={() => open('guide')}>
            <BookOpen /> {g.Mode === 'practice' ? '独立练习' : '单房间教程'} <ChevronDown />
          </button>
          <span className="fraction">
            <b>{pad(guide + 1)}</b> / {pad(lessons.length)}
          </span>
        </div>
        <div className="steps">
          {lessons.map((l, i) => (
            <button
              aria-label={'第' + (i + 1) + '课 ' + l.title}
              onClick={() => lesson(i)}
              key={i}
              className={i === guide ? 'current' : achieved[i] ? 'prev' : ''}
            />
          ))}
        </div>
        <h1>{l.title}</h1>
        <p>{l.body}</p>
        <div className="row lesson-goal">
          {achieved[guide] ? <Check /> : <Target />} {l.goal}
        </div>
        {guide === lessons.length - 1 && g.Mode === 'practice' && (
          <p>
            自主交付 {trips} / 2 次 · 当前单位 {me.filter((u) => u.Level === 'T2').length}
          </p>
        )}
        <div className="row guide-buttons">
          {guide > 0 && (
            <IconButton label="上一步" onClick={() => lesson(guide - 1)}>
              <ArrowLeft />
            </IconButton>
          )}
          <button disabled={working} className="primary flex" onClick={runLesson}>
            {guide === 0 ? (
              !first ? (
                <>
                  <Factory />
                  先生产采运机
                </>
              ) : snap.Running ? (
                <>
                  <Pause fill="currentColor" />
                  暂停演练
                </>
              ) : (
                <>
                  <Play fill="currentColor" />
                  {g.Tick ? '继续策略' : '运行默认策略'}
                </>
              )
            ) : guide === lessons.length - 1 && g.Mode === 'practice' ? (
              '生产第一台'
            ) : (
              l.action
            )}
          </button>
          <IconButton label="重开演练并保留旧档" onClick={reset}>
            <RotateCcw />
          </IconButton>
        </div>
        <div className="row lesson-controls">
          <button className="plain small flex" disabled={!achieved[guide]} onClick={advance}>
            <Check /> 完成本课
          </button>
          <button className="link" onClick={advance}>
            跳过本课 <ArrowRight />
          </button>
        </div>
      </section>
    </>
  )
}
function Machine({ u }: { u: Entity }) {
  const { g, open, select, run, working } = usePlay()
  const me = u.Owner === g.Me.ID
  return (
    <div className="machine-card">
      <div className="row machine-name">
        <div className={'unit-icon ' + (me ? '' : 'foe')}>
          {u.Level === 'T3' ? (
            <Factory />
          ) : u.Fixed ? (
            <Target />
          ) : u.Kind === 'courier' ? (
            <Truck />
          ) : (
            <Crosshair />
          )}
        </div>
        <div className="flex">
          <h3>{u.Name}</h3>
          <span className="muted">
            {u.Level} ·{' '}
            {u.Disabled ? '已失能' : u.Fixed ? '固定' : u.Hold ? '待命' : u.Returning ? '回运中' : '移动单位'}
          </span>
        </div>
        <button className="plain small" onClick={() => select(u.At, u.ID)}>
          <MapPin />
          <span>
            局部 <XY p={toLocal(g, u.At)} />
          </span>
        </button>
      </div>
      {u.VisibleInfo ? (
        <>
          <div className="pair-line">
            <div>
              <span>{u.Fixed ? '本地库存' : '随身余额'}</span>
              <b>
                <Diamond />
                {u.Bag?.credit ?? 0} <small>credit</small>
              </b>
            </div>
            {u.Level === 'T2' && !u.Fixed ? (
              <div>
                <span>已交付</span>
                <b>
                  {u.Trips} <small>{local('次', u.Trips === 1 ? 'trip' : 'trips')}</small>
                </b>
              </div>
            ) : (
              <div>
                <span>耐久</span>
                <b>
                  {u.HP} <small>/ {u.MaxHP}</small>
                </b>
              </div>
            )}
          </div>
          {u.Cargo > 0 && <Pair label="随身余额中待交货物">{u.Cargo} credit</Pair>}
          <div className="next-task">
            <Route />
            <div>
              <small>下一步</small>
              <strong>{u.Hint}</strong>
            </div>
          </div>
          {u.Why && (
            <div
              className={
                'reason ' +
                (g.Events.slice()
                  .reverse()
                  .find((x) => x.Actor === u.ID)?.OK === false
                  ? 'warn'
                  : '')
              }
            >
              {u.Why}
            </div>
          )}
          {me && !u.Disabled && u.Level !== 'T1' && (
            <div className="row compact-actions">
              {u.Kind === 'wall' && (
                <ConfirmButton
                  disabled={working || !g.Units[u.Home] || g.Units[u.Home].Disabled}
                  message={local(
                    `原生产点将支付 ${g.Config.Fee} 信用币 拆除此墙。材料不返还，墙内库存会丢失。确认拆除？`,
                    `The original factory will pay ${g.Config.Fee} Credit to dismantle this wall. Materials and stored goods will be lost. Continue?`,
                  )}
                  onConfirm={() => void run({ Op: 'dismantle', Actor: u.Home, Target: u.ID })}
                >
                  拆除城墙
                </ConfirmButton>
              )}
              {!u.Fixed && (
                <button
                  onClick={() =>
                    run({ Op: 'assign', Actor: u.ID, Mode: u.Hold || u.Order ? 'auto' : 'hold' })
                  }
                >
                  {u.Hold || u.Order ? '恢复自动' : '原地待命'}
                </button>
              )}
              {u.Level === 'T3' && (
                <button onClick={() => open('defense')}>
                  <ShieldCheck />
                  防御
                </button>
              )}
              <button
                className="flex"
                onClick={() => open(u.Level === 'T3' ? 'production' : u.Fixed ? 'cards' : 'send')}
              >
                {u.Level === 'T3' ? '生产单位' : u.Fixed ? '装载策略' : '调整指令'}
                <ChevronRight />
              </button>
            </div>
          )}
        </>
      ) : (
        <>
          {u.MaxHP > 0 && (
            <Pair label="耐久">
              {u.HP} / {u.MaxHP}
            </Pair>
          )}
          <Tip>只能观察外观，库存和规则未获授权。</Tip>
        </>
      )}
    </div>
  )
}
function Inspect() {
  const { g, focus, unit, select, open, setLayer, setInventory } = usePlay()
  const here = Object.values(g.Units).filter((e) => eq(e.At, focus)),
    cell = g.Cells[idx(g, focus)]
  const clock = eq(g.Clock?.At, focus)
  const r = g.Rooms[roomId(g, focus)]
  const vars = tileValues(g, 'entity').filter((d) => d.Name !== '核心稳定度' || unit?.Level === 'T4')
  return (
    <section className="inspector">
      <div className="section-head">
        <h3>
          <MousePointer2 />
          小格检查
        </h3>
        <span className="eyebrow">
          T3V {pad(r.ID + 1)} {eq(focus, r.Center) && '· 房间中心'}
        </span>
      </div>
      <div className="tile-coordinates">
        <div>
          局部坐标 <XY p={toLocal(g, focus)} />
        </div>
        <div>
          世界坐标 <XY p={focus} />
        </div>
      </div>
      {!cell ? (
        <Tip>此格在当前视野以外，无法读取。</Tip>
      ) : (
        <>
          <div className="chips">
            {here.map((e) => (
              <button
                key={e.ID}
                className={unit?.ID === e.ID ? 'selected' : ''}
                onClick={() => select(e.At, e.ID)}
              >
                {e.Level} · {e.Name}
              </button>
            ))}
            {clock && <button onClick={() => open('globals')}>T1 · 时钟</button>}
          </div>
          {unit && <Machine u={unit} />}
          {unit?.VisibleInfo && (
            <>
              <details open>
                <summary>实体变量与已装卡</summary>
                {vars.map((d) => (
                  <Pair key={d.Name} label={d.Name}>
                    {unit.Bag?.[d.Name] ?? d.Default}
                  </Pair>
                ))}
                <Pair label="归属">{ownerLabel(g, unit.Owner)}</Pair>
                <Pair label="内含价值">{unit.Value}</Pair>
                <Pair label="物理位置">{unit.Fixed ? '不可移动' : '可移动'}</Pair>
                {unit.Binding && <Pair label="绑定">{unit.Binding}</Pair>}
                {unit.Cards?.map((k) => {
                  const c = g.Cards[k]
                  return c ? (
                    <details key={k}>
                      <summary>
                        <span translate="no">{cardTitle(c)}</span> · v{c.Version} · {c.Source}
                      </summary>
                      <p translate={cardTextIsCustom(c) ? 'no' : undefined}>{c.Desc}</p>
                      <Pair label="触发条件">{explain(c.When)}</Pair>
                      <Pair label="范围 / 操作">
                        {c.Scope} / {c.Do}
                      </Pair>
                      <Pair label="引用">
                        {c.Uses?.map((i) => g.Cards[i]?.Name || '受限策略').join('、') || '无'}
                      </Pair>
                      {g.View.Debug && <RulePreview key={c.ID} card={c} />}
                    </details>
                  ) : (
                    <p key={k}>受限策略</p>
                  )
                })}
                {unit.Owner === g.Me.ID && !unit.Disabled && ['T2', 'T3'].includes(unit.Level) && (
                  <button className="link" onClick={() => open('cards')}>
                    管理此实体的策略
                  </button>
                )}
              </details>
            </>
          )}
          {r && (
            <details>
              <summary>
                房间 {pad(r.ID + 1)} · 已知 {r.Known} 格
              </summary>
              <Pair label="可见单位">{r.Units}</Pair>
              {r.Mine && <Pair label="调度信号">{r.Policy || '无'}</Pair>}
              {r.Last !== undefined && (
                <Pair label="上次结算 / 下次检查">
                  {r.Last} / {r.Next}
                </Pair>
              )}
              {g.View.Vision && g.View.Intel && <Pair label="激活源">{r.Sources?.join('、') || '无'}</Pair>}
            </details>
          )}
          <details open>
            <summary>地面变量</summary>
            {tileValues(g).map((d) => (
              <button
                className="value-tile"
                key={d.Name}
                onClick={() => {
                  setLayer(d.Name)
                  setInventory(false)
                }}
                title={d.Use}
              >
                <div>
                  <strong>{d.Name}</strong>
                  <small>
                    {d.Owner} · {labelScope[d.Scope]} · {d.IncludeMin ? '[' : '('}
                    {d.Min}, {d.Max}
                    {d.IncludeMax ? ']' : ')'} · 默认 {d.Default}
                  </small>
                </div>
                <span>{d.Type === 'bool' ? (cell[d.Name] ? '是' : '否') : (cell[d.Name] ?? d.Default)}</span>
                <Layers />
              </button>
            ))}
            <details>
              <summary>变量来源与权限</summary>
              {tileValues(g).map((d) => (
                <div key={d.Name} className="detail-text">
                  <b>
                    {d.Name} · v{d.Version}
                  </b>
                  <p>
                    cell/{idx(g, focus)}/{d.Name} · {d.Owner} 定义 ·{' '}
                    {d.Scope === 'stock'
                      ? '实物事务'
                      : d.Evolution
                        ? '定速演化'
                        : d.Name === '调度信号'
                          ? '房间指令与同格信标'
                          : d.Protected
                            ? '地形预设与授权动作'
                            : '逐格实例'}
                  </p>
                  <p>
                    {d.Use} · 当前可读，
                    {d.Protected || d.Scope === 'stock' ? '不能直接改写' : '仅限隔离调试写入'}
                  </p>
                </div>
              ))}
            </details>
            <Tip>实物单格最高 {upper(g.Defs.credit)} credit。地面与随身各自计量。</Tip>
            <button className="plain" onClick={() => open('globals')}>
              <Globe2 />
              {g.Clock ? '查看时间引用与全局变量' : '时间受限 · 查看全局变量'}
            </button>
          </details>
        </>
      )}
    </section>
  )
}
export default function Rail() {
  const { g, room, unit, home, inspect, setInspect, open, select } = usePlay()
  const tutorial = g.Mode === 'tutorial' || g.Mode === 'practice'
  const focus = unit || home
  return (
    <aside className="rail">
      <div className="rail-scroll">
        <nav className="rail-nav">
          <button className={!inspect ? 'on' : ''} onClick={() => setInspect(false)}>
            {tutorial ? <BookOpen /> : <ListTree />}
            {tutorial ? '引导' : '概览'}
          </button>
          <button className={inspect ? 'on' : ''} onClick={() => setInspect(true)}>
            <SlidersHorizontal />
            检查器
          </button>
          <button onClick={() => open('logs')}>
            <ScrollText />
            账本
          </button>
        </nav>
        {!inspect && tutorial && <Coach />}
        {!inspect && !tutorial && (
          <section className="coach">
            <div className="guide-top">
              <span className="eyebrow">
                {g.Me.Name} · {g.Me.ID}
              </span>
              <span>房间 {pad(room + 1)}</span>
            </div>
            <h1 translate="no">{worldTitle(g.Name)}</h1>
            <p>管理 {g.Rooms.filter((r) => r.Mine).length} 间房。生产点只使用已送达本地的物资。</p>
            <div className="chips">
              {owned(g)
                .filter((u) => u.Level === 'T3')
                .map((u) => (
                  <button key={u.ID} onClick={() => select(u.At, u.ID)}>
                    {u.Name} · {u.Bag?.credit || 0}
                  </button>
                ))}
            </div>
            <button className="primary full" onClick={() => open('entities')}>
              <Boxes />
              查看我的单位
            </button>
          </section>
        )}
        {!inspect && focus && (
          <section className="actor">
            <div className="section-head">
              <span className="eyebrow">当前选中</span>
              <button className="link" onClick={() => setInspect(true)}>
                查看详情 <ArrowRight />
              </button>
            </div>
            <Machine u={focus} />
          </section>
        )}
        {inspect && <Inspect />}
      </div>
      <nav className="dock">
        <button onClick={() => open('production')}>
          <Factory />
          生产
        </button>
        <button onClick={() => open('cards')}>
          <CircuitBoard />
          策略
        </button>
        <button onClick={() => open('resources')}>
          <Anvil />
          制造
        </button>
        <button onClick={() => open('defense')}>
          <ShieldCheck />
          防御
        </button>
      </nav>
    </aside>
  )
}
