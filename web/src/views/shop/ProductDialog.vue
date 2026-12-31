<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchRecords, type RuleRecord } from '@/api/rulesManage'
import { createProduct, updateProduct, type Product } from '@/api/shop'
import { editablePrice, formatAmount, priceError } from './prices'

const open = defineModel<boolean>({ required: true })
const props = defineProps<{ product: Product | null }>()
const emit = defineEmits<{ saved: [] }>()
const form = reactive({
  propId: undefined as number | undefined,
  price: '',
  useDefault: false,
  stock: '0',
  unlimited: true,
  enabled: true,
})
const choices = ref<RuleRecord[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')

watch(open, async (visible, _, onCleanup) => {
  if (!visible) return
  const row = props.product
  form.propId = row?.prop_id ?? undefined
  form.price = row ? editablePrice(row.price) : ''
  form.useDefault = !!row?.builtin && row.price_override == null
  form.stock = String(row?.stock ?? 0)
  form.unlimited = row?.stock == null
  form.enabled = row?.enabled ?? true
  error.value = ''
  if (row) return
  let cancelled = false
  onCleanup(() => { cancelled = true; loading.value = false })
  choices.value = []
  loading.value = true
  try {
    const { records } = await fetchRecords('props')
    if (!cancelled) choices.value = records.filter(option => /^\d+$/.test(option.key) && Number.isSafeInteger(Number(option.key)))
  } catch (e) {
    if (!cancelled) error.value = (e as Error).message
  } finally {
    if (!cancelled) loading.value = false
  }
})

async function save() {
  if (saving.value || loading.value) return
  const row = props.product
  if (!row && !choices.value.some(option => Number(option.key) === form.propId)) {
    error.value = '请选择当前道具库中的道具'
    return
  }
  error.value = form.useDefault ? '' : priceError(form.price)
  if (error.value) return
  if (!form.unlimited && (!/^\d+$/.test(form.stock) || Number(form.stock) > 1e9)) {
    error.value = '请填写 0 至 10 亿之间的整数库存'
    return
  }
  saving.value = true
  try {
    const stock = form.unlimited ? null : Number(form.stock)
    const price = Number(form.price)
    if (row) {
      await updateProduct(row.id, { price: form.useDefault ? null : price, stock, expected_stock: row.stock })
      ElMessage.success('商品已更新')
    } else {
      const created = await createProduct({ prop_id: form.propId!, price, stock, enabled: form.enabled })
      ElMessage.success(`已新增「${created.name}」 · ${created.id}`)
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
  <el-dialog v-model="open" :title="product ? '编辑商品 · ' + product.name : '新增世界币商品'"
             width="min(480px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!saving"
             :show-close="!saving" destroy-on-close>
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon role="alert" />
    <el-form label-position="top" :disabled="saving" @submit.prevent="save">
      <el-form-item v-if="!product" label="发货道具" required>
        <el-select v-model="form.propId" :loading="loading" placeholder="按道具名称或编号搜索" filterable>
          <el-option v-for="option in choices" :key="option.key" :value="Number(option.key)"
                     :label="`#${option.key} · ${option.name}`" />
        </el-select>
        <div class="hint">商品沿用道具名称。已上架或下架的同一道具不能重复添加。</div>
      </el-form-item>
      <el-form-item :label="product?.kind === 'box' ? '单价（代币）' : '单价（世界币）'">
        <el-checkbox v-if="product?.builtin" v-model="form.useDefault">
          跟随规则默认价格（当前 {{ formatAmount(product.default_price ?? product.price) }}）
        </el-checkbox>
        <template v-if="!form.useDefault">
          <el-input v-model.trim="form.price" inputmode="numeric" placeholder="请输入整数，填 0 表示免费" />
          <div v-if="product && !Number.isSafeInteger(product.price)" class="hint">
            原价超出网页精度，填写新价格会替换原价。仅修改库存请使用 API。
          </div>
          <div v-if="/^0+$/.test(form.price)" class="warn">上架后玩家可免费购买。</div>
        </template>
      </el-form-item>
      <el-form-item label="剩余库存">
        <el-checkbox v-model="form.unlimited">不限量</el-checkbox>
        <template v-if="!form.unlimited">
          <el-input v-model.trim="form.stock" inputmode="numeric" placeholder="0 至 10 亿件" />
          <div class="hint">填写剩余总件数。设为 0 后商品售罄，补货后可再次购买。</div>
        </template>
      </el-form-item>
      <el-form-item v-if="!product" label="上架状态">
        <el-switch v-model="form.enabled" active-text="立即上架" inactive-text="暂不上架" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="open = false">取消</el-button>
      <el-button type="primary" :disabled="loading" :loading="saving" @click="save">
        {{ product ? '保存修改' : '新增商品' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.el-checkbox { width: 100%; }
.hint { margin-top: 6px; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.warn { color: var(--el-color-warning-dark-2); }
.el-alert { margin-bottom: 16px; }
</style>
