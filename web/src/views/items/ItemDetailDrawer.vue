<script setup lang="ts">
// 装备一站式详情工作台（右侧抽屉）：支持在抽屉内就地新建/修改装备属性、专属效果、套装档位及伤害计算公式，保存即生效。
import { computed, h, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import DamageFlowPanel from './DamageFlowPanel.vue'
import ItemEditDialog from './ItemEditDialog.vue'
import FormulaEditDialog from '@/views/formulas/FormulaEditDialog.vue'
import RuleDialog from '@/views/rules/RuleDialog.vue'
import {
  DAMAGE_LABELS,
  fetchFormulas,
  fetchItem,
  formatStat,
  type EffectDetail,
  type FormulaRef,
  type ItemDetail,
} from '@/api/catalog'
import { deleteItem, showError, updateItem } from '@/api/edit'
import { fetchRecords, type Category, type RuleDocument, type RuleRecord } from '@/api/rulesManage'
import { useRulesStore } from '@/stores/rules'

const props = defineProps<{ itemId: number | null }>()
const emit = defineEmits<{ close: []; changed: []; createdCopy: [id: number]; renumbered: [id: number] }>()
const rules = useRulesStore()

const editing = ref(false)
const copyMode = ref(false)
const detail = ref<ItemDetail | null>(null)
const allFormulas = ref<FormulaRef[]>([])
const loading = ref(false)
const error = ref('')
const tab = ref('basic')
const nonZeroOnly = ref(true)

// 就地编辑效果或套装
const ruleDialogOpen = ref(false)
const ruleCategory = ref<Category>('effects')
const ruleRecord = ref<RuleRecord | null>(null)
const ruleInitial = ref<RuleDocument | null>(null)
const attachEffectOnSave = ref(false)

// 就地编辑或新建公式
const formulaDialogOpen = ref(false)
const currentFormula = ref<FormulaRef | null>(null)

async function load(id: number | null, keepTab = false) {
  if (!keepTab) {
    detail.value = null
    tab.value = 'basic'
  }
  error.value = ''
  if (id == null) return
  loading.value = !keepTab
  try {
    const [d, fList] = await Promise.all([fetchItem(id), fetchFormulas()])
    detail.value = d
    allFormulas.value = fList
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

watch(() => props.itemId, (id) => void load(id), { immediate: true })
watch(() => rules.revision, () => void load(props.itemId, true))

function openEdit(asCopy = false) {
  copyMode.value = asCopy
  editing.value = true
}

function onSaved(d: ItemDetail) {
  if (copyMode.value) {
    emit('changed')
    emit('createdCopy', d.item.id)
    return
  }
  if (props.itemId !== d.item.id) {
    emit('renumbered', d.item.id)
    return
  }
  detail.value = d
  emit('changed')
}

async function openEffectEditor(effectId: string) {
  try {
    const list = await fetchRecords('effects')
    const found = list.records.find((r) => r.key === effectId)
    if (!found) {
      ElMessage.warning(`未找到效果 ${effectId}`)
      return
    }
    ruleCategory.value = 'effects'
    ruleRecord.value = found
    ruleInitial.value = null
    attachEffectOnSave.value = false
    ruleDialogOpen.value = true
  } catch (e) {
    await showError(e, '读取效果失败')
  }
}

function createOwnEffect() {
  const d = detail.value
  if (!d) return
  ruleCategory.value = 'effects'
  ruleRecord.value = null
  const suffix = Date.now().toString(36).slice(-4)
  ruleInitial.value = {
    id: `item_${d.item.id}_${suffix}`,
    name: `${d.item.name}·专属`,
    desc: '',
    params: {},
    static: [],
    auras: [],
    triggers: [],
  }
  attachEffectOnSave.value = true
  ruleDialogOpen.value = true
}

async function detachOwnEffect(effectId: string) {
  const d = detail.value
  if (!d) return
  try {
    const updated = await updateItem(d.item.id, {
      ...d.item,
      effects: d.item.effects.filter((x) => x !== effectId),
    })
    detail.value = updated
    ElMessage.success('已从本装备移除该效果绑定')
    emit('changed')
  } catch (e) {
    await showError(e, '移除效果绑定失败')
  }
}

async function openSetEditor(setName: string) {
  try {
    const list = await fetchRecords('sets')
    const found = list.records.find((r) => r.key === setName)
    if (!found) {
      ElMessage.warning(`未找到套装 ${setName}`)
      return
    }
    ruleCategory.value = 'sets'
    ruleRecord.value = found
    ruleInitial.value = null
    attachEffectOnSave.value = false
    ruleDialogOpen.value = true
  } catch (e) {
    await showError(e, '读取套装失败')
  }
}

async function onRuleSavedRecord(rec: RuleRecord) {
  const d = detail.value
  if (attachEffectOnSave.value && d && ruleCategory.value === 'effects' && !d.item.effects.includes(rec.key)) {
    try {
      detail.value = await updateItem(d.item.id, {
        ...d.item,
        effects: [...d.item.effects, rec.key],
      })
      ElMessage.success(`已新建效果「${rec.name}」并自动挂载到「${d.item.name}」`)
    } catch (e) {
      await showError(e, '效果已创建，但挂载到装备失败')
    }
  }
  attachEffectOnSave.value = false
  emit('changed')
  await load(props.itemId, true)
}

function openFormulaEditor(f: FormulaRef | null) {
  currentFormula.value = f
  formulaDialogOpen.value = true
}

async function onFormulaSaved() {
  emit('changed')
  await load(props.itemId, true)
}

async function onDelete() {
  const d = detail.value
  if (!d) return
  try {
    await ElMessageBox.confirm(
      h('div', [
        h('p', `确定删除装备「${d.item.name}」吗？同时会清理怪物掉落中的该装备与关联的整条装备合成配方。`),
        h('p', '删除立即生效，玩家背包中的这件装备及相关市场挂单将被清理，对应穿戴和强化、淬炼将清空。'),
      ]),
      '删除装备',
      { confirmButtonText: '确认删除并生效', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteItem(d.item.id)
    ElMessage.success('装备已删除并立即生效')
    emit('changed')
    emit('close')
  } catch (e) {
    await showError(e, '删除失败')
  }
}

const visible = computed({
  get: () => props.itemId != null,
  set: (v: boolean) => {
    if (!v) emit('close')
  },
})

const stats = computed(() => {
  const all = detail.value?.stats ?? []
  return nonZeroOnly.value ? all.filter((s) => s.value !== 0) : all
})

const allEffects = computed<{ where: string; effect: EffectDetail }[]>(() => {
  const d = detail.value
  if (!d) return []
  const out: { where: string; effect: EffectDetail }[] = []
  for (const s of d.sets) {
    for (const t of s.tiers) {
      for (const e of t.effects) out.push({ where: `${s.name} · ${t.pieces} 件`, effect: e })
    }
  }
  for (const e of d.own_effects) out.push({ where: '装备自带', effect: e })
  return out
})
</script>

<template>
  <el-drawer v-model="visible" size="min(920px, 92vw)" :with-header="true" destroy-on-close>
    <template #header>
      <div v-if="detail" class="drawer-title">
        <span class="name">{{ detail.item.name }}</span>
        <el-tag size="small" type="info">#{{ detail.item.id }}</el-tag>
        <el-tag size="small" type="info">{{ detail.slot_label }}</el-tag>
        <el-tag v-if="detail.item.slot === 'weapon'" size="small" type="primary">
          {{ DAMAGE_LABELS[detail.item.damage_type ?? 'physical'] }}
        </el-tag>
        <el-tag size="small" type="success" effect="plain">实时生效</el-tag>
        <span class="spacer" />
        <el-tooltip :disabled="rules.canEdit" :content="rules.whyNot" placement="bottom">
          <span class="header-btns">
            <el-button size="small" type="primary" :disabled="!rules.canEdit" @click="openEdit(false)">
              修改属性/绑定
            </el-button>
            <el-button size="small" plain :disabled="!rules.canEdit" @click="openEdit(true)">
              克隆新建
            </el-button>
            <el-tooltip
              :disabled="rules.canEdit"
              content="删除全服装备需要管理员权限"
              placement="bottom"
            >
              <span>
                <el-button
                  size="small"
                  type="danger"
                  plain
                  :disabled="!rules.canEdit"
                  @click="onDelete"
                >
                  删除
                </el-button>
              </span>
            </el-tooltip>
          </span>
        </el-tooltip>
      </div>
      <span v-else>装备详情工作台</span>
    </template>

    <el-skeleton v-if="loading" :rows="8" animated />
    <el-result v-else-if="error" icon="error" title="读取失败" :sub-title="error" />
    <el-tabs v-else-if="detail" v-model="tab">
      <!-- 1. 套装与效果工作台（设为高频入口，基本信息与属性同屏或分栏） -->
      <el-tab-pane label="概览与面板属性" name="basic">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="编号">#{{ detail.item.id }}</el-descriptions-item>
          <el-descriptions-item label="名称">{{ detail.item.name }}</el-descriptions-item>
          <el-descriptions-item label="部位">{{ detail.slot_label }}</el-descriptions-item>
          <el-descriptions-item label="出售价格">{{ detail.item.price }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.item.slot === 'weapon'" label="武器伤害类型">
            {{ DAMAGE_LABELS[detail.item.damage_type ?? 'physical'] }}
          </el-descriptions-item>
          <el-descriptions-item label="主套装">{{ detail.item.sets[0] ?? '无（散件）' }}</el-descriptions-item>
          <el-descriptions-item label="副套装">{{ detail.item.sets[1] ?? '无' }}</el-descriptions-item>
          <el-descriptions-item label="赞助宝石">{{ detail.item.sponsor ? '是' : '否' }}</el-descriptions-item>
        </el-descriptions>

        <el-alert
          v-for="n in detail.notes"
          :key="n"
          :title="n"
          type="info"
          :closable="false"
          show-icon
          class="note"
        />

        <div class="stats-section-head">
          <h4>基础面板属性</h4>
          <el-switch v-model="nonZeroOnly" size="small" active-text="只看非 0 属性" />
        </div>
        <el-table :data="stats" size="small" stripe>
          <el-table-column prop="name" label="属性" width="220" />
          <el-table-column label="数值">
            <template #default="{ row }">
              <span :class="{ zero: row.value === 0, negative: row.value < 0 }">{{ formatStat(row) }}</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 2. 套装与效果闭环编辑 -->
      <el-tab-pane :label="`套装与效果 (${allEffects.length})`" name="effects">
        <div class="workbench-bar">
          <span class="wb-hint">可直接在此为本装备新建专属触发/被动效果，或就地修改已有效果与套装档位：</span>
          <div class="wb-actions">
            <el-button size="small" type="primary" :disabled="!rules.canEdit" @click="createOwnEffect">
              + 新增本装备专属效果
            </el-button>
            <el-button size="small" plain :disabled="!rules.canEdit" @click="openEdit(false)">
              挂载已有效果 / 切换套装
            </el-button>
          </div>
        </div>

        <el-empty
          v-if="!detail.sets.length && !detail.own_effects.length"
          description="这件装备尚未配置套装或自带效果，可点击上方按钮一键添加"
        />

        <section v-if="detail.own_effects.length" class="set">
          <h3>装备自带效果</h3>
          <div v-for="e in detail.own_effects" :key="e.id" class="effect-card">
            <div class="effect-card-head">
              <div>
                <b>{{ e.name }}</b>
                <code class="fx-code">{{ e.id }}</code>
              </div>
              <div v-if="rules.canEdit" class="fx-btns">
                <el-button size="small" type="primary" link @click="openEffectEditor(e.id)">
                  编辑效果逻辑与公式
                </el-button>
                <el-button size="small" type="danger" link @click="detachOwnEffect(e.id)">
                  解除绑定
                </el-button>
              </div>
            </div>
            <div v-if="e.desc" class="effect-desc">{{ e.desc }}</div>
            <ol class="logic">
              <li v-for="(line, i) in e.logic" :key="i">{{ line }}</li>
            </ol>
          </div>
        </section>

        <section v-for="s in detail.sets" :key="s.name" class="set">
          <h3>
            <span>{{ s.name }}</span>
            <el-tag size="small" :type="s.role === 'main' ? 'success' : 'info'">
              {{ s.role === 'main' ? '主套装' : '副套装' }}
            </el-tag>
            <el-button v-if="rules.canEdit" size="small" type="primary" link @click="openSetEditor(s.name)">
              编辑套装件数档位
            </el-button>
          </h3>
          <div v-if="s.members.length" class="members">同套装部件：{{ s.members.join('、') }}</div>
          <div v-for="t in s.tiers" :key="t.pieces" class="tier">
            <div class="tier-head">{{ t.pieces }} 件套效果</div>
            <div v-for="e in t.effects" :key="e.id" class="effect-card">
              <div class="effect-card-head">
                <div>
                  <b>{{ e.name }}</b>
                  <code class="fx-code">{{ e.id }}</code>
                </div>
                <el-button v-if="rules.canEdit" size="small" type="primary" link @click="openEffectEditor(e.id)">
                  编辑效果逻辑与公式
                </el-button>
              </div>
              <div v-if="e.desc" class="effect-desc">{{ e.desc }}</div>
              <ol class="logic">
                <li v-for="(line, i) in e.logic" :key="i">{{ line }}</li>
              </ol>
            </div>
          </div>
        </section>
      </el-tab-pane>

      <!-- 3. 伤害计算与公式 -->
      <el-tab-pane label="伤害计算与公式" name="damage" lazy>
        <DamageFlowPanel
          :flows="detail.flows"
          :formulas="detail.formulas"
          :effects="allEffects"
          :can-edit="rules.canEdit"
          :why-not="rules.whyNot"
          @edit-formula="openFormulaEditor"
          @create-formula="openFormulaEditor(null)"
          @edit-effect="openEffectEditor"
        />
      </el-tab-pane>
    </el-tabs>

    <ItemEditDialog
      v-model="editing"
      :item="detail?.item ?? null"
      :copy-mode="copyMode"
      @saved="onSaved"
    />
    <RuleDialog
      v-model="ruleDialogOpen"
      :category="ruleCategory"
      :record="ruleRecord"
      :initial-data="ruleInitial"
      @saved-record="onRuleSavedRecord"
    />
    <FormulaEditDialog
      v-model="formulaDialogOpen"
      :formula="currentFormula"
      :all="allFormulas"
      @saved="onFormulaSaved"
    />
  </el-drawer>
</template>

<style scoped>
.drawer-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}
.spacer {
  flex: 1;
}
.header-btns {
  display: inline-flex;
  gap: 6px;
}
.drawer-title .name {
  font-size: 18px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.note {
  margin-top: 12px;
}
.stats-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 18px 0 8px;
}
.stats-section-head h4 {
  margin: 0;
  font-size: 15px;
}
.workbench-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 12px;
  margin-bottom: 14px;
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}
.wb-hint {
  font-size: 12px;
  color: var(--el-text-color-regular);
}
.wb-actions {
  display: flex;
  gap: 8px;
}
.zero {
  color: var(--el-text-color-placeholder);
}
.negative {
  color: var(--el-color-danger);
}
.set {
  margin-bottom: 22px;
}
.set h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 0;
  font-size: 16px;
}
.members {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.tier {
  border-left: 3px solid var(--el-color-primary-light-5);
  padding-left: 12px;
  margin-bottom: 12px;
}
.tier-head {
  font-weight: 600;
  margin-bottom: 6px;
}
.effect-card {
  padding: 10px 12px;
  margin-bottom: 8px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.effect-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}
.fx-code {
  margin-left: 8px;
  font-size: 11px;
  padding: 1px 5px;
  background: var(--el-fill-color);
  border-radius: 4px;
  color: var(--el-text-color-secondary);
}
.fx-btns {
  display: flex;
  gap: 6px;
}
.effect-desc {
  font-size: 13px;
  color: var(--el-color-primary-dark-2);
  line-height: 1.6;
}
.logic {
  margin: 6px 0 0;
  padding-left: 20px;
  font-size: 13px;
  color: var(--el-text-color-regular);
  line-height: 1.7;
}
</style>
