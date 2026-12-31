// 管理员保存规则后立即生效。
import { defineStore } from 'pinia'
import { fetchRuleState, type RuleState } from '@/api/edit'
import { useAuthStore } from './auth'
import { useSystemStore } from './system'

export const useRulesStore = defineStore('rules', {
  state: () => ({
    state: null as RuleState | null,
    revision: 0, // 每次单项规则保存后递增，通知相关视图自动刷新
    error: '',
  }),
  getters: {
    editable(): boolean {
      return useAuthStore().isAdmin
    },
    activeVersionId: (s) => s.state?.active?.id ?? null,
    /** 兼容旧字段：始终读取实时生效版本 */
    useDraft: () => false,
    hasDraft: () => false,
    canEdit(): boolean {
      return this.editable
    },
    /** 按钮禁用提示 */
    whyNot(): string {
      const user = useAuthStore().user
      if (!user) return '请先登录管理后台账号'
      if (!this.editable) {
        return '编辑规则需要管理员权限'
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
