<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  cancelListing, fetchListings, fetchOrders, setListingStatus,
  deleteProduct, fetchProducts, setProductStatus, type Product, type ShopKind,
  type ListingSource, type MarketListing, type ShopOrder,
} from '@/api/shop'
import ListingDialog from './ListingDialog.vue'
import ProductDialog from './ProductDialog.vue'
import { formatAmount } from './prices'

const tab = ref<'products' | 'listings' | 'orders'>('products')
const products = ref<Product[]>([])
const productFilters = reactive({ kind: '' as ShopKind | '', enabled: '' })
const product = ref<Product | null>(null)
const productOpen = ref(false)
const orders = ref<ShopOrder[]>([])
const listings = ref<MarketListing[]>([])
const listingFilters = reactive({ source: '' as ListingSource | '', seller: '', enabled: '' })
const orderFilters = reactive({ source: '' as ShopOrder['source'] | '', seller: '', buyer: '', id: '' })
const editing = ref<MarketListing | null>(null)
const editOpen = ref(false)
const sourceLabels: Record<ShopOrder['source'], string> = {
  player: '玩家装备', system: '系统装备', catalog: '系统商品', legacy: '历史订单',
}
const page = ref(1)
const total = ref(0)
const pageSize = 20
const loading = ref(false)
const saving = ref(false)
const error = ref('')
let requestId = 0

async function load(nextPage = 1) {
  const id = ++requestId
  page.value = nextPage
  const params = new URLSearchParams({ page: String(nextPage), size: String(pageSize) })
  if (tab.value !== 'products') {
    const filters = tab.value === 'listings' ? listingFilters : orderFilters
    if (filters.source) params.set('source', filters.source)
    if (filters.seller && (!filters.source || filters.source === 'player')) params.set('seller_openid', filters.seller)
  }
  loading.value = true
  error.value = ''
  try {
    if (tab.value === 'products') {
      if (productFilters.kind) params.set('kind', productFilters.kind)
      if (productFilters.enabled) params.set('enabled', productFilters.enabled)
      const result = await fetchProducts(params)
      if (id !== requestId) return
      products.value = result.items
      total.value = result.total
    } else if (tab.value === 'listings') {
      if (listingFilters.enabled) params.set('enabled', listingFilters.enabled)
      const result = await fetchListings(params)
      if (id !== requestId) return
      listings.value = result.items
      total.value = result.total
    } else {
      if (orderFilters.buyer) params.set('openid', orderFilters.buyer)
      if (orderFilters.id) {
        if (!/^((world|box)-)?[1-9][0-9]{0,18}$/.test(orderFilters.id)) {
          throw new Error('请填写挂单编号或商品编号，例如 1、world-1 或 box-2')
        }
        params.set('product_id', orderFilters.id)
      }
      const result = await fetchOrders(params)
      if (id !== requestId) return
      orders.value = result.items
      total.value = result.total
    }
    const lastPage = Math.max(1, Math.ceil(total.value / pageSize))
    if (nextPage > lastPage) await load(lastPage)
  } catch (e) {
    if (id !== requestId) return
    error.value = (e as Error).message
    products.value = []
    listings.value = []
    orders.value = []
    total.value = 0
  } finally {
    if (id === requestId) loading.value = false
  }
}

function reset() {
  if (tab.value === 'listings') Object.assign(listingFilters, { source: '', seller: '', enabled: '' })
  else Object.assign(orderFilters, { source: '', seller: '', buyer: '', id: '' })
  void load()
}

function editProduct(row: Product | null) {
  product.value = row
  productOpen.value = true
}

function productSaved() {
  if (!product.value) Object.assign(productFilters, { kind: 'world', enabled: '' })
  void load(product.value ? page.value : 1)
}

function showOrders(row: MarketListing | Product) {
  Object.assign(orderFilters, { source: '', seller: '', buyer: '', id: String(row.id) })
  tab.value = 'orders'
}

function edit(row: MarketListing | null) {
  editing.value = row
  editOpen.value = true
}

