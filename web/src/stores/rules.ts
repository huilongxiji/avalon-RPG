// 规则实时状态 Store：无草稿锁，具备编辑者（editor / admin / super）角色即可直接修改任意规则并即时生效。
import { defineStore } from 'pinia'
import { fetchRuleState, type RuleState } from '@/api/edit'
import { useAuthStore } from './auth'
import { useSystemStore } from './system'

const EDIT_ROLES = new Set(['editor', 'admin', 'super'])
const PUBLISH_ROLES = new Set(['admin', 'super'])

export const useRulesStore = defineStore('rules', {
  state: () => ({
    state: null as RuleState | null,
    revision: 0, // 每次单项规则保存后递增，通知相关视图自动刷新
    error: '',
  }),
  getters: {
    editable(): boolean {
      const role = useAuthStore().user?.role
      if (role) return EDIT_ROLES.has(role)
      return !!this.state?.editable
    },
    publishable(): boolean {
      const role = useAuthStore().user?.role
      if (role) return PUBLISH_ROLES.has(role)
      return !!this.state?.publishable
    },
    activeVersionId: (s) => s.state?.active?.id ?? null,
    /** 兼容旧字段：始终读取实时生效版本 */
    useDraft: () => false,
    hasDraft: () => false,
    /** 具备编辑者及以上角色即可直接修改，无需先新建草稿 */
    canEdit(): boolean {
      return this.editable
    },
    /** 按钮禁用提示 */
    whyNot(): string {
      const user = useAuthStore().user
      if (!user) return '请先登录管理后台账号'
      if (!this.editable) {
        return `当前登录账号「${user.username}」角色为查看者（viewer），需要编辑者（editor）、管理员（admin）或超级管理员（super）权限`
      }
      return ''
    },
  },
  actions: {
    async refresh() {
      try {
        this.state = await fetchRuleState()
        this.error = ''
      } catch (e) {
        this.error = (e as Error).message
      }
    },
    /** 任意单项规则保存成功后调用 */
    async changed() {
      this.revision++
      await Promise.all([this.refresh(), useSystemStore().refresh()])
    },
  },
})
