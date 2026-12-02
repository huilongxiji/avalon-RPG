import http from 'node:http'
import https from 'node:https'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import { apiOrigin, normalizeBackendUrl } from './scripts/backend.mjs'

const PROXY_PREFIXES = ['/api/', '/health/', '/docs', '/redoc', '/openapi.json']

function avalonDynamicRemoteProxy(defaultOrigin: string): Plugin {
  function attach(middlewares: http.Server | { use: Function }) {
    const use = 'use' in middlewares ? middlewares.use.bind(middlewares) : undefined
    if (!use) return
    use((req: http.IncomingMessage, res: http.ServerResponse, next: () => void) => {
      const url = req.url ?? ''
      if (!PROXY_PREFIXES.some((p) => url === p || url.startsWith(p))) return next()

      const customTarget = req.headers['x-avalon-target']
      const rawTarget = Array.isArray(customTarget) ? customTarget[0] : customTarget
      let targetOrigin = defaultOrigin
      if (rawTarget) {
        try {
          targetOrigin = normalizeBackendUrl(rawTarget)
        } catch (err) {
          res.statusCode = 400
          res.setHeader('Content-Type', 'application/json; charset=utf-8')
          res.end(JSON.stringify({ ok: false, data: null, error: { code: 'invalid', message: (err as Error).message, detail: {} } }))
          return
        }
      }

      const target = new URL(url, targetOrigin)
      const transport = target.protocol === 'https:' ? https : http
      const forwardHeaders: http.OutgoingHttpHeaders = { ...req.headers, host: target.host }
      delete forwardHeaders['x-avalon-target']
      if (forwardHeaders.origin) forwardHeaders.origin = target.origin
      if (forwardHeaders.referer) forwardHeaders.referer = `${target.origin}/`

      const upstream = transport.request(
        target,
        { method: req.method, headers: forwardHeaders, timeout: 20_000 },
        (upRes) => {
          const outHeaders: http.OutgoingHttpHeaders = { ...upRes.headers }
          if (Array.isArray(outHeaders['set-cookie'])) {
            // 本地 HTTP 调试连接远程 HTTPS 后端时，剥离 Secure 以保证本机浏览器可落盘会话 Cookie
            outHeaders['set-cookie'] = outHeaders['set-cookie'].map((c) => c.replace(/;\s*Secure/gi, ''))
          }
          res.writeHead(upRes.statusCode ?? 502, outHeaders)
          upRes.pipe(res)
        },
      )
      upstream.on('timeout', () => upstream.destroy(new Error('连接远程后端超时')))
      upstream.on('error', (err) => {
        if (res.headersSent) {
          res.end()
          return
        }
        res.statusCode = 502
        res.setHeader('Content-Type', 'application/json; charset=utf-8')
        res.end(
          JSON.stringify({
            ok: false,
            data: null,
            error: { code: 'unavailable', message: `无法连接后端（${target.origin}）：${err.message}`, detail: {} },
          }),
        )
      })
      req.pipe(upstream)
    })
  }

  return {
    name: 'avalon-dynamic-remote-proxy',
    configureServer(server) {
      attach(server.middlewares)
    },
    configurePreviewServer(server) {
      attach(server.middlewares)
    },
  }
}

// 后端默认地址来自 AVALON_API_URL 或 servers/.env；开发/预览时也支持在页面右上角动态切换任意远程服务器。
export default defineConfig(({ mode }) => {
  const api = apiOrigin(mode)
  return {
    plugins: [vue(), avalonDynamicRemoteProxy(api)],
    envDir: fileURLToPath(new URL('.', import.meta.url)),
    envPrefix: 'AVALON_PUBLIC_',
    cacheDir: fileURLToPath(new URL('../data/cache/vite', import.meta.url)),
    build: {
      outDir: fileURLToPath(new URL('../data/web/dist', import.meta.url)),
      emptyOutDir: true,
    },
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      hmr: !['0', 'false'].includes(process.env.AVALON_WEB_HMR ?? ''),
      proxy: {
        '/ws': { target: api.replace(/^http/, 'ws'), ws: true, changeOrigin: true },
      },
    },
    preview: { host: '127.0.0.1', port: 4173, strictPort: true },
  }
})
