/** 设定表单字段：一个输入框对应规则设定里的一个数值。 */
export type SettingValue = number | string | unknown[] | Record<string, unknown>
export type Setting = { key: string; value: SettingValue; description: string }

export interface FieldSpec {
  id: string
  label: string
  group: string
  setting: string
  /** 设定是对象时取其中的键，例如 world_boss 的 hp */
  path?: string
  /** 设定（或 path 取出的值）是列表时取第几项，例如 card_grant.year 的第 0 项 */
  index?: number
  min: number
  max: number
  precision: number
  step?: number
  /** 规则里还没有这一项时显示并保存的默认值 */
  fallback?: number
}

function container(row: Setting, field: FieldSpec): unknown {
  return field.path === undefined ? row.value : (row.value as Record<string, unknown>)[field.path]
}

export function readField(settings: Setting[], field: FieldSpec): number {
  const row = settings.find((s) => s.key === field.setting)
  if (!row) return field.fallback ?? 0
  const value = container(row, field)
  const picked = field.index === undefined ? value : (value as unknown[] | undefined)?.[field.index]
  return picked === undefined || picked === null ? field.fallback ?? 0 : Number(picked)
}

/** 把表单值写回设定行（行已深拷贝）。 */
export function writeField(row: Setting, field: FieldSpec, input: number) {
  const value = field.precision === 0 ? Math.round(input) : input
  if (field.index !== undefined) {
    const list = container(row, field) as number[]
    list[field.index] = value
  } else if (field.path !== undefined) {
    ;(row.value as Record<string, number>)[field.path] = value
  } else {
    row.value = value
  }
}
