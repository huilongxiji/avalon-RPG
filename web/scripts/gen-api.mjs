import { writeFile } from 'node:fs/promises'
import openapiTS, { astToString } from 'openapi-typescript'
import { apiOrigin } from './backend.mjs'

// Keep the administrator credential out of the client build.
const credential = process.env.AVALON_ADMIN_TOKEN?.trim() || ''
const authorization = credential.startsWith('Bearer ') ? credential : `Bearer ${credential}`
if (!/^Bearer session\.[a-zA-Z0-9_-]+$/.test(authorization)) {
  throw new Error('请将管理员登录返回的 Authorization 响应头值通过 AVALON_ADMIN_TOKEN 提供给脚本')
}
const schema = new URL('/openapi.json', apiOrigin(process.env.NODE_ENV || 'development'))
const response = await fetch(schema, { headers: { Authorization: authorization }, redirect: 'error' })
if (!response.ok) throw new Error(`读取 API 文档失败（HTTP ${response.status}），请检查管理员登录会话`)
const ast = await openapiTS(await response.json())
await writeFile(new URL('../src/api/schema.d.ts', import.meta.url), astToString(ast))
console.log('已更新 src/api/schema.d.ts')
