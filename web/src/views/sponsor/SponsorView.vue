<script setup lang="ts">
import { onMounted } from 'vue'
import { useRulesStore } from '@/stores/rules'
import SettingsPanel from '@/views/settings/SettingsPanel.vue'
import type { FieldSpec } from '@/views/settings/settingFields'

const rules = useRulesStore()

const CARDS = [
  { kind: 'week', name: '周卡' },
  { kind: 'month', name: '月卡' },
  { kind: 'year', name: '年卡' },
] as const
const YEAR_BONUS = '年卡有效期内加成'
const GEM = '定制宝石'

const fields: FieldSpec[] = [
  ...CARDS.flatMap(({ kind, name }): FieldSpec[] => [
    { id: `${kind}_days`, label: '有效天数', group: name, setting: 'card_days', path: kind, min: 1, max: 36500, precision: 0 },
    { id: `${kind}_grant_stamina`, label: '发卡特殊体力', group: name, setting: 'card_grant', path: kind, index: 0, min: 0, max: 1e9, precision: 0 },
    { id: `${kind}_grant_pity`, label: '发卡保底', group: name, setting: 'card_grant', path: kind, index: 1, min: 0, max: 1e9, precision: 0 },
    { id: `${kind}_daily_stamina`, label: '每日签到普通体力', group: name, setting: 'card_daily', path: kind, index: 0, min: 0, max: 1e9, precision: 0 },
    { id: `${kind}_daily_pity`, label: '每日签到保底', group: name, setting: 'card_daily', path: kind, index: 1, min: 0, max: 1e9, precision: 0 },
    { id: `${kind}_daily_tower`, label: '每日额外免费爬塔', group: name, setting: 'card_daily', path: kind, index: 2, min: 0, max: 1e9, precision: 0 },
    { id: `${kind}_extra_kinds`, label: '额外背包格数', group: name, setting: `${kind}_card_extra_kinds`, min: 0, max: 1e9, precision: 0 },
  ]),
  { id: 'year_checkin_stamina_pct', label: '签到基础体力加成（%）', group: YEAR_BONUS, setting: 'year_checkin_stamina_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_exp_bonus_pct', label: '副本与爬塔经验加成（%）', group: YEAR_BONUS, setting: 'year_exp_bonus_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_coin_bonus_pct', label: '副本与爬塔代币加成（%）', group: YEAR_BONUS, setting: 'year_coin_bonus_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_equipment_drop_pct', label: '装备掉率加成（%）', group: YEAR_BONUS, setting: 'year_equipment_drop_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_normal_weight_reduction_pct', label: '普通怪权重降低（%）', group: YEAR_BONUS, setting: 'year_normal_weight_reduction_pct', min: 0, max: 100, precision: 0 },
  { id: 'year_cooldown_reduction_pct', label: '副本与爬塔冷却缩短（%）', group: YEAR_BONUS, setting: 'year_cooldown_reduction_pct', min: 0, max: 100, precision: 0 },
  { id: 'boss_every', label: '每几次战斗必遇 1 次首领', group: GEM, setting: 'boss_every', min: 1, max: 100000, precision: 0 },
  { id: 'gem_drop_pct', label: '掉落加成（%）', group: GEM, setting: 'gem_bonus', path: 'drop_pct', min: 0, max: 10000, precision: 0 },
  { id: 'gem_coin_pct', label: '代币加成（%）', group: GEM, setting: 'gem_bonus', path: 'coin_pct', min: 0, max: 10000, precision: 0 },
  { id: 'gem_exp_pct', label: '经验加成（%）', group: GEM, setting: 'gem_bonus', path: 'exp_pct', min: 0, max: 10000, precision: 0 },
]
const groups = [...CARDS.map((c) => c.name), YEAR_BONUS, GEM]

onMounted(() => rules.refresh())
</script>

<template>
  <div class="settings-page">
    <div class="intro">
      <h2>赞助卡与定制宝石</h2>
      <p>管理周卡、月卡、年卡的有效期、发卡奖励、每日签到奖励和背包格数，年卡有效期内的各项加成，以及定制宝石的权益。点击保存后自动完成引擎校验并立即生效。</p>
    </div>
    <SettingsPanel :fields="fields" :groups="groups">
      普通体力受体力上限限制。装备掉率加成不含宝石、材料和道具；降低的普通怪权重分配给精英和 BOSS。
    </SettingsPanel>
  </div>
</template>

<style scoped>
.settings-page { max-width: 1280px; margin: auto; }
.intro { margin: 4px 0 12px; }
h2 { margin: 0 0 8px; }
.intro p { line-height: 1.7; margin: 0; color: var(--el-text-color-regular); font-size: 14px; }
</style>
