import { isAdminSession, request, RequestError, requestWithHeaders } from './client'

export type Role = 'user' | 'admin'
export const ROLE_LABELS: Record<Role, string> = { user: '用户', admin: '管理员' }
export const ROLE_HELP: Record<Role, string> = {
  user: '可调用用户接口，无权进入管理网站',
  admin: '可进入管理网站，管理规则、商城和账号权限',
}
export interface WebUser {
  id: number
  username: string
  openid: string | null
  user_id: string | null
  role: Role
  disabled: boolean
  created_at: string
  last_login_at: string | null
}
export interface Identity { user: WebUser }
export interface UserPage { items: WebUser[]; total: number; page: number; size: number }
const json = (body: unknown) => ({ body: JSON.stringify(body) })
export const fetchIdentity = () => request<Identity>('/api/v1/auth/me')
export async function login(username: string, password: string) {
  const { data, headers } = await requestWithHeaders<Identity>('/api/v1/auth/login', {
    method: 'POST', ...json({ username, password }),
  })
  const authorization = headers.get('Authorization')
  if (!isAdminSession(authorization)) {
    throw new RequestError('unauthorized', '未收到有效的登录会话，请检查代理及跨域配置是否允许读取 Authorization 响应头')
  }
  return { identity: data, authorization }
}
export const logout = () => request<null>('/api/v1/auth/logout', { method: 'POST' })
export const changePassword = (current_password: string, password: string) =>
  request<null>('/api/v1/auth/password', { method: 'PUT', ...json({ current_password, password }) })
export const fetchUsers = (params: URLSearchParams) => request<UserPage>(`/api/v1/admin/users?${params}`)
export const updateUser = (id: number, role: Role, disabled: boolean) =>
  request<WebUser>(`/api/v1/admin/users/${id}`, { method: 'PATCH', ...json({ role, disabled }) })
export const resetPassword = (id: number, password: string) =>
  request<null>(`/api/v1/admin/users/${id}/password`, { method: 'PUT', ...json({ password }) })
