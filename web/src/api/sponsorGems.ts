// 定制宝石管理：列表、创建、修改、发放到玩家背包、删除。接口见 servers interfaces/http/sponsor_gems.py
import { request } from './client'

export interface SponsorGem {
  name: string
  item_id: number | null
  owner: string | null
  owner_name: string
  features: string[]
  labels: string[]
  descriptions: string[]
  held: number
}
export interface GemList { gems: SponsorGem[]; features: Record<string, string> }

const BASE = '/api/v1/sponsor/gems'
const json = (body: unknown) => ({ body: JSON.stringify(body) })
const path = (name: string) => `${BASE}/${encodeURIComponent(name)}`

export const fetchGems = () => request<GemList>(BASE)
export const createGem = (name: string, features: string[]) =>
  request<SponsorGem>(BASE, { method: 'POST', ...json({ name, features }) })
export const updateGem = (name: string, features: string[]) =>
  request<SponsorGem>(path(name), { method: 'PUT', ...json({ features }) })
export const grantGem = (name: string, target: string) =>
  request<SponsorGem & { quantity: number }>(`${path(name)}/grant`, { method: 'POST', ...json({ target }) })
export const deleteGem = (name: string) => request<{ text: string }>(path(name), { method: 'DELETE' })
