// This module has no dependency on the game transport. Only the card JSON
// returned by completeCard can enter the ordinary game registration flow.
export type Provider = { endpoint: string; model: string; key: string }
export const secureProvider = () => window.isSecureContext && !!globalThis.crypto?.subtle
const enc = new TextEncoder()
const vaultVersion = 'ordiva.player-api.v1'
const maxResponse = 128 * 1024

export function normalize(p: Provider): Provider {
  if (!secureProvider()) throw new Error('请在本机或 HTTPS 页面使用个人接口')
  let url: URL
  try {
    url = new URL(p.endpoint.trim())
  } catch {
    throw new Error('请填写完整的接口地址')
  }
  const local = url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname)
  if (
    (!local && url.protocol !== 'https:') ||
    url.origin === location.origin ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    p.endpoint.length > 1024
  )
    throw new Error('接口须使用 HTTPS 或本机回环地址，不能使用游戏地址、查询参数或内嵌凭据')
  const path = url.pathname.replace(/\/+$/, '')
  url.pathname = path.endsWith('/chat/completions') ? path : (path || '/v1') + '/chat/completions'
  const model = p.model.trim(),
    key = p.key.trim()
  if (!model || model.length > 200 || /[\x00-\x1f\x7f]/.test(model)) throw new Error('请检查模型名称')
  if (!/^[!-~]{1,2048}$/.test(key)) throw new Error('请填写有效的 API 密钥')
  if (key.length >= 8 && (model.includes(key) || url.href.includes(key)))
    throw new Error('请勿在地址或模型名中放入密钥')
  return { endpoint: url.href, model, key }
}

function base64(b: Uint8Array) {
  return btoa(String.fromCharCode(...b))
}
function unbase64(s: string) {
  return Uint8Array.from(atob(s), (ch) => ch.charCodeAt(0))
}

async function vaultKey(password: string, salt: Uint8Array<ArrayBuffer>) {
  const material = await crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, ['deriveKey'])
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations: 600000, hash: 'SHA-256' },
    material,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  )
}

export async function sealProvider(p: Provider, password: string) {
  const config = normalize(p)
  if (password.length < 12 || password.length > 256 || !password.trim() || password === config.key)
    throw new Error('本机口令须为 12 至 256 个字符，且与 API 密钥不同')
  const salt = crypto.getRandomValues(new Uint8Array(16)),
    iv = crypto.getRandomValues(new Uint8Array(12))
  const key = await vaultKey(password, salt)
  const body = await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv, additionalData: enc.encode(vaultVersion) },
    key,
    enc.encode(JSON.stringify(config)),
  )
  return JSON.stringify({
    version: vaultVersion,
    salt: base64(salt),
    iv: base64(iv),
    body: base64(new Uint8Array(body)),
  })
}

export async function unlockProvider(envelope: string, password: string): Promise<Provider> {
  try {
    if (!secureProvider() || envelope.length > 20000 || password.length > 256) throw new Error()
    const { version, salt, iv, body } = JSON.parse(envelope)
    if (
      version !== vaultVersion ||
      typeof salt !== 'string' ||
      typeof iv !== 'string' ||
      typeof body !== 'string'
    )
      throw new Error()
    const saltBytes = unbase64(salt),
      ivBytes = unbase64(iv)
    if (saltBytes.length !== 16 || ivBytes.length !== 12) throw new Error()
    const key = await vaultKey(password, saltBytes)
    const plain = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: ivBytes, additionalData: enc.encode(vaultVersion) },
      key,
      unbase64(body),
    )
    return normalize(JSON.parse(new TextDecoder().decode(plain)))
  } catch {
    throw new Error('口令错误或加密配置已损坏')
  }
}

async function limitedBody(response: Response) {
  if (!response.body || Number(response.headers.get('content-length')) > maxResponse) throw new Error()
  const reader = response.body.getReader()
  const text = new TextDecoder('utf-8', { fatal: true })
  let result = '',
    bytes = 0
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) return result + text.decode()
      bytes += value.byteLength
      if (bytes > maxResponse) throw new Error()
      result += text.decode(value, { stream: true })
    }
  } finally {
    await reader.cancel().catch(() => {})
  }
}

export function cardText(raw: string, secret?: string): string {
  const text = raw
    .trim()
    .replace(/^```(?:json)?\s*\n([\s\S]*?)\n\s*```$/i, '$1')
    .trim()
  if (enc.encode(text).length > 8192) throw new Error('卡片超出 8192 字节或编码无效')
  try {
    // Reject accidental pastes of an API profile before sending anything to
    // the game. Rule syntax and access remain authoritative on the Host.
    const obj = JSON.parse(text, (field, value) => {
      if (
        /^(api[_-]?key|key|password|authorization|secret|access[_-]?token|credentials|endpoint|model)$/i.test(
          field,
        )
      )
        throw new Error()
      return value
    })
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) throw new Error()
    // Preserve the original bytes so duplicate keys are still rejected by Go.
    // Refuse accidental model echoes before they reach the game's retry queue.
    if (
      secret &&
      (text.includes(secret) ||
        JSON.stringify(obj).includes(secret) ||
        text.replace(/\\u([\da-f]{4})/gi, (_, n) => String.fromCharCode(parseInt(n, 16))).includes(secret))
    )
      throw new Error()
    return text
  } catch {
    throw new Error('请输入单个有效的决策卡 JSON 对象，不要包含凭据或说明文字')
  }
}

export async function completeCard(settings: Provider, prompt: string, signal: AbortSignal): Promise<string> {
  const p = normalize(settings)
  if (prompt.includes(p.key)) throw new Error('请勿在提示词中放入密钥')
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(abort, 60000)
  try {
    if (signal.aborted) throw new Error()
    const res = await fetch(p.endpoint, {
      method: 'POST',
      mode: 'cors',
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      cache: 'no-store',
      redirect: 'error',
      signal: controller.signal,
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + p.key },
      body: JSON.stringify({ model: p.model, messages: [{ role: 'user', content: prompt }], stream: false }),
    })
    if (!res.ok) {
      await res.body?.cancel()
      if (res.status === 401 || res.status === 403)
        throw new ProviderError('接口拒绝访问，请检查模型权限与密钥')
      if (res.status === 429) throw new ProviderError('接口请求过多或服务商余额不足')
      throw new ProviderError('模型服务返回错误，请检查地址和模型')
    }
    const response = JSON.parse(await limitedBody(res))
    const content = response?.choices?.[0]?.message?.content
    if (typeof content !== 'string' || !content.trim()) throw new ProviderError('模型没有返回可用的卡片内容')
    return cardText(content, p.key)
  } catch (err) {
    if (err instanceof ProviderError) throw new Error(err.message)
    if (controller.signal.aborted) throw new Error('请求超时或已取消')
    throw new Error('未取得有效的模型回复，请检查网络、跨域许可和返回格式')
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', abort)
  }
}

class ProviderError extends Error {}
