<script setup lang="ts">
// 新建 / 修改 / 克隆装备：支持在弹窗内一站式直接新建专属装备效果、编辑已挂载效果或新建套装，保存后立即生效。
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchMeta, type EditMeta, type ItemDef, type ItemDetail } from '@/api/catalog'
import {
  fetchManageMeta,
  fetchRecords,
  type Category,
  type Choice,
  type RuleDocument,
  type RuleRecord,
} from '@/api/rulesManage'
import { createItem, showError, updateItem } from '@/api/edit'
import RuleDialog from '@/views/rules/RuleDialog.vue'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    item: ItemDef | null
    copyMode?: boolean
  }>(),
  { copyMode: false },
)
const emit = defineEmits<{ 'update:modelValue': [v: boolean]; saved: [detail: ItemDetail] }>()

const meta = ref<EditMeta | null>(null)
const saving = ref(false)
const effects = ref<Choice[]>([])
const loading = ref(false)

const form = reactive({
  id: undefined as number | undefined,
  name: '',
  slot: 'weapon',
  price: 0,
  damage_type: 'physical',
  main: '',
  sub: '',
  sponsor: false,
  stats: {} as Record<string, number>,
  effects: [] as string[],
})

// 内嵌规则弹窗（用于在装备弹窗内直接新建/修改专属效果或新建套装）
const subRuleOpen = ref(false)
const subRuleCategory = ref<Category>('effects')
const subRuleRecord = ref<RuleRecord | null>(null)
const subRuleInitial = ref<RuleDocument | null>(null)

const open = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})
const creating = computed(() => props.item == null || props.copyMode)

async function reloadMeta(): Promise<EditMeta> {
  const [catalog, manage] = await Promise.all([fetchMeta(), fetchManageMeta()])
  meta.value = catalog
  effects.value = manage.effects
  return catalog
}

watch(
  () => props.modelValue,
  async (v) => {
    if (!v) return
    loading.value = true
    meta.value = null
    effects.value = []
    let loadedMeta: EditMeta | null = null
    try {
      loadedMeta = await reloadMeta()
    } catch (e) {
      await showError(e, '读取规则列表失败')
    } finally {
      loading.value = false
    }
    const i = props.item
    form.id = creating.value ? undefined : i?.id
    form.name = i ? (props.copyMode ? `${i.name}·改` : i.name) : ''
    form.slot = i?.slot ?? 'weapon'
    form.price = i?.price ?? 0
    form.damage_type = i?.damage_type ?? 'physical'
    form.main = i?.sets[0] ?? ''
    form.sub = i?.sets[1] ?? ''
    form.sponsor = !creating.value && !!i?.sponsor
    form.effects = [...(i?.effects ?? [])]
    form.stats = Object.fromEntries((loadedMeta?.stats ?? []).map((s) => [s.key, i?.stats[s.key] ?? 0]))
  },
)

function createInlineEffect() {
  subRuleCategory.value = 'effects'
  subRuleRecord.value = null
  const suffix = Date.now().toString(36).slice(-5)
  subRuleInitial.value = {
    id: `item_${suffix}`,
    name: form.name.trim() ? `${form.name.trim()}·专属` : '新装备专属效果',
    desc: '',
    params: {},
    static: [],
    auras: [],
    triggers: [],
  }
  subRuleOpen.value = true
}

async function editInlineEffect(effectKey: string) {
  try {
    const list = await fetchRecords('effects')
    const found = list.records.find((r) => r.key === effectKey)
    if (!found) {
      ElMessage.warning('未找到该效果记录')
      return
    }
    subRuleCategory.value = 'effects'
    subRuleRecord.value = found
    subRuleInitial.value = null
    subRuleOpen.value = true
  } catch (e) {
    await showError(e, '读取效果失败')
  }
}

function createInlineSet() {
  subRuleCategory.value = 'sets'
  subRuleRecord.value = null
  subRuleInitial.value = { name: '', tiers: [{ pieces: 2, effects: [] }, { pieces: 4, effects: [] }] }
  subRuleOpen.value = true
}

async function onSubRuleSaved(rec: RuleRecord) {
  await reloadMeta()
  if (subRuleCategory.value === 'effects' && !form.effects.includes(rec.key)) {
    form.effects.push(rec.key)
  } else if (subRuleCategory.value === 'sets' && !form.main) {
    form.main = rec.key
  }
}

