import { defineStore } from 'pinia'
import { fetchIdentity, login, logout, type Identity, type WebUser } from '@/api/accounts'
import { getApiBase, getApiBaseLabel, hasAdminSession, RequestError, setApiBase, setAdminSession } from '@/api/client'

let pending: Promise<void> | null = null
export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as WebUser | null,
    checked: false,
    error: '',
    apiBase: getApiBase(),
    apiLabel: getApiBaseLabel(),
  }),
  getters: { isAdmin: (s) => s.user?.role === 'admin' && !s.user.disabled },
  actions: {
    syncEndpoint() {
      this.apiBase = getApiBase()
      this.apiLabel = getApiBaseLabel()
    },
    accept(identity: Identity) {
      if (identity.user?.role !== 'admin' || identity.user.disabled) {
        this.clear()
        throw new RequestError('forbidden', '管理网站仅允许管理员登录', {}, 403)
      }
      this.user = identity.user
      this.checked = true
      this.error = ''
    },
    clear() {
      this.user = null
      this.checked = true
      setAdminSession('')
    },
    switchBackend(rawUrl: string) {
      const normalized = setApiBase(rawUrl)
      if (normalized === this.apiBase) return normalized
      this.syncEndpoint()
      this.user = null
      this.checked = false
      this.error = ''
      return normalized
    },
    async restore() {
      if (this.checked) return
      if (!hasAdminSession()) {
        this.checked = true
        return
      }
      if (pending) return pending
      pending = (async () => {
        try { this.accept(await fetchIdentity()) }
        catch (e) {
          this.clear()
          if (!(e instanceof RequestError && e.code === 'unauthorized')) this.error = (e as Error).message
        }
      })()
      try { await pending } finally { pending = null }
    },
    async signIn(username: string, password: string) {
      const { identity, authorization } = await login(username, password)
      this.accept(identity)
      setAdminSession(authorization)
    },
    async signOut() {
      try { await logout() } catch { /* 即使远程会话已失效也清理本地状态 */ }
      this.clear()
      window.location.replace('/login')
    },
  },
})
