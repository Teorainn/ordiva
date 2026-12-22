import { t, cardTitle } from './i18n/display'
import { useEffect, useRef, useState } from 'react'
import { Field, Tip, usePlay } from './context'
import { Clipboard } from './Dialogs'
import { saveFile } from './net'
import { cardPrompt } from './cardPrompt'
import { cardText, completeCard, normalize, sealProvider, secureProvider, unlockProvider } from './provider'
import type { Provider } from './provider'
import type { Entity, Result } from './types'

type Props = {
  actor: Entity
  mode: 'api' | 'external'
  onResult: (result: Result) => void
}

function readStored(key: string) {
  try {
    return localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

// The unlocked profile lives only in the personal API tab. Changing actor,
// seat, world or tab unmounts it and cancels any outstanding provider request.
export function Authoring({ actor, mode, onResult }: Props) {
  const { g, run, working } = usePlay()
  const slot = 'ordiva.provider.v1.' + g.ID + '.' + g.Me.ID
  const [stored, setStored] = useState(() => readStored(slot))
  const [restoring, restore] = useState('')
  const [config, setConfig] = useState<Provider>()
  const [endpoint, address] = useState('')
  const [model, choose] = useState('')
  const [apiKey, setKey] = useState('')
  const [password, setPassword] = useState('')
  const [goal, request] = useState('')
  const [draft, write] = useState('')
  const [version, revise] = useState('')
  const [notice, tell] = useState('')
  const [pending, pause] = useState(false)
  const current = useRef<AbortController | null>(null)
  useEffect(() => () => current.current?.abort(), [])
  const busy = pending || working
  const a = actor.Authoring
  if (!a) return <Tip>当前实体不支持自建策略，请选择可用的移动单位、哨塔或生产点。</Tip>
  const choices = Object.values(g.Cards).filter((c) => a.Families.includes(c.Family))
  const base = choices.find((c) => c.ID === version)
  const prompt = cardPrompt(g, actor, goal, base)
  const external = mode === 'external'
  const vault = restoring || stored
  const lock = () => {
    setConfig(undefined)
    setKey('')
    setPassword('')
    address('')
    choose('')
    restore('')
    tell('')
  }

  const save = async () => {
    if (busy) return
    pause(true)
    tell('')
    try {
      const value = vault
        ? await unlockProvider(vault, password)
        : normalize({ endpoint, model, key: apiKey })
      if (!stored) {
        const ciphertext = await sealProvider(value, password)
        try {
          localStorage.setItem(slot, ciphertext)
        } catch {
          tell('浏览器无法保存加密配置，请检查本地存储权限')
          return
        }
        setStored(ciphertext)
      }
      lock()
      setConfig(value)
    } catch (err) {
      tell(err instanceof Error ? err.message : '无法保存个人接口')
    } finally {
      pause(false)
    }
  }
  const forget = () => {
    if (!confirm(t('删除这台设备上本席位的加密配置？'))) return
    try {
      localStorage.removeItem(slot)
      setStored('')
      lock()
    } catch {
      tell('浏览器无法删除配置，请检查本地存储权限')
    }
  }
  const file = async (f: File | undefined) => {
    if (!f) return
    try {
      if (f.size > (external ? 8192 : 20000)) throw new Error()
      const text = await f.text()
      if (external) write(text)
      else restore(text)
      tell('')
    } catch {
      tell('文件过大或读取失败')
    }
  }
  const submit = async () => {
    if (busy || current.current) return
    const controller = new AbortController()
    current.current = controller
    pause(true)
    tell('')
    try {
      if (!external && (!config || g.Me.Token < g.Config.GenFee)) return
      const payload = external ? cardText(draft) : await completeCard(config!, prompt, controller.signal)
      if (controller.signal.aborted) return
      const result = await run({
        Op: external ? 'import' : 'generate',
        Mode: external ? undefined : 'player',
        Payload: payload,
        Actor: actor.ID,
      })
      if (!controller.signal.aborted) onResult(result)
    } catch (err) {
      tell(err instanceof Error ? err.message : '卡片生成失败')
    } finally {
      current.current = null
      pause(false)
    }
  }
  return (
    <div className="stack author">
      <div className="well stack">
        <Field label="新建或修改">
          <select value={version} onChange={(event) => revise(event.target.value)}>
            <option value="">新建决策卡</option>
            {choices.map((c) => (
              <option translate="no" key={c.ID} value={c.ID}>
                {cardTitle(c)} · v{c.Version}
              </option>
            ))}
          </select>
        </Field>
        <Field label="策略目标">
          <textarea
            rows={2}
            maxLength={600}
            value={goal}
            onChange={(e) => request(e.target.value)}
            placeholder="例如，携带 30 时回运，产点空了就提前返回"
          />
        </Field>
        <details open={external}>
          <summary>完整生成提示词</summary>
          <textarea
            className="code-field"
            aria-label="完整生成提示词"
            spellCheck={false}
            rows={9}
            readOnly
            value={prompt}
            onFocus={(e) => e.currentTarget.select()}
          />
          <div className="row wrap">
            <Clipboard value={prompt} />
            <span>复制提示词</span>
          </div>
        </details>
      </div>
      {external ? (
        <div className="well stack">
          <Tip>
            将提示词交给其他设备或网站的模型。粘贴结果或读取文件。导入不调用模型，不消耗 Token，装载另扣
            Chip。
          </Tip>
          <Field label="决策卡 JSON">
            <textarea
              className="code-field"
              spellCheck={false}
              rows={6}
              maxLength={8192}
              value={draft}
              onChange={(e) => write(e.target.value)}
            />
          </Field>
          <Field label="读取卡片文件">
            <input type="file" accept=".json,.txt" onChange={(e) => void file(e.target.files?.[0])} />
          </Field>
          <button className="primary" disabled={busy || !draft.trim()} onClick={submit}>
            校验并导入
          </button>
        </div>
      ) : !secureProvider() ? (
        <Tip>
          当前页面不是安全上下文。请在可信的本机或 HTTPS
          页面使用个人接口，或改用异地导入。请勿在明文局域网页面输入密钥。
        </Tip>
      ) : (
        <div className="well stack">
          {config ? (
            <>
              <h3>个人接口已解锁</h3>
              <code dir="ltr">{config.endpoint}</code>
              <code dir="ltr">{config.model}</code>
              <Tip>
                仅向上方服务发送提示词和密钥。服务商可能另行计费。游戏只接收候选卡。通过校验后扣{' '}
                {g.Config.GenFee} Token，当前余额 {g.Me.Token}。
              </Tip>
              {g.Me.Token < g.Config.GenFee && <Tip>Token 不足，未请求模型。</Tip>}
              <div className="row wrap">
                <button
                  className="primary flex"
                  onClick={submit}
                  disabled={busy || g.Me.Token < g.Config.GenFee}
                >
                  {pending ? '正在请求…' : '生成并校验'}
                </button>
                <button disabled={busy} onClick={lock}>
                  锁定
                </button>
              </div>
            </>
          ) : (
            <>
              <h3>{vault ? '解锁个人接口' : '注册个人接口'}</h3>
              {!vault && (
                <>
                  <Field label="接口地址">
                    <input
                      type="url"
                      dir="ltr"
                      placeholder="https://api.example.com/v1"
                      autoComplete="off"
                      autoCapitalize="none"
                      value={endpoint}
                      onChange={(e) => address(e.target.value)}
                    />
                  </Field>
                  <Field label="模型名称">
                    <input
                      dir="ltr"
                      autoComplete="off"
                      autoCapitalize="none"
                      value={model}
                      onChange={(e) => choose(e.target.value)}
                    />
                  </Field>
                  <Field label="API 密钥">
                    <input
                      type="password"
                      autoComplete="off"
                      value={apiKey}
                      onChange={(e) => setKey(e.target.value)}
                    />
                  </Field>
                  <Tip>
                    兼容 Chat
                    Completions。需要服务商允许浏览器跨域访问。请只使用可信地址。配置用独立口令在当前浏览器加密，切换页面后自动锁定。
                  </Tip>
                </>
              )}
              <Field label="本机口令">
                <input
                  type="password"
                  autoComplete="off"
                  placeholder="至少 12 个字符"
                  value={password}
                  maxLength={256}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </Field>
              <button className="primary" disabled={busy} onClick={save}>
                {vault ? '解锁接口' : '加密保存并解锁'}
              </button>
              {restoring && <button onClick={lock}>取消恢复</button>}
              {!vault && (
                <Field label="恢复加密配置">
                  <input type="file" accept=".json" onChange={(e) => void file(e.target.files?.[0])} />
                </Field>
              )}
            </>
          )}
          {stored && (
            <div className="row wrap">
              <button
                disabled={busy}
                onClick={() => saveFile(JSON.parse(stored), 'ordiva-provider.encrypted.json')}
              >
                导出加密配置
              </button>
              <button disabled={busy} className="warn" onClick={forget}>
                删除个人接口
              </button>
            </div>
          )}
          <Tip>更换设备、浏览器或本机端口前，请导出加密配置。口令丢失后无法恢复。</Tip>
        </div>
      )}
      {notice && (
        <p className="warn" role="alert">
          {notice}
        </p>
      )}
    </div>
  )
}
