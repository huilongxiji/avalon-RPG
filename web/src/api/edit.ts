// 规则实时修改接口：装备、公式、表达式语法检查与沙盒试算、全量自检、快照备份与回滚。
// 所有单项保存后后端自动编译校验并立即写入当前生效规则版本，无需草稿激活流程。
import { h } from 'vue'
import { ElMessageBox } from 'element-plus'
import { request, RequestError } from './client'
import type { FormulaDef, FormulaRef, ItemDef, ItemDetail } from './catalog'

export interface VersionInfo {
  id: number
  parent_id: number | null
  status: 'draft' | 'active' | 'archived' | 'discarded'
  note: string
  created_by: string
  created_at: string | null
  activated_at: string | null
}

export interface RuleState {
  active: VersionInfo | null
  draft: VersionInfo | null
  changes: number
  editable: boolean
  publishable: boolean
}
export type DraftState = RuleState

export interface ValidateResult {
  ok: boolean
  problems: string[]
  battles: number
}

export interface ExprCheckResult {
  ok: boolean
  message: string
  readable: string
}

export interface ExprEvalResult extends ExprCheckResult {
  value: number | boolean | null
}

export const STATUS_LABELS: Record<VersionInfo['status'], string> = {
  draft: '草稿',
  active: '当前生效',
  archived: '历史快照',
  discarded: '已废弃',
}

const E = '/api/v1/rules'
const json = (body: unknown) => ({ body: JSON.stringify(body) })

export const fetchRuleState = async (): Promise<RuleState> => {
  try {
    return await request<RuleState>(`${E}/state`)
  } catch (e) {
    if (e instanceof RequestError && e.status === 404) {
      return request<RuleState>(`${E}/draft`)
    }
    throw e
  }
}
export const fetchDraftState = fetchRuleState
export const fetchVersions = () => request<VersionInfo[]>(`${E}/versions`)
export const createSnapshot = (note = '') => request<VersionInfo>(`${E}/snapshots`, { method: 'POST', ...json({ note }) })
export const validateRules = () => request<ValidateResult>(`${E}/validate`, { method: 'POST' })
export const rollbackTo = (id: number) => request<VersionInfo>(`${E}/versions/${id}/rollback`, { method: 'POST' })

export const createItem = (item: ItemDef) =>
  request<ItemDetail>(`${E}/items`, { method: 'POST', ...json(item) })
export const updateItem = (id: number, item: ItemDef) =>
  request<ItemDetail>(`${E}/items/${id}`, { method: 'PUT', ...json(item) })
export const deleteItem = (id: number) => request<null>(`${E}/items/${id}`, { method: 'DELETE' })

export const createFormula = (f: FormulaDef) =>
  request<FormulaRef>(`${E}/formulas`, { method: 'POST', ...json(f) })
export const updateFormula = (name: string, f: FormulaDef) =>
  request<FormulaRef>(`${E}/formulas/${encodeURIComponent(name)}`, { method: 'PUT', ...json(f) })
export const deleteFormula = (name: string) =>
  request<null>(`${E}/formulas/${encodeURIComponent(name)}`, { method: 'DELETE' })

export const checkExpr = (body: {
  expr: string
  names?: string[]
  labels?: Record<string, string>
  formulas?: boolean
}) => request<ExprCheckResult>(`${E}/expressions/check`, { method: 'POST', ...json(body) })

export const evalExpr = (body: {
  expr: string
  names?: string[]
  labels?: Record<string, string>
  formulas?: boolean
  context?: Record<string, unknown>
}) => request<ExprEvalResult>(`${E}/expressions/eval`, { method: 'POST', ...json(body) })

/** 弹窗显示错误；规则校验没通过时把全部问题逐条列出来 */
export function showProblems(title: string, message: string, problems: string[] = []) {
  const body = problems.length
    ? h('div', [
        h('p', { style: 'margin:0 0 8px' }, message),
        h(
          'ol',
          { style: 'margin:0;padding-left:20px;line-height:1.7;max-height:50vh;overflow:auto' },
          problems.map((p) => h('li', p)),
        ),
      ])
    : message
  return ElMessageBox.alert(body, title, { type: 'error', confirmButtonText: '知道了' }).catch(() => undefined)
}

export function showError(e: unknown, title = '保存未通过校验') {
  if (e instanceof RequestError) {
    if (e.code === 'route_not_found') {
      return showProblems(
        title,
        '远端后端返回 404（接口不存在）：你连接的服务器可能还在运行旧版草稿制后端，请将最新 servers 代码同步到服务器并重启后端进程。',
      )
    }
    return showProblems(title, e.message, e.problems)
  }
  return showProblems(title, (e as Error).message)
}
