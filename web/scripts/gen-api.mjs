import { writeFile } from 'node:fs/promises'
import openapiTS, { astToString } from 'openapi-typescript'
import { apiOrigin } from './backend.mjs'

// OpenAPI requires an administrator session, just like /docs in the browser.
// Supply the session value through the environment; never commit it to a config file.
const session = process.env.AVALON_WEB_SESSION
if (!session || /[;\r\n]/.test(session)) {
  throw new Error('先登录管理员账号，再通过 AVALON_WEB_SESSION 环境变量提供当前 avalon_session Cookie')
}
const schema = new URL('/openapi.json', apiOrigin(process.env.NODE_ENV || 'development'))
const response = await fetch(schema, { headers: { Cookie: `avalon_session=${session}` } })
if (!response.ok) throw new Error(`读取 API 文档失败（HTTP ${response.status}），需要有效的 admin 或 super 会话`)
const ast = await openapiTS(await response.json())
await writeFile(new URL('../src/api/schema.d.ts', import.meta.url), astToString(ast))
console.log('已更新 src/api/schema.d.ts')
