import { useState } from 'react'
import {
  Eye,
  FolderClock,
  Code2,
  ClipboardCheck,
  FlaskConical,
  Download,
  Play,
  ChevronRight,
  Database,
  RotateCw,
  ShieldCheck,
  Plus,
  BookOpen,
} from './icons'
import { api, saveFile } from './net'
import { usePlay, Pair, Tip, NumberField, Field, Switch, labelScope } from './context'
import { owned, credits, xy, unitsLabel, explain, stock } from './types'
import type { Check, Clause, Variable, Card, Result, Recipe, Stock } from './types'
import { Export } from './Dialogs'
import { Feedback } from './Workshop'
import { AmountField } from './PricePreview'
import { Worlds } from './Management'

function TestCenter() {
  const [results, set] = useState<Check[]>([]),
    [busy, wait] = useState(false),
    [search, match] = useState('')
  const { g, signal } = usePlay()
  const run = async (id = '') => {
    wait(true)
    try {
      const data = await api<Check[]>('checks?id=' + id)
      set((old) => (id ? old.map((c) => (c.ID === id ? data[0] : c)) : data))
    } catch {
      signal({ OK: false, Message: '无法启动隔离测试，请检查 Host 调试授权' })
    } finally {
      wait(false)
    }
  }
  return (
    <div className="stack">
      <Tip>
        使用独立的种子 731
        存档运行引擎断言。每条结果只代表当前层面的检查。图形实测与两台设备的验收需另附证据。
      </Tip>
      <div className="row wrap">
        <button className="primary" onClick={() => run()} disabled={busy}>
          <Play />
          {busy ? '运行中…' : '运行全部检查'}
        </button>
        <button
          disabled={!results.length}
          onClick={() =>
            saveFile(
              {
                Created: new Date().toISOString(),
                Rules: g.RuleVersion,
                DSL: g.DSLVersion,
                Layer: '独立引擎',
                Results: results,
              },
              'Ordiva-checks.json',
            )
          }
        >
          <Download />
          导出检查报告
        </button>
        <Export />
      </div>
      {results.length > 0 && (
        <>
          <div className="chips">
            {['', '通过', '失败', '未执行', '受阻'].map((key) => (
              <button key={key} onClick={() => match(key)} className={search === key ? 'selected' : ''}>
                {key || '全部'} {results.filter((r) => !key || r.Status === key).length}
              </button>
            ))}
          </div>
          <div className="ledger">
            {results
              .filter((r) => !search || r.Status === search)
              .map((r) => (
                <details key={r.ID}>
                  <summary>
                    <code>{r.ID}</code>
                    <span className="flex">{r.Title}</span>
                    <b className={r.Status === '通过' ? 'good' : r.Status === '失败' ? 'warn' : 'muted'}>
                      {r.Status}
                    </b>
                  </summary>
                  <div className="well">
                    <p>{r.Detail}</p>
                    {r.Trace?.map((t, i) => (
                      <p key={i}>{t}</p>
                    ))}
                    <button onClick={() => run(r.ID)} disabled={busy}>
                      <RotateCw />
                      复跑本项
                    </button>
                  </div>
                </details>
              ))}
          </div>
        </>
      )}
    </div>
  )
}
function Rules() {
  const { g, run, unit, working } = usePlay()
  const options = Object.values(g.Cards).filter((c) => c.Scope === 'T2' || c.Scope === 'T3')
  const [base, set] = useState(g.Cards['return'] || options[0])
  const [name, rename] = useState(base.Name + ' · 副本')
  const [early, earlySet] = useState(base.When.Op === 'or'),
    [amount, limit] = useState(base.Amount)
  const [op, compare] = useState(base.When.Op),
    [field, change] = useState(base.When.Field || 'balance'),
    [value, num] = useState(base.When.N || 0)
  const [target, assign] = useState(unit?.ID || '')
  const [result, report] = useState<Result>()
  const possible = owned(g).filter((e) => e.Level === base.Scope && !e.Disabled)
  const id = possible.find((e) => e.ID === target)?.ID || possible[0]?.ID
  const isHaul = base.Do === 'haul'
  const select = (c: typeof base) => {
    set(c)
    rename(c.Name + ' · 副本')
    earlySet(c.When.Op === 'or')
    limit(c.Amount)
    compare(c.When.Op)
    change(c.When.Field || 'balance')
    num(c.When.N || 0)
    report(undefined)
  }
  const ge: Clause = { Op: 'ge', Field: 'cargo', N: amount }
  const rule: Clause = isHaul
    ? early
      ? {
          Op: 'or',
          Args: [
            ge,
            {
              Op: 'and',
              Args: [
                { Op: 'eq', Field: 'available', N: 0 },
                { Op: 'gt', Field: 'cargo', N: 0 },
              ],
            },
          ],
        }
      : ge
    : op === 'always'
      ? { Op: 'always' }
      : { Op: op, Field: field, N: value }
  const draft: Card = {
    ...base,
    Name: name,
    Desc: explain(rule) + ' → ' + g.Cards[base.Family].Name,
    When: rule,
    Amount: amount,
  }
  const publish = async (action: 'trial' | 'publish') =>
    report(await run({ Op: action, Actor: id, Draft: draft }))
  return (
    <div className="stack">
      <Tip>编辑会复制一个版本。试跑在独立副本执行 8 步，发布后再明确装载才影响当前实体。</Tip>
      <Field label="从已有版本复制">
        <select value={base.ID} onChange={(e) => select(g.Cards[e.target.value])}>
          {options.map((c) => (
            <option key={c.ID} value={c.ID}>
              {c.Scope} · {c.Name} v{c.Version}
            </option>
          ))}
        </select>
      </Field>
      <Field label="新名称">
        <input maxLength={48} value={name} onChange={(e) => rename(e.target.value)} />
      </Field>
      {isHaul ? (
        <div className="cols">
          <NumberField label="回运阈值" value={amount} set={limit} min={1} />
          <Switch value={early} set={earlySet} label="产点空了就先返回" />
        </div>
      ) : (
        <>
          <div className="cols">
            <Field label="比较条件">
              <select value={op} onChange={(e) => compare(e.target.value)}>
                {Object.entries({
                  always: '始终',
                  ge: '大于等于',
                  gt: '大于',
                  lt: '小于',
                  le: '小于等于',
                  eq: '等于',
                }).map(([key, text]) => (
                  <option key={key} value={key}>
                    {text}
                  </option>
                ))}
              </select>
            </Field>
            {op !== 'always' && (
              <>
                <Field label="条件来源">
                  <select value={field} onChange={(e) => change(e.target.value)}>
                    {Object.entries({
                      balance: '余额',
                      hp: '耐久',
                      cargo: '货物',
                      available: '产点存量',
                      tick: 'tick',
                    }).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </Field>
                <NumberField label="阈值" value={value} set={num} />
              </>
            )}
            {['gather', 'factory'].includes(base.Do) && (
              <NumberField
                label={base.Do === 'factory' ? '保留余额' : '采集上限'}
                value={amount}
                set={limit}
              />
            )}
          </div>
        </>
      )}
      <div className="well">
        <Pair label="原版本">
          {explain(base.When)} · {base.Amount}
        </Pair>
        <Pair label="新版本">
          {explain(rule)} · {amount}
        </Pair>
        <Pair label="实际行动费 / 装载费">
          {g.Config.Fee} credit / {g.Config.LoadFee} Chip
        </Pair>
        <details>
          <summary>查看结构化 DSL</summary>
          <pre>{JSON.stringify(draft, null, 2)}</pre>
        </details>
      </div>
      <Field label="目标实体">
        <select value={id || ''} onChange={(e) => assign(e.target.value)}>
          {possible.length === 0 && <option value="">请先生产对应的单位</option>}
          {possible.map((e) => (
            <option value={e.ID} key={e.ID}>
              {unitsLabel(e)}
            </option>
          ))}
        </select>
      </Field>
      <div className="row wrap">
        <button onClick={() => publish('trial')} disabled={working || !id}>
          <Play />
          校验并试跑
        </button>
        <button className="primary" disabled={working || !id} onClick={() => publish('publish')}>
          发布新版本
        </button>
        <button
          disabled={!id || working}
          onClick={async () => report(await run({ Op: 'load', Actor: id, Cards: [result?.Card || base.ID] }))}
        >
          {result?.Card ? '装载新版本' : '装载所选版本'}
        </button>
      </div>
      <Feedback value={result} />
    </div>
  )
}
const initial: Variable = {
  Name: '',
  Use: '',
  Owner: 'T4',
  Type: 'int',
  Scope: 'stock',
  IncludeMin: true,
  IncludeMax: false,
  Min: 0,
  Max: 1000,
  Default: 0,
  Cents: 1000,
  Protected: false,
  Version: 1,
}
function Variables() {
  const { g, home, unit, focus, run, setLayer, setInventory, open, working } = usePlay()
  const [section, tab] = useState('register')
  const [v, set] = useState<Variable>({ ...initial, Max: g.Config.Cap }),
    [result, report] = useState<Result>()
  const patch = (d: Partial<Variable>) => set((prev) => ({ ...prev, ...d }))
  const [value, num] = useState(0),
    [name, which] = useState('')
  const [draft, update] = useState<Recipe>({ Name: '', Use: '', In: { credit: 11 }, Out: {}, Loss: 100 })
  const stocks = Object.values(g.Defs).filter((d) => d.Scope === 'stock')
  const cost = (s: Stock) => Object.entries(s).reduce((sum, [k, n]) => sum + n * (g.Defs[k]?.Cents || 0), 0)
  const changeRecipe = (key: 'In' | 'Out', item: string, n: number) => {
    const values = { ...draft[key] }
    if (n > 0) values[item] = n
    else delete values[item]
    update({ ...draft, [key]: values })
  }
  const admin = g.View.Debug && g.Sandbox
  return (
    <div className="stack">
      <div className="seg">
        <button className={section === 'register' ? 'selected' : ''} onClick={() => tab('register')}>
          登记变量
        </button>
        <button className={section === 'recipe' ? 'selected' : ''} onClick={() => tab('recipe')}>
          登记配方
        </button>
        {admin && (
          <button className={section === 'adjust' ? 'selected' : ''} onClick={() => tab('adjust')}>
            检查与赋值
          </button>
        )}
      </div>
      {section === 'register' ? (
        <>
          <Tip>注册只创建定义。实物初始为零，通过制造获得。定义通过 T4 校验后，图层会立即出现。</Tip>
          <div className="cols">
            <Field label="名称">
              <input placeholder="如 铜矿" value={v.Name} onChange={(e) => patch({ Name: e.target.value })} />
            </Field>
            <Field label="用途">
              <input
                placeholder="如 导线原料"
                value={v.Use}
                onChange={(e) => patch({ Use: e.target.value })}
              />
            </Field>
            <Field label="作用域">
              <select
                value={v.Scope}
                onChange={(e) =>
                  patch({
                    Scope: e.target.value,
                    Evolution: null,
                    Cents: e.target.value === 'stock' ? 1000 : 0,
                  })
                }
              >
                {Object.entries(labelScope).map(([key, n]) => (
                  <option key={key} value={key}>
                    {n}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="类型">
              <select
                disabled={v.Scope === 'stock'}
                value={v.Type}
                onChange={(e) =>
                  patch({
                    Type: e.target.value as 'int' | 'bool',
                    Min: 0,
                    Max: e.target.value === 'bool' ? 2 : 1000,
                    IncludeMin: true,
                    IncludeMax: false,
                  })
                }
              >
                <option value="int">整数</option>
                <option value="bool">布尔值</option>
              </select>
            </Field>
            <NumberField label="下界" value={v.Min} min={-1000000} set={(Min) => patch({ Min })} />
            <NumberField label="上界" value={v.Max} set={(Max) => patch({ Max })} />
            <Switch label="包含下界" value={v.IncludeMin} set={(IncludeMin) => patch({ IncludeMin })} />
            <Switch label="包含上界" value={v.IncludeMax} set={(IncludeMax) => patch({ IncludeMax })} />
            <NumberField label="默认值" value={v.Default} set={(Default) => patch({ Default })} />
            {v.Scope === 'stock' && (
              <AmountField label="登记单价（credit）" cents={v.Cents} set={(Cents) => patch({ Cents })} />
            )}
            {['cell', 'global'].includes(v.Scope) && (
              <Switch
                label="定时线性自增"
                value={!!v.Evolution}
                set={(on) =>
                  patch({
                    Evolution: on
                      ? {
                          Mode: 'linear',
                          Delta: 1,
                          Start: 0,
                          Period: 1,
                          Limit: v.Max - (v.IncludeMax ? 0 : 1),
                        }
                      : null,
                  })
                }
              />
            )}
            {v.Evolution && (
              <>
                <NumberField
                  label="周期"
                  min={1}
                  value={v.Evolution.Period}
                  set={(Period) => patch({ Evolution: { ...v.Evolution!, Period } })}
                />
                <NumberField
                  label="周期增量"
                  value={v.Evolution.Delta}
                  set={(Delta) => patch({ Evolution: { ...v.Evolution!, Delta } })}
                />
              </>
            )}
          </div>
          <button
            className="primary"
            disabled={!home || working}
            onClick={async () => report(await run({ Op: 'register', Actor: home?.ID, Variable: v }))}
          >
            <Plus />
            提交给 T4 注册
          </button>
          {g.Defs[v.Name] && ['stock', 'cell'].includes(v.Scope) && (
            <button
              onClick={() => {
                setLayer(v.Name)
                setInventory(false)
                open('')
              }}
            >
              查看 {v.Name} 图层
            </button>
          )}
        </>
      ) : section === 'recipe' ? (
        <>
          <div className="cols">
            <Field label="配方名称">
              <input value={draft.Name} onChange={(e) => update({ ...draft, Name: e.target.value })} />
            </Field>
            <Field label="产物用途">
              <input value={draft.Use} onChange={(e) => update({ ...draft, Use: e.target.value })} />
            </Field>
          </div>
          {stocks.map((s) => (
            <div className="row recipe-input" key={s.Name}>
              <div className="flex">
                <h4>{s.Name}</h4>
                <small>单价 {credits(s.Cents)}</small>
              </div>
              <NumberField
                label="投入"
                value={draft.In[s.Name] || 0}
                set={(n) => changeRecipe('In', s.Name, n)}
              />
              <NumberField
                label="产出"
                value={draft.Out[s.Name] || 0}
                set={(n) => changeRecipe('Out', s.Name, n)}
              />
            </div>
          ))}
          <AmountField
            label="最低损耗（credit）"
            cents={draft.Loss}
            set={(Loss) => update({ ...draft, Loss })}
          />
          <div className="well">
            <Pair label="输入">{stock(draft.In)}</Pair>
            <Pair label="全部产物">{stock(draft.Out)}</Pair>
            <Pair label="估值变化">
              {credits(cost(draft.In))} → {credits(cost(draft.Out))}
            </Pair>
            <Pair label="净损耗">{credits(cost(draft.In) - cost(draft.Out))}</Pair>
          </div>
          <button
            className="primary"
            onClick={async () => report(await run({ Op: 'registerRecipe', Actor: home?.ID, Recipe: draft }))}
          >
            校验并注册配方
          </button>
          <button onClick={() => open('resources')}>前往实际制造</button>
        </>
      ) : (
        <>
          <Tip>仅在独立试验内写入获准变量。不能通过调试面板增加库存。按名称恢复已隐藏变量。</Tip>
          <Field label={'变量名称 · 当前格 ' + xy(focus)}>
            <input value={name} onChange={(e) => which(e.target.value)} />
          </Field>
          <div className="chips">
            {Object.keys(g.Defs).map((k) => (
              <button key={k} onClick={() => which(k)}>
                {k}
              </button>
            ))}
          </div>
          <NumberField label="写入值" value={value} min={-1000000} set={num} />
          <div className="row wrap">
            <button
              onClick={async () =>
                report(await run({ Op: 'setVar', Name: name, Actor: unit?.ID, At: focus, Value: value }))
              }
            >
              校验并写入
            </button>
            {[false, true].map((on) => (
              <button
                key={String(on)}
                onClick={async () => report(await run({ Op: 'revealVar', Name: name, Enable: on }))}
              >
                {on ? '恢复权限' : '收回权限'}
              </button>
            ))}
          </div>
        </>
      )}
      <Feedback value={result} />
    </div>
  )
}
function Models() {
  const { g, open } = usePlay()
  const [live, on] = useState(false)
  return (
    <div className="stack">
      <div className="seg">
        <button className={!live ? 'selected' : ''} onClick={() => on(false)}>
          模拟模型
        </button>
        <button className={live ? 'selected' : ''} onClick={() => on(true)}>
          真实模型
        </button>
      </div>
      {live ? (
        <div className="well">
          <h3>Host 连接 · 未启用</h3>
          <p>本版仅运行模拟路径。真实接口已保留，未配置 API，未下载或调用模型。真实验收未执行。</p>
          <fieldset disabled>
            <Field label="兼容服务">
              <input placeholder="HTTPS 接口地址" />
            </Field>
            <Field label="模型名称">
              <input placeholder="未配置" />
            </Field>
            <Field label="密钥">
              <input type="password" placeholder="当前不接收密钥" autoComplete="off" />
            </Field>
            <button>授权连接并复试</button>
          </fieldset>
        </div>
      ) : (
        <>
          <div className="well">
            <h3>确定性回运规则 · 本地模拟</h3>
            <Pair label="可用 Token">
              {g.Me.Token} / {g.Config.TokenMax}
            </Pair>
            <Pair label="可用 Chip">
              {g.Me.Chip} / {g.Config.ChipMax}
            </Pair>
            <Pair label="生成 / 实际装载">
              {g.Me.Generated} / {g.Me.Loaded} 次
            </Pair>
            <Pair label="单次生成 / 每份装载">
              {g.Config.GenFee} Token / {g.Config.LoadFee} Chip
            </Pair>
            <Pair label="累计支出">
              {g.Me.TokenSpent} Token / {g.Me.ChipSpent} Chip
            </Pair>
            <Pair label="真实费用">0</Pair>
            <Tip>
              每 {g.Config.GrantEvery} 步补发 {g.Config.TokenGrant} Token、{g.Config.ChipGrant} Chip
              。同一玩家、模型、目标和能力可复用卡版本。执行已装卡的条件判断不扣 Token 和 Chip。
            </Tip>
          </div>
          <button className="primary" onClick={() => open('cards')}>
            <FlaskConical />
            模拟生成、校验与装载
          </button>
          {g.Events.filter((e) => e.Action === '生成' || e.Action === '复用' || e.Action === '装载')
            .reverse()
            .map((e) => (
              <div className="well" key={e.Seq}>
                <b>
                  #{e.Seq} · {e.Action} · {e.Token} Token / {e.Chip} Chip
                </b>
                <p>{e.Reason}</p>
              </div>
            ))}
        </>
      )}
    </div>
  )
}
function Center() {
  const { g, run, open, snap } = usePlay()
  const [scene, create] = useState(false),
    [n, set] = useState(10)
  if (scene) return <Worlds preferred="lab" />
  const v = g.View
  const cards = [
    ['rules', '策略与预设', '复制、编辑、校验、试跑与版本装载', Code2],
    ['variables', '变量与配方', '动态注册、估值、图层、权限', Database],
    ['models', '模型与用量', '模拟数据与真实接口状态', FlaskConical],
    ['checks', '图形化测试中心', '隔离复现、逐条复验和导出', ClipboardCheck],
    ['logs', '事件与账本', '动作、费用和结果追踪', BookOpen],
    ['worlds', '复现与存档', '复制试验、重开及恢复', FolderClock],
  ] as const
  return (
    <div className="stack">
      <div className="row wrap">
        <b className="badge">{g.Sandbox ? '隔离演练' : '持续世界 · 只读诊断'}</b>
        <span className="flex muted">
          {g.Name} · 种子 {g.Spec?.Seed}
        </span>
        <button onClick={() => create(true)}>
          <Plus />
          新建隔离场景
        </button>
      </div>
      <div className="well">
        <div className="row between wrap">
          <h3 className="row">
            <Eye />
            当前观察者
          </h3>
          <select
            aria-label="切换观察者"
            value={g.Me.ID}
            disabled={!g.Sandbox}
            onChange={(e) =>
              run(
                { Op: 'viewer' },
                { Viewer: { Player: e.target.value, Debug: true, Vision: false, Intel: false } },
              )
            }
          >
            {Object.entries(g.Seats).map(([id, name]) => (
              <option value={id} key={id}>
                {id} · {name}
              </option>
            ))}
          </select>
        </div>
        <div className="cols">
          <Switch
            disabled={!g.Sandbox}
            label="全视觉"
            value={v.Vision}
            set={(Vision) => run({ Op: 'viewer' }, { Viewer: { ...v, Vision } })}
          />
          <Switch
            disabled={!g.Sandbox}
            label="全情报"
            value={v.Intel}
            set={(Intel) => run({ Op: 'viewer' }, { Viewer: { ...v, Intel } })}
          />
        </div>
        <Tip>视觉扩展地图可见范围。情报只展开已可见实体的资料。切换身份会清除额外权限。</Tip>
        {g.Sandbox && (
          <Switch
            label="隐藏底层时钟"
            value={g.Tick === undefined}
            set={(Enable) => run({ Op: 'hideTick', Enable })}
          />
        )}
      </div>
      {g.Sandbox && (
        <div className="row wrap">
          <NumberField label="暂停时推进步数" value={n} min={1} max={300} set={set} />
          {snap.Running ? (
            <button onClick={() => run({ Op: 'pause' })}>暂停</button>
          ) : (
            <button onClick={() => run({ Op: 'step', Amount: n })}>
              <Play />
              推进
            </button>
          )}
          <button onClick={() => run({ Op: 'reset' })}>
            <RotateCw />
            复位到新档
          </button>
        </div>
      )}
      {g.Spec?.Scenario === 'root' && (
        <div className="row wrap">
          <button className="warn" onClick={() => run({ Op: 'disarm', Enable: true })}>
            撤去中枢拦截
          </button>
          <button onClick={() => run({ Op: 'train' })}>发起同格投放</button>
        </div>
      )}
      <div className="cols">
        {cards.map(([key, title, desc, Icon]) => (
          <button key={key} className="list-choice" onClick={() => open(key)}>
            <Icon />
            <div className="flex">
              <h4>{title}</h4>
              <p>{desc}</p>
            </div>
            <ChevronRight />
          </button>
        ))}
      </div>
      <div className="row wrap">
        <Export />
        <button
          onClick={async () => {
            await run(
              { Op: 'viewer' },
              { Viewer: { Player: 'p1', Debug: false, Vision: false, Intel: false } },
            )
            open('')
          }}
        >
          <ShieldCheck />
          退出调试身份
        </button>
      </div>
    </div>
  )
}
export default function Debug() {
  const { panel, g, snap } = usePlay()
  if (panel === 'variables') return <Variables />
  if (!snap.Host || !g.View.Debug) return <Tip>请先通过本机 Host 的调试中心进入。</Tip>
  if (panel === 'models') return <Models />
  if (panel === 'rules') return <Rules />
  if (panel === 'checks') return <TestCenter />
  return <Center />
}
