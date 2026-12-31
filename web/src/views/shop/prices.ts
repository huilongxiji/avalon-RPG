// 后端金额是 64 位整数，浏览器中的 JSON 数字只在安全整数范围内精确。
export function formatAmount(value: number): string {
  return Number.isSafeInteger(value) ? value.toLocaleString('zh-CN') : '金额超出网页精度，请用 API 查看'
}

export function editablePrice(value: number): string {
  return Number.isSafeInteger(value) ? String(value) : ''
}

export function priceError(text: string, quantity = 1): string {
  if (!/^\d+$/.test(text)) return '请输入非负整数单价，免费请填 0'
  const price = Number(text)
  if (!Number.isSafeInteger(price)) {
    return '网页最高可精确填写 9007199254740991。更大的单价请通过 API 设置。'
  }
  if (BigInt(price) * BigInt(quantity) > BigInt('9223372036854775807')) {
    return '挂单总价超过 64 位整数范围，请降低单价或减少数量'
  }
  return ''
}