function saved() {
  if (!editing.value) Object.assign(listingFilters, { source: 'system', seller: '', enabled: '' })
  void load(editing.value ? page.value : 1)
}

async function changeStatus(row: MarketListing | Product, remove = false) {
  if (saving.value) return
  const isProduct = 'kind' in row
  const action = isProduct
    ? remove ? '删除商品' : row.enabled ? '下架' : '上架'
    : remove ? '撤销挂单' : row.enabled ? '暂停出售' : '恢复出售'
  let effect = '操作将在玩家商城中立即生效。'
  if (remove) {
    if (isProduct) effect = '历史订单会保留。此操作无法撤销。'
    else if (row.source === 'system') effect = '剩余系统库存会被移除。此操作无法撤销。'
    else effect = `剩余装备将退回卖家 ${row.seller_openid} 的背包。若背包已满，挂单会保留。`
  } else if (!isProduct && row.enabled) {
    effect = '挂单和库存将保留，之后可以重新上架。'
  }
  try {
    await ElMessageBox.confirm(
      `确定对 #${row.id}「${row.name}」执行此操作吗？${effect}`, action,
      { confirmButtonText: '确认' + action, cancelButtonText: '取消', type: 'warning' },
    )
  } catch { return }
  saving.value = true
  try {
    if (isProduct) {
      if (remove) await deleteProduct(row.id)
      else await setProductStatus(row.id, !row.enabled)
    } else {
      if (remove) await cancelListing(row.id)
      else await setListingStatus(row.id, !row.enabled)
    }
    ElMessage.success(`「${row.name}」已${action}`)
    if (tab.value === (isProduct ? 'products' : 'listings')) await load(page.value)
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    saving.value = false
  }
}

watch(tab, () => load(), { immediate: true })
</script>

