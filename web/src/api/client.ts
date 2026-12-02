// 请求封装：支持同源后端、Vite 动态远程代理以及生产静态跨服直连
export interface ApiError {
  code: string
  message: string
  detail: Record<string, unknown>
}

export interface ApiResponse<T> {
  ok: boolean
  data: T | null
  error: ApiError | null
}

export class RequestError extends Error {
  code: string
  detail: Record<string, unknown>
  status: number
  constructor(code: string, message: string, detail: Record<string, unknown> = {}, status = 0) {
    super(message)
    this.code = code
    this.detail = detail
    this.status = status
  }

  /** 规则校验返回的全部问题（中文） */
  get problems(): string[] {
    const p = this.detail.problems
    return Array.isArray(p) ? p.map(String) : []
  }
}

const API_BASE_KEY = 'avalon.api_base'
const SESSION_TOKEN_KEY = 'avalon.session_token'

export function validateApiBase(raw: string): string {
  let text = raw.trim().replace(/\/+$/, '')
  if (!text) return ''
  if (!text.includes('://')) text = `http://${text}`
  let parsed: URL
  try {
    parsed = new URL(text)
  } catch {
    throw new Error('请填写合法的后端地址，例如 http://1.2.3.4:7900 或 https://api.example.com')
  }
  if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname || parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error('后端地址应为 http://主机:端口 或 https://域名（勿带路径或参数）')
  }
  if (parsed.pathname && parsed.pathname !== '/') {
    throw new Error('后端地址只需填写到端口或域名，无需带 /api/v1 等路径')
  }
  return parsed.origin
}

function defaultApiBase(): string {
  const envBase = (import.meta.env.AVALON_PUBLIC_API_BASE as string | undefined) ?? ''
  try {
    return validateApiBase(envBase)
  } catch {
    return ''
  }
}

let currentApiBase = (() => {
  try {
    const saved = localStorage.getItem(API_BASE_KEY)
    return saved !== null ? validateApiBase(saved) : defaultApiBase()
  } catch {
    return defaultApiBase()
  }
})()

let csrfToken = ''
let sessionToken = (() => {
  try {
    return sessionStorage.getItem(SESSION_TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
})()

export function getApiBase(): string {
  return currentApiBase
}

export function getApiBaseLabel(): string {
  if (!currentApiBase) return '默认后端（同源 / 本地配置）'
  return currentApiBase.replace(/^https?:\/\//, '')
}

export function isCrossOriginDirect(): boolean {
  if (!currentApiBase || import.meta.env.DEV) return false
  return typeof window !== 'undefined' && currentApiBase !== window.location.origin
}

export function setApiBase(raw: string): string {
  const normalized = validateApiBase(raw)
  currentApiBase = normalized
  try {
    if (normalized) localStorage.setItem(API_BASE_KEY, normalized)
    else localStorage.removeItem(API_BASE_KEY)
  } catch {
    // ignore storage errors
  }
  setCsrfToken('')
  setSessionToken('')
  return normalized
}

export function setCsrfToken(token: string) {
  csrfToken = token
}

export function setSessionToken(token: string) {
  sessionToken = token
  try {
    if (token) sessionStorage.setItem(SESSION_TOKEN_KEY, token)
    else sessionStorage.removeItem(SESSION_TOKEN_KEY)
  } catch {
    // ignore storage errors
  }
}

function buildTransport(path: string, base: string): { url: string; headers: Record<string, string>; credentials: RequestCredentials } {
  const extraHeaders: Record<string, string> = { 'X-Avalon-Client': 'web' }
  // 开发模式下通过本地 Vite 动态转发到任意远程后端，彻底规避浏览器跨域 Cookie 限制
  if (import.meta.env.DEV) {
    if (base) extraHeaders['X-Avalon-Target'] = base
    return { url: path, headers: extraHeaders, credentials: 'same-origin' }
  }
  if (base && typeof window !== 'undefined' && base !== window.location.origin) {
    extraHeaders['X-Avalon-Session-Mode'] = 'token'
    if (sessionToken) extraHeaders['X-Avalon-Session'] = sessionToken
    return { url: `${base}${path}`, headers: extraHeaders, credentials: 'include' }
  }
  return { url: base ? `${base}${path}` : path, headers: extraHeaders, credentials: 'same-origin' }
}

export async function probeBackend(rawBase: string): Promise<{ ok: boolean; message: string; normalized: string }> {
  const normalized = validateApiBase(rawBase)
  const { url, headers, credentials } = buildTransport('/health/ready', normalized)
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), 6000)
  try {
    const resp = await fetch(url, { method: 'GET', headers, credentials, cache: 'no-store', signal: ctrl.signal })
    const data = (await resp.json().catch(() => null)) as { ok?: boolean; error?: { message?: string } } | null
    if (resp.ok && data?.ok) {
      return { ok: true, normalized, message: `连接成功：${normalized || '默认后端'} 服务已就绪` }
    }
    return {
      ok: false,
      normalized,
      message: data?.error?.message || `后端已响应（HTTP ${resp.status}），但尚未就绪`,
    }
  } catch {
    const hint = !import.meta.env.DEV && normalized && normalized !== window.location.origin
      ? '（请检查目标地址、端口防火墙，以及远程 servers/.env 的 AVALON_CORS_ORIGINS 配置）'
      : '（请检查目标服务器是否已启动 uv run app.py 且监听 0.0.0.0）'
    return { ok: false, normalized, message: `无法连接 ${normalized || '默认后端'}${hint}` }
  } finally {
    clearTimeout(timer)
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { url, headers: transportHeaders, credentials } = buildTransport(path, currentApiBase)
  const headers = new Headers(init.headers)
  for (const [k, v] of Object.entries(transportHeaders)) headers.set(k, v)
  if (csrfToken && !['GET', 'HEAD'].includes(init.method?.toUpperCase() ?? 'GET')) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  let resp: Response
  try {
    resp = await fetch(url, { ...init, headers, credentials, cache: 'no-store' })
  } catch {
    const target = currentApiBase ? `远程后端（${currentApiBase}）` : 'API 后端'
    throw new RequestError('unavailable', `连不上${target}，请检查后端地址或服务是否已启动`)
  }
  let body: ApiResponse<T>
  try {
    body = (await resp.json()) as ApiResponse<T>
  } catch {
    throw new RequestError('internal', `后端返回了无法识别的内容（状态码 ${resp.status}）`, {}, resp.status)
  }
  if (!body.ok) {
    if (resp.status === 401 && !['/api/v1/auth/login', '/api/v1/auth/me'].includes(path)) {
      window.dispatchEvent(new Event('avalon:unauthorized'))
    }
    throw new RequestError(
      body.error?.code ?? (resp.status === 404 ? 'route_not_found' : 'internal'),
      body.error?.message ?? `请求失败（HTTP ${resp.status}）`,
      body.error?.detail ?? {},
      resp.status,
    )
  }
  return body.data as T
}
