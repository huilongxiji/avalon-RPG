import { fileURLToPath } from 'node:url'
import { loadEnv } from 'vite'

const webDir = fileURLToPath(new URL('../', import.meta.url))
const serversDir = fileURLToPath(new URL('../../servers/', import.meta.url))

export function normalizeBackendUrl(raw) {
  let text = String(raw ?? '').trim().replace(/\/+$/, '')
  if (!text) throw new Error('后端地址不能为空')
  if (!text.includes('://')) text = `http://${text}`
  let parsed
  try {
    parsed = new URL(text)
  } catch {
    throw new Error(`后端地址格式不正确：${raw}`)
  }
  if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname || parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error('后端地址应为 http://主机:端口 或 https://域名')
  }
  return parsed.origin
}

export function apiOrigin(mode = 'development') {
  const webEnv = loadEnv(mode, webDir, ['AVALON_API_URL', 'AVALON_PUBLIC_API_BASE'])
  const srvEnv = loadEnv(mode, serversDir, ['AVALON_API_URL', 'AVALON_API_HOST', 'AVALON_API_PORT'])
  const direct = process.env.AVALON_API_URL || webEnv.AVALON_API_URL || webEnv.AVALON_PUBLIC_API_BASE || srvEnv.AVALON_API_URL
  if (direct) return normalizeBackendUrl(direct)

  const port = Number(process.env.AVALON_API_PORT || srvEnv.AVALON_API_PORT || 7900)
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error('AVALON_API_PORT 必须是 1 到 65535 的整数')
  }
  let host = (process.env.AVALON_API_HOST || srvEnv.AVALON_API_HOST || '127.0.0.1').trim()
  if (['0.0.0.0', '::', '[::]'].includes(host)) host = '127.0.0.1'
  if (host.includes(':') && !host.startsWith('[')) host = `[${host}]`
  return `http://${host}:${port}`
}
