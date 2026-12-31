<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchItems, type ItemCard } from '@/api/catalog'
import { createListing, updateListing, type MarketListing } from '@/api/shop'
import { editablePrice, formatAmount, priceError } from './prices'

const open = defineModel<boolean>({ required: true })
const props = defineProps<{ listing: MarketListing | null }>()
const emit = defineEmits<{ saved: [] }>()
const items = ref<ItemCard[]>([])
const itemId = ref<number>()
const quantity = ref('1')
const price = ref('')
const enabled = ref(true)
const loading = ref(false)
const saving = ref(false)
const error = ref('')

watch(open, async (visible, _, onCleanup) => {
  if (!visible) return
  const row = props.listing
  itemId.value = row?.item_id
  quantity.value = String(row?.quantity ?? 1)
  enabled.value = row?.enabled ?? true
  price.value = row ? editablePrice(row.unit_price) : ''
  error.value = ''
  if (row) return
  let cancelled = false
  onCleanup(() => { cancelled = true; loading.value = false })
  items.value = []
  loading.value = true
  try {
    const { groups } = await fetchItems()
    if (!cancelled) {
      items.value = groups.flatMap(group => group.items)
        .filter(item => ['weapon', 'armor', 'bracelet', 'necklace', 'gem'].includes(item.slot)
          && Number.isSafeInteger(item.id) && item.id >= 0)
        .sort((a, b) => a.id - b.id)
    }
  } catch (e) {
    if (!cancelled) error.value = (e as Error).message
  } finally {
    if (!cancelled) loading.value = false
  }
})

async function save() {
  if (loading.value || saving.value) return
  const row = props.listing
  if (!row && !items.value.some(item => item.id === itemId.value)) {
    error.value = '请选择当前装备库中的装备'
    return
  }
  if (!/^\d+$/.test(quantity.value) || Number(quantity.value) > 1_000_000) {
    error.value = '库存须为 0 至 100 万之间的整数'
    return
  }
  const count = Number(quantity.value)
  error.value = priceError(price.value, count)
  if (error.value) return
  const amount = Number(price.value)
  saving.value = true
  try {
    if (row) {
      if (row.source === 'player') {
        try {
          await ElMessageBox.confirm(
            `确定把玩家 ${row.seller_openid} 的挂单 #${row.id} 改为每件 ${formatAmount(amount)} 代币吗？新单价将立即影响卖家收入。`,
            '修改玩家挂单', { confirmButtonText: '确认改价', cancelButtonText: '取消', type: 'warning' },
          )
        } catch { return }
      }
      const updated = await updateListing(row.id, {
        unit_price: amount,
        ...(row.source === 'system' ? { quantity: count, expected_quantity: row.quantity } : {}),
      })
      ElMessage.success(`挂单 #${updated.id} 已更新`)
    } else {
      const created = await createListing({
        item_id: itemId.value!, quantity: count, unit_price: amount, enabled: enabled.value,
      })
      ElMessage.success(`已创建「${created.name}」挂单 #${created.id}`)
    }
    open.value = false
    emit('saved')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog v-model="open" :title="listing ? '编辑装备挂单' : '系统上架装备'"
             width="min(480px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!saving"
             :show-close="!saving" destroy-on-close>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon role="alert" />
    <el-form label-position="top" :disabled="saving" @submit.prevent="save">
      <div v-if="listing" class="summary">
        <strong>#{{ listing.id }} · {{ listing.name }}</strong>
        <div>{{ listing.source === 'player' ? '卖家 ' + listing.seller_openid : '系统上架' }} · 剩余 {{ listing.quantity }} 件</div>
        <div>当前单价 {{ formatAmount(listing.unit_price) }} 代币</div>
      </div>
      <template v-else>
        <el-form-item label="装备" required>
          <el-select v-model="itemId" :loading="loading" placeholder="输入装备编号或名称搜索" filterable>
            <el-option v-for="item in items" :key="item.id" :value="item.id"
                       :label="`#${item.id} · ${item.name} · ${item.slot_label}`" />
          </el-select>
          <div class="hint">使用系统库存，无需持有装备。材料、定制和赞助宝石无法寄售。</div>
        </el-form-item>
      </template>
      <el-form-item v-if="listing?.source !== 'player'" label="剩余库存" required>
        <el-input v-model.trim="quantity" inputmode="numeric" placeholder="0 至 100 万件" />
        <div class="hint">填写剩余总件数。填 0 表示售罄，补货后可恢复销售。</div>
      </el-form-item>
      <el-form-item :label="listing ? '新单价（代币）' : '单价（代币）'" required>
        <el-input v-model.trim="price" inputmode="numeric" placeholder="请输入整数，填 0 表示免费" />
        <div v-if="/^0+$/.test(price)" class="warn">玩家可以免费购买此挂单中的装备。</div>
      </el-form-item>
      <el-form-item v-if="!listing" label="上架状态">
        <el-switch v-model="enabled" active-text="立即上架" inactive-text="暂不上架" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="open = false">取消</el-button>
      <el-button type="primary" :disabled="loading" :loading="saving" @click="save">
        {{ listing ? '保存修改' : '创建挂单' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.summary { margin-bottom: 18px; line-height: 1.8; overflow-wrap: anywhere; }
.hint { margin-top: 6px; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.warn { color: var(--el-color-warning-dark-2); }
.el-alert { margin-bottom: 16px; }
</style>
