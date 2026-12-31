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
const SESSION_KEY = 'avalon.admin_session'

export function isAdminSession(value: unknown): value is string {
  return typeof value === 'string' && /^Bearer session\.[a-zA-Z0-9_-]+$/.test(value)
}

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
  const envBase = (import.meta.env.DEV && import.meta.env.AVALON_DEV_ORIGIN) || import.meta.env.AVALON_PUBLIC_API_BASE || ''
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

// 在各标签页共享服务器地址，但登录凭据仅用于当前标签页登录时选择的后端。
let sessionHeader: string = (() => {
  try {
    const stored = JSON.parse(sessionStorage.getItem(SESSION_KEY) || 'null')
    if (stored?.base === currentApiBase && isAdminSession(stored.authorization)) return stored.authorization
    sessionStorage.removeItem(SESSION_KEY)
  } catch {
    // 浏览器可能禁用会话存储。
  }
  return ''
})()
let generation = 0

export function getApiBase(): string {
  return currentApiBase
}

export function getApiBaseLabel(): string {
  if (!currentApiBase) return '默认后端（同源 / 本地配置）'
  return currentApiBase.replace(/^https?:\/\//, '')
}

export function setApiBase(raw: string): string {
  const normalized = validateApiBase(raw) || defaultApiBase()
  if (normalized === currentApiBase) return normalized
  setAdminSession('')
  currentApiBase = normalized
  try {
    if (normalized && normalized !== defaultApiBase()) localStorage.setItem(API_BASE_KEY, normalized)
    else localStorage.removeItem(API_BASE_KEY)
  } catch {
    // ignore storage errors
  }
  return normalized
}

export function hasAdminSession(): boolean {
  return !!sessionHeader
}

export function setAdminSession(authorization: string) {
  generation++
  sessionHeader = authorization
  try {
    if (authorization) sessionStorage.setItem(SESSION_KEY, JSON.stringify({ base: currentApiBase, authorization }))
    else sessionStorage.removeItem(SESSION_KEY)
  } catch {
    // ignore storage errors
  }
}

function buildTransport(path: string, base: string, headers = new Headers()) {
  if (!path.startsWith('/api/') && !path.startsWith('/health/')) throw new Error('无效的后端路径')
  if (import.meta.env.DEV && base) headers.set('X-Avalon-Target', base)
  return { url: import.meta.env.DEV ? path : base + path, headers }
}

export async function probeBackend(rawBase: string): Promise<{ ok: boolean; message: string; normalized: string }> {
  const normalized = validateApiBase(rawBase) || defaultApiBase()
  const { url, headers } = buildTransport('/health/ready', normalized)
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), 6000)
  try {
    const resp = await fetch(url, { headers, credentials: 'omit', cache: 'no-store', signal: ctrl.signal })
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
  return (await requestWithHeaders<T>(path, init)).data
}

export async function requestWithHeaders<T>(path: string, init: RequestInit, binaryType?: string) {
  const started = generation
  const { url, headers } = buildTransport(path, currentApiBase, new Headers(init.headers))
  const login = path === '/api/v1/auth/login'
  if (!login && sessionHeader) headers.set('Authorization', sessionHeader)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  let resp: Response
  try {
    resp = await fetch(url, { ...init, headers, credentials: 'omit', cache: 'no-store', redirect: 'error' })
  } catch {
    const target = currentApiBase ? `远程后端（${currentApiBase}）` : 'API 后端'
    throw new RequestError('unavailable', `连不上${target}，请检查后端地址或服务是否已启动`)
  }
  const binary = resp.ok && binaryType && resp.headers.get('content-type')?.split(';')[0] === binaryType
  const body = binary
    ? { ok: true, data: await resp.blob() as T, error: null }
    : (await resp.json().catch(() => null)) as ApiResponse<T> | null
  if (started !== generation) throw new RequestError('cancelled', '登录状态或服务器已变更，请重试')
  if (resp.status === 401 && !login && path !== '/api/v1/auth/me') {
    setAdminSession('')
    window.dispatchEvent(new Event('avalon:unauthorized'))
  }
  if (typeof body?.ok !== 'boolean') {
    throw new RequestError('internal', `后端返回了无法识别的内容（状态码 ${resp.status}）`, {}, resp.status)
  }
  if (!resp.ok || !body.ok) {
    throw new RequestError(
      body.error?.code ?? (resp.status === 404 ? 'route_not_found' : 'internal'),
      body.error?.message ?? `请求失败（HTTP ${resp.status}）`,
      body.error?.detail ?? {},
      resp.status,
    )
  }
  return { data: body.data as T, headers: resp.headers }
}
