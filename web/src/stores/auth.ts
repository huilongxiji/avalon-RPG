import { defineStore } from 'pinia'
import { fetchIdentity, login, logout, type Identity, type WebUser } from '@/api/accounts'
import { getApiBase, getApiBaseLabel, RequestError, setApiBase, setCsrfToken, setSessionToken } from '@/api/client'

let pending: Promise<void> | null = null
export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as WebUser | null,
    checked: false,
    error: '',
    apiBase: getApiBase(),
    apiLabel: getApiBaseLabel(),
  }),
  getters: { canManageUsers: (s) => s.user?.role === 'super' },
  actions: {
    syncEndpoint() {
      this.apiBase = getApiBase()
      this.apiLabel = getApiBaseLabel()
    },
    accept(identity: Identity) {
      this.user = identity.user
      this.checked = true
      this.error = ''
      setCsrfToken(identity.csrf_token)
      if (identity.session_token) setSessionToken(identity.session_token)
    },
    clear() {
      this.user = null
      this.checked = true
      setCsrfToken('')
      setSessionToken('')
    },
    switchBackend(rawUrl: string) {
      const normalized = setApiBase(rawUrl)
      this.syncEndpoint()
      this.user = null
      this.checked = false
      this.error = ''
      return normalized
    },
    async restore() {
      if (this.checked) return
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
    async signIn(username: string, password: string) { this.accept(await login(username, password)) },
    async signOut() {
      try { await logout() } catch { /* 即使远程会话已失效也清理本地状态 */ }
      this.clear()
      window.location.replace('/login')
    },
  },
})