<template>
  <section class="shop">
    <el-tabs v-model="tab">
      <el-tab-pane label="系统商品" name="products" />
      <el-tab-pane label="装备挂单" name="listings" />
      <el-tab-pane label="订单查询" name="orders" />
    </el-tabs>
    <div v-if="tab === 'products'" class="toolbar">
      <el-select v-model="productFilters.kind" aria-label="商品类型" @change="load()">
        <el-option label="全部商品" value="" />
        <el-option label="世界币商品" value="world" />
        <el-option label="副本礼盒" value="box" />
      </el-select>
      <el-select v-model="productFilters.enabled" aria-label="上架状态" @change="load()">
        <el-option label="全部状态" value="" />
        <el-option label="已上架" value="true" />
        <el-option label="已下架" value="false" />
      </el-select>
      <el-button :disabled="loading" @click="load(page)">刷新</el-button>
      <el-button class="add" type="primary" @click="editProduct(null)">新增世界币商品</el-button>
    </div>
    <el-form v-else-if="tab === 'listings'" class="toolbar" @submit.prevent="load()">
      <el-select v-model="listingFilters.source" aria-label="挂单来源" @change="load()">
        <el-option label="全部来源" value="" />
        <el-option label="玩家挂单" value="player" />
        <el-option label="系统挂单" value="system" />
      </el-select>
      <el-select v-model="listingFilters.enabled" aria-label="挂单状态" @change="load()">
        <el-option label="全部状态" value="" />
        <el-option label="已上架" value="true" />
        <el-option label="已暂停" value="false" />
      </el-select>
      <el-input v-if="listingFilters.source !== 'system'" v-model.trim="listingFilters.seller"
                placeholder="卖家 OpenID" :maxlength="64" clearable @clear="load()" />
      <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
      <el-button @click="reset">重置</el-button>
      <el-button class="add" type="primary" @click="edit(null)">系统上架装备</el-button>
    </el-form>
    <el-form v-else class="toolbar" @submit.prevent="load()">
      <el-select v-model="orderFilters.source" aria-label="订单来源" @change="load()">
        <el-option label="全部来源" value="" />
        <el-option v-for="(label, value) in sourceLabels" :key="value" :label="label" :value="value" />
      </el-select>
      <el-input v-model.trim="orderFilters.id" placeholder="商品或挂单编号" :maxlength="25" clearable @clear="load()" />
      <el-input v-model.trim="orderFilters.buyer" placeholder="买家 OpenID" :maxlength="64" clearable @clear="load()" />
      <el-input v-if="!orderFilters.source || orderFilters.source === 'player'" v-model.trim="orderFilters.seller"
                placeholder="卖家 OpenID" :maxlength="64" clearable @clear="load()" />
      <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
      <el-button @click="reset">重置</el-button>
    </el-form>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon role="alert" />
    <template v-if="tab === 'products'">
      <el-table v-loading="loading" :data="products" row-key="id" empty-text="没有符合条件的商品">
        <el-table-column label="商品 / 编号" min-width="192">
          <template #default="{ row }">
            <strong>{{ row.name }}</strong>
            <div class="secondary">{{ row.id }} · {{ row.builtin ? '内置' : '自定义' }}<span v-if="row.level"> · {{ row.level }} 级解锁</span></div>
          </template>
        </el-table-column>
        <el-table-column label="单价" min-width="132">
          <template #default="{ row }">
            {{ formatAmount(row.price) }} {{ row.kind === 'world' ? '世界币' : '代币' }}
            <div class="secondary">{{ row.price_override == null ? '跟随规则' : '独立定价' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="剩余库存" min-width="110" align="right">
          <template #default="{ row }">{{ row.stock == null ? '不限量' : row.stock.toLocaleString() }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="!row.enabled" type="info">已下架</el-tag>
            <el-tag v-else-if="row.stock === 0" type="warning">已售罄</el-tag>
            <el-tag v-else type="success">在售</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="212">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="saving" @click="editProduct(row)">编辑</el-button>
            <el-button link type="primary" :disabled="saving" @click="changeStatus(row)">{{ row.enabled ? '下架' : '上架' }}</el-button>
            <el-button link type="primary" @click="showOrders(row)">订单</el-button>
            <el-button v-if="!row.builtin" link type="danger" :disabled="saving" @click="changeStatus(row, true)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <p class="hint">内置商品可以下架或单独定价。世界币礼盒和经验加成的默认价格可在
        <router-link to="/settings">全局规则与世界 BOSS</router-link> 的「商城与爬塔设定」中调整。
      </p>
    </template>
    <template v-else-if="tab === 'listings'">
      <el-table v-loading="loading" :data="listings" row-key="id" empty-text="没有符合条件的装备挂单">
        <el-table-column label="挂单 / 上架时间" min-width="172">
          <template #default="{ row }">
            #{{ row.id }}
            <div class="secondary">{{ new Date(row.created_at).toLocaleString('zh-CN') }}</div>
          </template>
        </el-table-column>
        <el-table-column label="装备 / 编号" min-width="178">
          <template #default="{ row }">
            <strong>{{ row.name }}</strong>
            <div class="secondary">#{{ row.item_id }} · 强化 +{{ row.enhance }} · 淬炼 {{ row.temper }}%</div>
          </template>
        </el-table-column>
        <el-table-column label="来源 / 卖家 OpenID" min-width="168" show-overflow-tooltip>
          <template #default="{ row }">
            <el-tag v-if="row.source === 'system'" size="small">系统</el-tag>
            <template v-else><el-tag type="info" size="small">玩家</el-tag> {{ row.seller_openid }}</template>
          </template>
        </el-table-column>
        <el-table-column label="单价（代币）" min-width="140" align="right">
          <template #default="{ row }">{{ formatAmount(row.unit_price) }}</template>
        </el-table-column>
        <el-table-column label="剩余件数" prop="quantity" min-width="94" align="right" />
        <el-table-column label="状态" width="96" align="center">
          <template #default="{ row }">
            <el-tag v-if="!row.enabled" type="info">已暂停</el-tag>
            <el-tag v-else-if="row.quantity === 0" type="warning">已售罄</el-tag>
            <el-tag v-else type="success">在售</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="240">
          <template #default="{ row }">
            <template v-if="Number.isSafeInteger(row.id)">
              <el-button link type="primary" :disabled="saving" @click="edit(row)">
                {{ row.source === 'player' ? '改价' : '编辑' }}
              </el-button>
              <el-button link type="primary" :disabled="saving" @click="changeStatus(row)">
                {{ row.enabled ? '暂停' : '上架' }}
              </el-button>
              <el-button link type="primary" @click="showOrders(row)">订单</el-button>
              <el-button link type="danger" :disabled="saving" @click="changeStatus(row, true)">撤销挂单</el-button>
            </template>
            <span v-else>编号超出网页精度，请使用 API</span>
          </template>
        </el-table-column>
      </el-table>
      <p class="hint">暂停出售会保留挂单和库存。撤销玩家挂单会将剩余装备退还卖家，撤销系统挂单会移除剩余库存。</p>
    </template>
    <el-table v-else v-loading="loading" :data="orders" row-key="id" empty-text="没有符合条件的订单">
      <el-table-column label="订单 / 成交时间" min-width="172">
        <template #default="{ row }">
          #{{ row.id }}
          <div class="secondary">{{ new Date(row.created_at).toLocaleString('zh-CN') }}</div>
        </template>
      </el-table-column>
      <el-table-column label="成交商品 / 编号" min-width="180">
        <template #default="{ row }">
          <strong>{{ row.name }}</strong>
          <div class="secondary">#{{ row.product_id }}<span v-if="row.item_id != null"> · 强化 +{{ row.enhance }} · 淬炼 {{ row.temper }}%</span></div>
        </template>
      </el-table-column>
      <el-table-column label="买家 OpenID" prop="openid" min-width="150" show-overflow-tooltip />
      <el-table-column label="来源 / 卖家 OpenID" min-width="168" show-overflow-tooltip>
        <template #default="{ row }">
          {{ sourceLabels[row.source as ShopOrder['source']] }} {{ row.seller_openid }}
        </template>
      </el-table-column>
      <el-table-column label="单价" min-width="98" align="right">
        <template #default="{ row }">{{ formatAmount(row.unit_price) }}</template>
      </el-table-column>
      <el-table-column label="数量" prop="quantity" min-width="70" align="right" />
      <el-table-column label="实付" min-width="148" align="right">
        <template #default="{ row }">
          <strong>{{ formatAmount(row.total_price) }}</strong> {{ row.currency === 'world_coins' ? '世界币' : '代币' }}
        </template>
      </el-table-column>
      <el-table-column label="卖家实收 / 手续费" min-width="150" align="right">
        <template #default="{ row }">
          <template v-if="row.source === 'player'">
            {{ formatAmount(row.seller_gain) }}
            <div class="secondary">手续费 {{ formatAmount(row.fee) }}</div>
          </template>
          <span v-else>—</span>
        </template>
      </el-table-column>
    </el-table>
    <div class="pagination">
      <span>共 {{ total }} 条</span>
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :pager-count="5"
                     layout="prev, pager, next" @current-change="load" />
    </div>
    <ProductDialog v-model="productOpen" :product="product" @saved="productSaved" />
    <ListingDialog v-model="editOpen" :listing="editing" @saved="saved" />
  </section>
</template>

<style scoped>
.shop { max-width: 1280px; font-variant-numeric: tabular-nums; }
.toolbar, .pagination { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.toolbar { margin: 6px 0 18px; }
.toolbar .el-select { width: 144px; }
.toolbar .el-input { width: 188px; }
.toolbar .el-button { margin-left: 0; }
.toolbar .add { margin-left: auto; }
.secondary { color: var(--el-text-color-secondary); font-size: 12px; }
.hint, .pagination { color: var(--el-text-color-regular); font-size: 13px; }
.hint { line-height: 1.8; }
.hint a { color: var(--el-color-primary); }
.pagination { margin-top: 18px; justify-content: space-between; }
.el-alert { margin-bottom: 16px; }
@media (max-width: 640px) {
  .toolbar .el-select { width: calc(50% - 5px); }
  .toolbar .el-input { width: 100%; }
}
</style>
