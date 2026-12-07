<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { request } from '@/api/client'
import { showError } from '@/api/edit'
import { useRulesStore } from '@/stores/rules'

type SettingValue = number | string | unknown[] | Record<string, unknown>
type Setting = { key: string; value: SettingValue; description: string }

interface FieldSpec {
  id: string
  label: string
  tab: 'boss' | 'combat' | 'year'
  group: string
  setting: string
  path?: string
  yearIndex?: number
  min: number
  max: number
  precision: number
  step?: number
}

const rules = useRulesStore()
const activeTab = ref<'boss' | 'combat' | 'year'>('boss')
const settings = ref<Setting[]>([])
const form = reactive<Record<string, number>>({})
const loading = ref(false)
const saving = ref(false)
const error = ref('')

const fields: FieldSpec[] = [
  // ---- 世界 BOSS 设定 ----
  { id: 'wb_hp', label: '世界 BOSS 生命上限', tab: 'boss', group: '世界 BOSS 战斗面板', setting: 'world_boss', path: 'hp', min: 1, max: 1e15, precision: 0 },
  { id: 'wb_atk', label: '世界 BOSS 基础攻击', tab: 'boss', group: '世界 BOSS 战斗面板', setting: 'world_boss', path: 'atk', min: 0, max: 1e12, precision: 0 },
  { id: 'wb_growth', label: '每回合攻击增长（%）', tab: 'boss', group: '世界 BOSS 战斗面板', setting: 'world_boss', path: 'atk_growth_pct', min: 0, max: 10000, precision: 2, step: 1 },
  { id: 'world_boss_daily_limit', label: '每日挑战次数上限', tab: 'boss', group: '挑战与奖励结算', setting: 'world_boss_daily_limit', min: 1, max: 1000, precision: 0 },
  { id: 'world_boss_challenge_stamina', label: '每次挑战消耗体力', tab: 'boss', group: '挑战与奖励结算', setting: 'world_boss_challenge_stamina', min: 0, max: 10000, precision: 0 },
  { id: 'world_boss_cooldown', label: '挑战冷却时间（秒）', tab: 'boss', group: '挑战与奖励结算', setting: 'world_boss_cooldown', min: 0, max: 86400, precision: 0 },
  { id: 'world_boss_settle_hour', label: '每日结算小时（0～23 点）', tab: 'boss', group: '挑战与奖励结算', setting: 'world_boss_settle_hour', min: 0, max: 23, precision: 0 },
  { id: 'world_boss_top_n', label: '排行榜奖励名额数', tab: 'boss', group: '挑战与奖励结算', setting: 'world_boss_top_n', min: 1, max: 1000, precision: 0 },
  { id: 'world_boss_participation_coins', label: '参与保底世界币奖励', tab: 'boss', group: '挑战与奖励结算', setting: 'world_boss_participation_coins', min: 0, max: 1000000, precision: 0 },

  // ---- 战斗与养成设定 ----
  { id: 'max_rounds', label: '默认战斗回合上限', tab: 'combat', group: '战斗全局参数', setting: 'max_rounds', min: 1, max: 100000, precision: 0 },
  { id: 'draw_idle_rounds', label: '无伤害判平局回合数', tab: 'combat', group: '战斗全局参数', setting: 'draw_idle_rounds', min: 1, max: 100000, precision: 0 },
  { id: 'default_crit_dmg', label: '默认暴击伤害（%）', tab: 'combat', group: '战斗全局参数', setting: 'default_crit_dmg', min: 0, max: 100000, precision: 0 },
  { id: 'monster_default_dodge', label: '怪物默认闪避率（%）', tab: 'combat', group: '战斗全局参数', setting: 'monster_default_dodge', min: 0, max: 100, precision: 0 },
  { id: 'challenge_cooldown', label: '副本挑战冷却（秒）', tab: 'combat', group: '战斗全局参数', setting: 'challenge_cooldown', min: 0, max: 86400, precision: 0 },
  { id: 'hp_per_level', label: '角色每升 1 级增加生命', tab: 'combat', group: '成长与强化淬炼', setting: 'hp_per_level', min: 0, max: 1000000, precision: 0 },
  { id: 'atk_per_level', label: '角色每升 1 级增加攻击', tab: 'combat', group: '成长与强化淬炼', setting: 'atk_per_level', min: 0, max: 1000000, precision: 0 },
  { id: 'temper_cap_pct', label: '装备淬炼百分比上限（%）', tab: 'combat', group: '成长与强化淬炼', setting: 'temper_cap_pct', min: 0, max: 100, precision: 0 },
  { id: 'enhance_cost_base', label: '装备强化基础代币费用', tab: 'combat', group: '成长与强化淬炼', setting: 'enhance_cost_base', min: 1, max: 1e9, precision: 0 },
  { id: 'enhance_cost_growth', label: '强化每级费用增长倍率', tab: 'combat', group: '成长与强化淬炼', setting: 'enhance_cost_growth', min: 0.01, max: 100, precision: 2, step: 0.05 },
  { id: 'enhance_refund_rate', label: '分解退还强化费用比例（%）', tab: 'combat', group: '成长与强化淬炼', setting: 'enhance_refund_rate', min: 0, max: 100, precision: 0 },
  { id: 'pity_per_dungeon', label: '每副本装备保底系数', tab: 'combat', group: '副本保底与礼盒跨界解锁', setting: 'pity_per_dungeon', min: 1, max: 100000, precision: 0 },
  { id: 'pity_gem_per_dungeon', label: '定制宝石减免后每副本保底系数', tab: 'combat', group: '副本保底与礼盒跨界解锁', setting: 'pity_gem_per_dungeon', min: 1, max: 100000, precision: 0 },
  { id: 'hidden_gem_pity_per_dungeon', label: '隐秘掉落宝石扣除每副本保底系数', tab: 'combat', group: '副本保底与礼盒跨界解锁', setting: 'hidden_gem_pity_per_dungeon', min: 1, max: 100000, precision: 0 },
  { id: 'pity_gain_hidden', label: '击败隐秘怪基础增加保底值', tab: 'combat', group: '副本保底与礼盒跨界解锁', setting: 'pity_gain', path: 'hidden', min: 0, max: 100000, precision: 0 },
  { id: 'dungeon_unlock_mult', label: '礼盒与跨界解锁等级·副本号系数', tab: 'combat', group: '副本保底与礼盒跨界解锁', setting: 'dungeon_unlock_mult', min: 0, max: 1000, precision: 0 },
  { id: 'dungeon_unlock_base', label: '礼盒与跨界解锁等级·基础偏移', tab: 'combat', group: '副本保底与礼盒跨界解锁', setting: 'dungeon_unlock_base', min: 0, max: 10000, precision: 0 },

  // ---- 年卡设定 ----
  { id: 'days', label: '有效天数', tab: 'year', group: '有效期与发卡奖励', setting: 'card_days', yearIndex: -1, min: 1, max: 36500, precision: 0 },
  { id: 'grant_stamina', label: '发卡特殊体力', tab: 'year', group: '有效期与发卡奖励', setting: 'card_grant', yearIndex: 0, min: 0, max: 1e9, precision: 0 },
  { id: 'grant_pity', label: '发卡保底', tab: 'year', group: '有效期与发卡奖励', setting: 'card_grant', yearIndex: 1, min: 0, max: 1e9, precision: 0 },
  { id: 'daily_stamina', label: '每日普通体力', tab: 'year', group: '每日签到奖励', setting: 'card_daily', yearIndex: 0, min: 0, max: 1e9, precision: 0 },
  { id: 'daily_pity', label: '每日保底', tab: 'year', group: '每日签到奖励', setting: 'card_daily', yearIndex: 1, min: 0, max: 1e9, precision: 0 },
  { id: 'daily_tower', label: '每日额外免费爬塔', tab: 'year', group: '每日签到奖励', setting: 'card_daily', yearIndex: 2, min: 0, max: 1e9, precision: 0 },
  { id: 'year_card_extra_kinds', label: '额外背包格数', tab: 'year', group: '有效期内加成', setting: 'year_card_extra_kinds', min: 0, max: 1e9, precision: 0 },
  { id: 'year_checkin_stamina_pct', label: '签到基础体力加成（%）', tab: 'year', group: '有效期内加成', setting: 'year_checkin_stamina_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_exp_bonus_pct', label: '副本与爬塔经验加成（%）', tab: 'year', group: '有效期内加成', setting: 'year_exp_bonus_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_coin_bonus_pct', label: '副本与爬塔代币加成（%）', tab: 'year', group: '有效期内加成', setting: 'year_coin_bonus_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_equipment_drop_pct', label: '装备掉率加成（%）', tab: 'year', group: '有效期内加成', setting: 'year_equipment_drop_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_normal_weight_reduction_pct', label: '普通怪权重降低（%）', tab: 'year', group: '有效期内加成', setting: 'year_normal_weight_reduction_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_cooldown_reduction_pct', label: '副本与爬塔冷却缩短（%）', tab: 'year', group: '有效期内加成', setting: 'year_cooldown_reduction_pct', min: 0, max: 100, precision: 0 },
]