function effectLabel(key: string): string {
  return effects.value.find((e) => e.key === key)?.name ?? key
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写装备名称')
    return
  }
  const isCreate = props.item == null || props.copyMode
  if ((!isCreate && form.id == null) || (form.id != null && !Number.isSafeInteger(form.id))) {
    ElMessage.warning('请填写有效的整数编号')
    return
  }
  const body: ItemDef = {
    id: form.id ?? 0,
    name: form.name.trim(),
    slot: form.slot,
    price: form.price || 0,
    damage_type: form.slot === 'weapon' ? form.damage_type : null,
    sets: [form.main, form.sub].filter((s) => s),
    effects: form.effects,
    sponsor: form.sponsor,
    stats: Object.fromEntries(Object.entries(form.stats).filter(([, v]) => v)),
  }
  saving.value = true
  try {
    const detail = isCreate ? await createItem(body) : await updateItem(props.item!.id, body)
    ElMessage.success(isCreate ? `已新建装备「${detail.item.name}」(#${detail.item.id}) 并立即生效` : '装备修改已保存并立即生效')
    emit('saved', detail)
    open.value = false
  } catch (e) {
    await showError(e)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="open"
    :title="creating ? (copyMode ? `克隆新建装备（基于 ${item?.name}）` : '新建装备') : `修改装备：${item?.name}`"
    width="min(880px, 95vw)"
    top="4vh"
    append-to-body
  >
    <el-form label-width="90px" :model="form" :disabled="loading || saving || !meta">
      <div class="row">
        <el-form-item label="装备编号" :required="!creating">
          <el-input-number
            v-model="form.id"
            :min="0"
            :max="form.sponsor ? 2147483647 : 999999999"
            :disabled="form.sponsor"
            :controls="false"
            placeholder="留空自动分配"
          />
        </el-form-item>
        <el-form-item label="装备名称" required>
          <el-input v-model="form.name" maxlength="64" placeholder="如：星辉圣剑" />
        </el-form-item>
        <el-form-item label="穿戴部位">
          <el-select v-model="form.slot">
            <el-option v-for="(label, key) in meta?.slots" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="出售价格">
          <el-input-number v-model="form.price" :min="0" :controls="false" />
        </el-form-item>
        <el-form-item v-if="form.slot === 'weapon'" label="伤害类型">
          <el-select v-model="form.damage_type">
            <el-option v-for="(label, key) in meta?.damage_types" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="主套装">
          <div class="inline-select">
            <el-select v-model="form.main" clearable filterable placeholder="无（散件）">
              <el-option v-for="s in meta?.sets" :key="s" :label="s" :value="s" />
            </el-select>
            <el-button size="small" plain @click="createInlineSet">+ 新建套装</el-button>
          </div>
        </el-form-item>
        <el-form-item label="副套装">
          <el-select v-model="form.sub" clearable filterable placeholder="无" :disabled="!form.main">
            <el-option v-for="s in meta?.sets.filter((x) => x !== form.main)" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
      </div>
      <el-alert v-if="form.sponsor" type="info" :closable="false" title="定制宝石使用独立编号，由系统分配。" />
      <el-alert v-else-if="!creating && form.id != null && form.id !== item?.id" type="warning" :closable="false"
        :title="`将编号从 ${item?.id} 改为 ${form.id}，保存后会同步更新玩家持有、穿戴和挂单引用。`" />

      <div class="section">面板基础属性（填 0 表示不附加该属性）</div>
      <div class="stats">
        <div v-for="s in meta?.stats" :key="s.key" class="stat">
          <span class="stat-name">{{ s.name }}</span>
          <el-input-number v-model="form.stats[s.key]" :controls="false" size="small" class="stat-input" />
          <span class="unit">{{ s.percent ? '%' : '' }}</span>
        </div>
      </div>

      <div class="section effect-head">
        <span>装备自带被动/触发效果</span>
        <el-button size="small" type="primary" plain @click="createInlineEffect">
          + 直接新建专属效果（支持自定义伤害公式）
        </el-button>
      </div>
      <el-select
        v-model="form.effects"
        multiple
        filterable
        placeholder="选择已有效果，或点击右上角直接新建专属效果"
        style="width: 100%"
      >
        <el-option v-for="effect in effects" :key="effect.key" :label="`${effect.name} (${effect.key})`" :value="effect.key" />
      </el-select>
      <div v-if="form.effects.length" class="attached-effects">
        <div v-for="ek in form.effects" :key="ek" class="attached-chip">
          <span>{{ effectLabel(ek) }} <code>{{ ek }}</code></span>
          <el-button size="small" link type="primary" @click="editInlineEffect(ek)">编辑逻辑/公式</el-button>
        </div>
      </div>
    </el-form>
    <template #footer>
      <el-button @click="open = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="loading || !meta" @click="save">
        立即保存并生效
      </el-button>
    </template>

    <RuleDialog
      v-model="subRuleOpen"
      :category="subRuleCategory"
      :record="subRuleRecord"
      :initial-data="subRuleInitial"
      @saved-record="onSubRuleSaved"
    />
  </el-dialog>
</template>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 16px;
}
.inline-select {
  display: flex;
  gap: 6px;
  width: 100%;
}
.inline-select :deep(.el-select) {
  flex: 1;
}
.section {
  margin: 12px 0 8px;
  font-weight: 600;
  font-size: 13px;
}
.effect-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px 16px;
}
.stat {
  display: flex;
  align-items: center;
  gap: 6px;
}
.stat-name {
  width: 110px;
  font-size: 13px;
  text-align: right;
  color: var(--el-text-color-regular);
}
.stat-input {
  width: 100px;
}
.unit {
  width: 12px;
  font-size: 12px;
}
.attached-effects {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.attached-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  font-size: 12px;
}
.attached-chip code {
  color: var(--el-text-color-secondary);
}
@media (max-width: 680px) {
  .row,
  .stats {
    grid-template-columns: 1fr;
  }
}
</style>
