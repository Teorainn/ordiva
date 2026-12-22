import { worldTitle } from './i18n/display'
import { language, local, setLanguage } from './language'
import { useState } from 'react'
import {
  BookOpen,
  Gamepad2,
  HardDrive,
  Network,
  Play,
  Plus,
  Power,
  Save,
  Users,
  FlaskConical,
  Wifi,
  LogOut,
  Globe2,
} from './icons'
import { ConfirmButton, usePlay, Field, NumberField, Pair, Switch, Tip } from './context'
import { modes } from './types'
import type { Spec } from './types'
import { Clipboard, Export } from './Dialogs'
import { api, standalone } from './net'
const choices = [
  { mode: 'tutorial', Icon: BookOpen, text: '一间房、一条采运路线，跟随引导体验。' },
  { mode: 'practice', Icon: Gamepad2, text: '单房空白练习，自己生产第一台采运机。' },
  { mode: 'live', Icon: Globe2, text: '持续运行。自己组合策略，无教学配给继承。' },
  { mode: 'bots', Icon: Users, text: '模拟玩家各自采运、生产、接敌。可以暂停。' },
  { mode: 'network', Icon: Network, text: '创建持续世界，再为每个席位分发邀请码。' },
  { mode: 'lab', Icon: FlaskConical, text: '与正式存档隔离，可复制、对照或回放。' },
]
export function Worlds({ preferred }: { preferred?: string }) {
  const { snap, g, run, open, working } = usePlay()
  const [mode, setMode] = useState(preferred || 'saves')
  const [spec, setSpec] = useState<Spec>({
    Mode: '',
    Seed: 1 + Math.floor(Math.random() * 2147483647),
    Name: '',
    Players: 3,
    Initial: 0,
    SourceInitial: 0,
    Cap: 1000,
    Period: 12,
    TickMS: 1000,
    Fee: 1,
    Upkeep: 1,
    MaintainEvery: 12,
    GrantEvery: 30,
    TokenGrant: 8,
    ChipGrant: 8,
    GenFee: 3,
    LoadFee: 2,
    Amount: 100,
    Blank: false,
    Extra: true,
    Scenario: '',
  })
  const [crossing, setCrossing] = useState(false)
  const patch = (data: Partial<Spec>) => setSpec((s) => ({ ...s, ...data }))
  const single = mode === 'tutorial' || mode === 'practice'
  const create = async () => {
    const setup: Spec = {
      ...spec,
      Mode: mode,
      Players: single ? 1 : spec.Players,
      Extra: !single && spec.Extra,
      Blank: mode === 'lab' && spec.Blank,
      Scenario: mode === 'lab' ? spec.Scenario : mode === 'network' && crossing ? 'crossing' : '',
    }
    const result = await run({ Op: 'create' }, { Spec: setup })
    if (result.OK) open('')
  }
  return (
    <div className="stack">
      <div className="seg">
        <button className={mode === 'saves' ? 'selected' : ''} onClick={() => setMode('saves')}>
          <HardDrive />
          存档
        </button>
        <button
          className={mode !== 'saves' ? 'selected' : ''}
          onClick={() => setMode(preferred || 'tutorial')}
        >
          <Plus />
          新建世界
        </button>
      </div>
      {mode === 'saves' ? (
        <>
          <div className="row wrap">
            <button className="primary" onClick={() => run({ Op: 'save' })}>
              <Save />
              保存当前进度
            </button>
            {g.Sandbox && g.Tick !== undefined && (
              <button onClick={() => run({ Op: 'copy' })}>复制试验存档</button>
            )}
          </div>
          <Tip>
            每次结算自动保存。{standalone ? '清除网站数据会删除本机存档。' : '后台会继续推进运行中的世界。'}
            复现和重置会创建一份独立存档。
          </Tip>
          {snap.Worlds?.map((s) => (
            <button
              key={s.ID}
              className={'list-choice ' + (s.ID === g.ID ? 'selected' : '')}
              onClick={async () => {
                if (s.ID !== g.ID) await run({ Op: 'open', Target: s.ID })
                open('')
              }}
            >
              <div className="flex">
                <h3 translate="no">{worldTitle(s.Name)}</h3>
                <p>
                  {modes[s.Mode]} · {s.Running ? '运行中' : '暂停'} ·{' '}
                  {new Date(s.Updated).toLocaleString(document.documentElement.lang)}
                </p>
                <small>{s.ID}</small>
              </div>
              {s.ID === g.ID ? '当前世界' : '打开'}
            </button>
          ))}
          {g.Sandbox && g.Tick !== undefined && !!snap.Marks?.length && (
            <details className="well">
              <summary>选择复现点 · 复制为暂停存档</summary>
              <div className="chips">
                {snap.Marks.map((m) => (
                  <button key={m.Seq + '_' + m.Tick} onClick={() => run({ Op: 'restore' }, { Mark: m })}>
                    t{m.Tick} · #{m.Seq}
                  </button>
                ))}
              </div>
            </details>
          )}
        </>
      ) : (
        <>
          <div className="cols">
            {choices
              .filter((c) => !standalone || c.mode !== 'network')
              .map(({ mode: key, text, Icon }) => (
                <button
                  key={key}
                  className={'list-choice ' + (key === mode ? 'selected' : '')}
                  onClick={() => setMode(key)}
                >
                  <Icon />
                  <div className="flex">
                    <h4>{modes[key]}</h4>
                    <p>{text}</p>
                  </div>
                </button>
              ))}
          </div>
          <div className="cols">
            <Field label="世界名称">
              <input
                placeholder="留空自动命名"
                maxLength={30}
                value={spec.Name}
                onChange={(e) => patch({ Name: e.target.value })}
              />
            </Field>
            <NumberField
              label="地图种子"
              value={spec.Seed}
              set={(Seed) => patch({ Seed })}
              min={1}
              max={2147483647}
            />
            {!single && (
              <>
                <NumberField
                  label="玩家人数"
                  value={spec.Players}
                  min={2}
                  max={6}
                  set={(Players) => patch({ Players })}
                />
                <Switch label="首名玩家多管一间房" value={spec.Extra} set={(Extra) => patch({ Extra })} />
              </>
            )}
            {mode === 'lab' && (
              <>
                <Field label="隔离场景">
                  <select value={spec.Scenario} onChange={(e) => patch({ Scenario: e.target.value })}>
                    <option value="">自由场景</option>
                    <option value="beacon">同格调度信标</option>
                    <option value="layers">地面与随身图层</option>
                    <option value="capacity">独立库存上限</option>
                    <option value="breach">T3 本体攻入</option>
                    <option value="root">T4 隔离撤防</option>
                    <option value="duel">等距跨界对战</option>
                    <option value="race">同步争格</option>
                  </select>
                </Field>
                <Switch label="空白资源注册表" value={spec.Blank} set={(Blank) => patch({ Blank })} />
              </>
            )}
          </div>
          {mode === 'network' && (
            <div className="well">
              <Switch label="附加双人争格演练" value={crossing} set={setCrossing} />
              {crossing && (
                <Tip>
                  第 1、2 席各从生产点支付 {101 + spec.Fee} credit 和 {5 * spec.LoadFee}{' '}
                  Chip。先锋机沿实际路线抵达房界并待命，双方点击准备后再争同一格。其余生产由玩家自行安排。
                </Tip>
              )}
            </div>
          )}
          <details className="well">
            <summary>试验参数</summary>
            <div className="cols">
              <NumberField
                label="初始 credit（0 使用预设）"
                value={spec.Initial}
                set={(Initial) => patch({ Initial })}
              />
              <NumberField
                label="起始负熵点存量（0 使用预设）"
                value={spec.SourceInitial}
                set={(SourceInitial) => patch({ SourceInitial })}
              />
              <NumberField
                label="整数库存上界（不含）"
                value={spec.Cap}
                set={(Cap) => patch({ Cap })}
                min={128}
              />
              <NumberField
                label="发行周期（步）"
                value={spec.Period}
                set={(Period) => patch({ Period })}
                min={2}
              />
              <NumberField
                label="每期最多发行"
                value={spec.Amount}
                set={(Amount) => patch({ Amount })}
                min={1}
              />
              <NumberField
                label="每步毫秒"
                value={spec.TickMS}
                set={(TickMS) => patch({ TickMS })}
                min={200}
                max={10000}
              />
              <NumberField
                label="每次行动费"
                value={spec.Fee}
                set={(Fee) => patch({ Fee })}
                min={1}
                max={5}
              />
              <NumberField
                label="防御维护周期（步）"
                value={spec.MaintainEvery}
                set={(MaintainEvery) => patch({ MaintainEvery })}
                min={1}
                max={10000}
              />
              <NumberField
                label="每期维护费"
                value={spec.Upkeep}
                set={(Upkeep) => patch({ Upkeep })}
                min={1}
                max={50}
              />
              <NumberField
                label="策略资源补给周期（步）"
                value={spec.GrantEvery}
                set={(GrantEvery) => patch({ GrantEvery })}
                min={1}
                max={10000}
              />
              <NumberField
                label="每期补给 Token"
                value={spec.TokenGrant}
                set={(TokenGrant) => patch({ TokenGrant })}
                min={1}
                max={80}
              />
              <NumberField
                label="每期补给 Chip"
                value={spec.ChipGrant}
                set={(ChipGrant) => patch({ ChipGrant })}
                min={1}
                max={80}
              />
              <NumberField
                label="每次生成所需 Token"
                value={spec.GenFee}
                set={(GenFee) => patch({ GenFee })}
                min={1}
                max={80}
              />
              <NumberField
                label="每张装载所需 Chip"
                value={spec.LoadFee}
                set={(LoadFee) => patch({ LoadFee })}
                min={1}
                max={80}
              />
            </div>
            <Tip>建局后固定。高费率需要更多启动资金，预设教程请先用默认值。新档不会影响已存在的世界。</Tip>
          </details>
          <button className="primary" onClick={create} disabled={working}>
            <Play />
            {mode === 'tutorial'
              ? '新建单房间演练'
              : mode === 'practice'
                ? '新建独立练习'
                : '创建' + modes[mode]}
          </button>
        </>
      )}
    </div>
  )
}
function NetworkPanel() {
  const { snap, g, run, open, leave, working, select } = usePlay()
  const race = g.Crossing
  const me = race && g.Units[race.Units[g.Me.ID]]
  const foe = race && g.Units[race.Units[g.Me.ID === 'p1' ? 'p2' : 'p1']]
  const [creating, setCreate] = useState(false),
    [address, setAddress] = useState('')
  const [adapters, setAdapters] = useState<string[]>()
  const [adapter, setAdapter] = useState('')
  const [adapterError, alertAdapter] = useState(false)
  const [addressError, setAddressError] = useState(false)
  const refreshAdapters = async () => {
    try {
      const options = await api<string[]>('interfaces')
      setAdapters(options)
      alertAdapter(false)
      setAdapter((previous) => (options.includes(previous) ? previous : options[0] || ''))
    } catch {
      alertAdapter(true)
    }
  }
  const lobby = snap.Lobby
  const join = () => {
    try {
      const u = new URL(address)
      if (
        u.protocol !== 'http:' ||
        !u.port ||
        u.username ||
        u.password ||
        !/^((127\.0\.0\.1)|(192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.\d+\.\d+|10\.\d+\.\d+\.\d+)$/.test(
          u.hostname,
        )
      )
        throw Error('private')
      window.open(u.origin, '_blank', 'noopener,noreferrer')
    } catch {
      setAddressError(true)
    }
  }
  if (creating) return <Worlds preferred="network" />
  return (
    <div className="stack">
      <div className="well">
        <h3 className="row">
          <Wifi />
          {lobby ? (lobby.LocalOnly ? '同机预检 · ' : '已连接 · ') + lobby.ID : '仅在本机运行'}
        </h3>
        <Pair label="世界标识">{g.ID}</Pair>
        <Pair label="当前身份">
          {g.Me.Name} · {g.Me.ID}
        </Pair>
        <Pair label="会话 / 设备">
          {snap.Session} / {snap.Device}
        </Pair>
        <Pair label="规则">
          {g.RuleVersion} · {g.DSLVersion}
        </Pair>
      </div>
      {lobby ? (
        <>
          <div className="row wrap">
            <b>加入地址</b>
            <code className="flex">{lobby.Address}</code>
            <Clipboard value={lobby.Address} />
          </div>
          {race && (
            <div className="well stack">
              <div className="row">
                <h3>房界争格</h3>
                <span className="toolgap" />
                <button
                  onClick={() => {
                    select(race.Target)
                    open('')
                  }}
                >
                  定位 {race.Target.X} , {race.Target.Y}
                </button>
              </div>
              {race.Seq ? (
                <>
                  <p className="good">
                    共同事件 #{race.Seq} · {race.Winner ? g.Seats[race.Winner] + ' 成功占位' : '双方未能进入'}
                  </p>
                  <Tip>回到账本查看移动和费用。双方可各自下令，进入跨房战斗。</Tip>
                  {me && foe && (
                    <button
                      disabled={working}
                      onClick={() =>
                        run({ Op: 'assign', Actor: me.ID, Mode: 'attack', Target: foe.ID, At: foe.At })
                      }
                    >
                      先锋机攻击对方
                    </button>
                  )}
                </>
              ) : (
                <>
                  <Pair label="第 1 席 / 第 2 席">
                    {race.Ready.p1 ? '已准备' : '待命'} / {race.Ready.p2 ? '已准备' : '待命'}
                  </Pair>
                  <Tip>双方准备后，同一步尝试进入空格。只有实际移动者支付行动费。</Tip>
                  <button
                    className="primary"
                    disabled={working || !lobby.Occupied.p2 || !!(race.Ready.p1 && race.Ready.p2)}
                    onClick={() => run({ Op: 'crossing', Enable: !race.Ready[g.Me.ID] })}
                  >
                    {!lobby.Occupied.p2 ? '等待第二席位加入' : race.Ready[g.Me.ID] ? '取消准备' : '准备争格'}
                  </button>
                </>
              )}
            </div>
          )}
          {Object.entries(g.Seats).map(([id, name]) => (
            <div className="well row wrap" key={id}>
              <strong>{name}</strong>
              <span className="muted">{id}</span>
              <span className="flex">
                {id === 'p1' ? '主机' : lobby.Occupied[id] ? '已入席' : '等待加入'}
              </span>
              {lobby.Codes?.[id] && (
                <>
                  <code>{lobby.Codes[id]}</code>
                  <Clipboard value={lobby.Codes[id]} />
                </>
              )}
              {snap.Host && id !== 'p1' && (
                <ConfirmButton
                  message={lobby.Occupied[id] ? '旧连接将失效，确认重发邀请码？' : undefined}
                  onConfirm={() => void run({ Op: 'renewLAN', Target: id })}
                >
                  重发
                </ConfirmButton>
              )}
            </div>
          ))}
          <Tip>
            {lobby.LocalOnly
              ? '仅供这台电脑的另一个浏览器或无痕窗口验证。不能作为跨设备局域网通过证据。'
              : '在另一台设备打开加入地址并输入对应席位的一次性邀请码。'}
            已入席包含暂时断线的设备，可通过原浏览器重连。
          </Tip>
          <div className="row wrap">
            <Export />
            {snap.Host ? (
              <button className="warn" onClick={() => run({ Op: 'endLAN' })}>
                结束联机会话
              </button>
            ) : (
              <button onClick={() => leave()}>
                <LogOut />
                退出席位
              </button>
            )}
          </div>
        </>
      ) : (
        <>
          <Tip>
            只在可信局域网开启。使用机内私有网卡与明文
            HTTP，适用于互通的家庭或测试网络。两台设备需要允许本机端口通讯。个人接口凭据由各自设备保管。
          </Tip>
          {snap.Host &&
            (g.Mode === 'network' ? (
              <>
                <div className="row wrap">
                  <div className="flex">
                    <Field label="主机网卡">
                      <select value={adapter} onChange={(e) => setAdapter(e.target.value)}>
                        <option value="">自动选择私有 IPv4</option>
                        {adapters?.map((ip) => (
                          <option key={ip}>{ip}</option>
                        ))}
                      </select>
                    </Field>
                  </div>
                  <button onClick={refreshAdapters}>刷新可用网卡</button>
                </div>
                {adapterError ? (
                  <Tip>无法读取本机网卡。请确认仍是联机世界的主机。</Tip>
                ) : adapters?.length === 0 ? (
                  <Tip>未发现私有 IPv4，连接到同一局域网后再刷新。</Tip>
                ) : null}
                <button
                  disabled={working}
                  className="primary"
                  onClick={() => run({ Op: 'startLAN', Name: adapter })}
                >
                  <Wifi />
                  开启局域网联机
                </button>
                <details className="well">
                  <summary>只有一台电脑</summary>
                  <Tip>
                    单独的临时回环入口。使用另一个浏览器或无痕窗口扮演来宾，不会开放给局域网内其他设备。
                  </Tip>
                  <button disabled={working} onClick={() => run({ Op: 'startLAN', Mode: 'loopback' })}>
                    开启同机双端预检
                  </button>
                </details>
              </>
            ) : (
              <button className="primary" onClick={() => setCreate(true)}>
                <Plus />
                新建联机世界
              </button>
            ))}
          <button onClick={() => open('worlds')}>打开已有联机存档</button>
        </>
      )}
      <hr />
      <Field label="作为客户端加入另一台主机">
        <div className="row">
          <input
            type="url"
            className="flex"
            placeholder="Host 提供的局域网地址"
            value={address}
            onChange={(e) => {
              setAddress(e.target.value)
              setAddressError(false)
            }}
          />
          <button onClick={join}>前往加入</button>
        </div>
      </Field>
      {addressError && (
        <p role="alert" className="warn">
          请输入 Host 提供的完整局域网地址，例如 http://192.168.1.8:32100
        </p>
      )}
    </div>
  )
}
export default function Management() {
  const { panel, g, snap, open, leave } = usePlay()
  if (panel === 'worlds') return snap.Host ? <Worlds /> : <NetworkPanel />
  if (panel === 'network') return <NetworkPanel />
  return (
    <div className="stack">
      <div className="well">
        <h3>Ordiva · 群岛</h3>
        <Field label={local('界面语言', 'Language')}>
          <select value={language()} onChange={(e) => setLanguage(e.target.value === 'zh' ? 'zh' : 'en')}>
            <option value="zh">{local('中文', 'Chinese')}</option>
            <option value="en">{local('英语', 'English')}</option>
          </select>
        </Field>
        <Pair label="世界">
          <span translate="no">{worldTitle(g.Name)}</span>
        </Pair>
        <Pair label="世界标识">{g.ID}</Pair>
        <Pair label="规则与策略版本">
          {g.RuleVersion} / {g.DSLVersion}
        </Pair>
        <Pair label="模拟模型">本地 · 无 API 费用</Pair>
        <Pair label="决策卡生成">个人接口或异地导入</Pair>
        <Pair label="自动保存">每次结算 · {standalone ? 'IndexedDB' : 'SQLite'}</Pair>
      </div>
      <div className="row wrap">
        <button onClick={() => open('globals')}>全局变量</button>
        {snap.Host && <button onClick={() => open('worlds')}>管理存档</button>}
        <Export />
      </div>
      <Tip>
        拖动平移，滚轮缩放，点选单位或空格检查。方向键选择相邻格，回车查看。演练中按空格运行或暂停。Esc 返回。
        {standalone ? '关闭标签页后，下次打开会补算离线时间。' : '关闭标签页不会停止 Host。'}
      </Tip>
      {snap.Host ? (
        <>
          <Tip>
            {standalone
              ? '存档只保存在这个浏览器里。请勿清除网站数据。'
              : '完全退出会关闭本机服务和联机。再次双击启动器时，运行中的世界按离线时长补算。'}
          </Tip>
          <ConfirmButton
            className="warn"
            message={standalone ? '保存并退出当前页面的游戏？' : '保存并关闭本机 Host？所有联机会话将结束。'}
            onConfirm={() => leave(true)}
          >
            <Power />
            {standalone ? '保存并退出' : '保存并退出 Host'}
          </ConfirmButton>
        </>
      ) : (
        <button onClick={() => leave()}>
          <LogOut />
          退出世界
        </button>
      )}
    </div>
  )
}