const tabGroups: Record<'boss' | 'combat' | 'year', string[]> = {
  boss: ['世界 BOSS 战斗面板', '挑战与奖励结算'],
  combat: ['战斗全局参数', '成长与强化淬炼', '副本保底与礼盒跨界解锁'],
  year: ['有效期与发卡奖励', '每日签到奖励', '有效期内加成'],
}

function readField(field: FieldSpec): number {
  const row = settings.value.find((s) => s.key === field.setting)
  if (!row) return 0
  if (field.path) {
    return Number((row.value as Record<string, unknown>)[field.path] ?? 0)
  }
  if (field.yearIndex !== undefined) {
    const year = (row.value as Record<string, number | number[]>).year!
    return field.yearIndex === -1 ? (year as number) : (year as number[])[field.yearIndex]!
  }
  return Number(row.value ?? 0)
}

async function load() {
  loading.value = true
  try {
    settings.value = await request<Setting[]>('/api/v1/rules/catalog/settings')
    for (const field of fields) {
      form[field.id] = readField(field)
    }
    error.value = ''
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

async function saveTab(tab: 'boss' | 'combat' | 'year') {
  saving.value = true
  try {
    const tabFields = fields.filter((f) => f.tab === tab)
    const keys = new Set(tabFields.map((f) => f.setting))
    const changed: Setting[] = JSON.parse(JSON.stringify(settings.value.filter((s) => keys.has(s.key))))
    for (const field of tabFields) {
      const row = changed.find((s) => s.key === field.setting)
      if (!row) continue
      const val = form[field.id]!
      if (field.path) {
        ;(row.value as Record<string, number>)[field.path] = field.precision === 0 ? Math.round(val) : val
      } else if (field.yearIndex !== undefined) {
        const values = row.value as Record<string, number | number[]>
        if (field.yearIndex === -1) values.year = Math.round(val)
        else (values.year as number[])[field.yearIndex] = Math.round(val)
      } else {
        row.value = field.precision === 0 ? Math.round(val) : val
      }
    }
    await request('/api/v1/rules/settings', { method: 'PUT', body: JSON.stringify(changed) })
    ElMessage.success('设定已保存并立即对全服和桌面模拟器生效')
    await rules.changed()
  } catch (e) {
    await showError(e, '没有保存')
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  await rules.refresh()
  await load()
})
watch(() => rules.revision, load)
</script>

<template>
  <div class="settings-page">
    <div class="intro">
      <h2>全局规则与世界 BOSS</h2>
      <p>管理世界 BOSS 生命/攻击/每回合成长与奖励规则、战斗全局参数、角色升级与装备强化淬炼上限，以及赞助年卡配置。点击保存后自动完成引擎校验并立即生效。</p>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <el-skeleton v-else-if="loading" :rows="10" animated />
    <template v-else>
      <el-tabs v-model="activeTab">
        <el-tab-pane label="世界 BOSS 设定" name="boss" />
        <el-tab-pane label="战斗与养成设定" name="combat" />
        <el-tab-pane label="赞助年卡设定" name="year" />
      </el-tabs>
      <el-form label-position="top" :disabled="!rules.canEdit || saving">
        <div class="groups">
          <el-card v-for="group in tabGroups[activeTab]" :key="group" shadow="never">
            <template #header>{{ group }}</template>
            <el-form-item
              v-for="field in fields.filter((f) => f.tab === activeTab && f.group === group)"
              :key="field.id"
              :label="field.label"
            >
              <el-input-number
                v-model="form[field.id]"
                :min="field.min"
                :max="field.max"
                :precision="field.precision"
                :step="field.step ?? 1"
                controls-position="right"
              />
            </el-form-item>
          </el-card>
        </div>
        <p v-if="activeTab === 'boss'" class="hint">
          世界 BOSS 防御与法抗固定为 0、必定先手且免疫标记为“世界 BOSS 免疫”的负面层数；每回合攻击按公式 <code>world_boss_atk</code> 递增。桌面模拟器重新载入云端规则后会同步使用此处的默认数值。
        </p>
        <p v-else-if="activeTab === 'combat'" class="hint">
          强化单级倍率与成功率可在「公式与机制库 → 伤害与系统公式」中直接调整（<code>enhance_stat_mult</code>、<code>enhance_success</code>）。
        </p>
        <p v-else class="hint">
          普通体力受体力上限限制。装备掉率加成不含宝石、材料和道具；降低的普通怪权重分配给精英和 BOSS。
        </p>
        <div class="save-bar">
          <el-button type="primary" :loading="saving" :disabled="!rules.canEdit || !!error" @click="saveTab(activeTab)">
            立即保存并生效
          </el-button>
          <span v-if="!rules.canEdit" class="hint">{{ rules.whyNot }}</span>
        </div>
      </el-form>
    </template>
  </div>
</template>

<style scoped>
.settings-page { max-width: 1280px; margin: auto; }
.intro { margin: 4px 0 12px; }
h2 { margin: 0 0 8px; }
p { line-height: 1.7; margin: 0; color: var(--el-text-color-regular); font-size: 14px; }
.groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; margin-top: 8px; }
.el-input-number { width: 100%; }
.hint { color: var(--el-text-color-secondary); font-size: 13px; margin: 14px 0; line-height: 1.7; }
.save-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
code { background: var(--el-fill-color-light); padding: 1px 5px; border-radius: 4px; font-size: 12px; }
</style>
