import { request } from './client'

export type ShopKind = 'world' | 'box'
export interface Product {
  id: string
  kind: ShopKind
  index: number
  name: string
  prop_id: number | null
  price: number
  default_price: number | null
  price_override: number | null
  stock: number | null
  enabled: boolean
  builtin: boolean
  level: number | null
}

export type ListingSource = 'player' | 'system'
export interface MarketListing {
  id: number
  source: ListingSource
  seller_openid: string | null
  item_id: number
  name: string
  quantity: number
  unit_price: number
  enhance: number
  temper: number
  created_at: string
  enabled: boolean
}

export interface ShopOrder {
  id: number
  openid: string
  product_id: string
  name: string
  currency: 'coins' | 'world_coins'
  unit_price: number
  quantity: number
  total_price: number
  fee: number
  seller_gain: number
  created_at: string
  source: ListingSource | 'catalog' | 'legacy'
  seller_openid: string | null
  item_id: number | null
  enhance: number
  temper: number
}

interface Page<T> { items: T[]; total: number; page: number; size: number }
type NewProduct = Pick<Product, 'price' | 'stock' | 'enabled'> & { prop_id: number }
type ProductUpdate = { price: number | null; stock: number | null; expected_stock: number | null }
type SystemListing = Pick<MarketListing, 'item_id' | 'quantity' | 'unit_price' | 'enabled'>
type ListingUpdate = { unit_price: number; quantity?: number; expected_quantity?: number }

const root = '/api/v1/admin/shop'
const products = root + '/products'
const productPath = (id: string) => products + '/' + encodeURIComponent(id)
export const fetchProducts = (params: URLSearchParams) =>
  request<Page<Product>>(`${products}?${params}`)
export const createProduct = (body: NewProduct) =>
  request<Product>(products, { method: 'POST', body: JSON.stringify(body) })
export const updateProduct = (id: string, body: ProductUpdate) =>
  request<Product>(productPath(id), { method: 'PUT', body: JSON.stringify(body) })
export const setProductStatus = (id: string, enabled: boolean) =>
  request<Product>(productPath(id) + '/status', { method: 'PATCH', body: JSON.stringify({ enabled }) })
export const deleteProduct = (id: string) =>
  request<null>(productPath(id), { method: 'DELETE' })

const listings = root + '/listings'
export const fetchListings = (params: URLSearchParams) =>
  request<Page<MarketListing>>(`${listings}?${params}`)
export const createListing = (body: SystemListing) =>
  request<MarketListing>(listings, { method: 'POST', body: JSON.stringify(body) })
export const updateListing = (id: number, body: ListingUpdate) =>
  request<MarketListing>(`${listings}/${id}`, { method: 'PUT', body: JSON.stringify(body) })
export const setListingStatus = (id: number, enabled: boolean) =>
  request<MarketListing>(`${listings}/${id}/status`, { method: 'PATCH', body: JSON.stringify({ enabled }) })
export const cancelListing = (id: number) =>
  request<MarketListing>(`${listings}/${id}`, { method: 'DELETE' })

export const fetchOrders = (params: URLSearchParams) =>
  request<Page<ShopOrder>>(`${root}/orders?${params}`)
