<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRulesStore } from '@/stores/rules'
import SettingsPanel from './SettingsPanel.vue'
import type { FieldSpec } from './settingFields'

const rules = useRulesStore()
const activeTab = ref<'boss' | 'combat' | 'shop'>('boss')

const BOSS = '世界 BOSS 战斗面板'
const BOSS_RULES = '挑战与奖励结算'
const bossFields: FieldSpec[] = [
  { id: 'wb_hp', label: '初始生命（每天生命不低于它）', group: BOSS, setting: 'world_boss', path: 'hp', min: 1, max: 1e15, precision: 0 },
  { id: 'wb_rank', label: '生命倍率：历史最高前十总伤害 ×（%）', group: BOSS, setting: 'world_boss', path: 'hp_rank_pct', min: 0, max: 1e6, precision: 0, fallback: 120 },
  { id: 'wb_atk', label: '基础攻击', group: BOSS, setting: 'world_boss', path: 'atk', min: 0, max: 1e12, precision: 0 },
  { id: 'wb_every', label: '成长间隔（回合）', group: BOSS, setting: 'world_boss', path: 'growth_rounds', min: 1, max: 100000, precision: 0, fallback: 10 },
  { id: 'wb_growth', label: '每次增加基础攻击（%）', group: BOSS, setting: 'world_boss', path: 'atk_growth_pct', min: 0, max: 10000, precision: 2, step: 10 },
  { id: 'wb_heal', label: '每次降低对手治疗量（%）', group: BOSS, setting: 'world_boss', path: 'heal_down_pct', min: 0, max: 100, precision: 2, fallback: 2 },
  { id: 'world_boss_daily_limit', label: '每日挑战次数上限', group: BOSS_RULES, setting: 'world_boss_daily_limit', min: 1, max: 1000, precision: 0 },
  { id: 'world_boss_challenge_stamina', label: '每次挑战获得普通体力', group: BOSS_RULES, setting: 'world_boss_challenge_stamina', min: 0, max: 10000, precision: 0 },
  { id: 'world_boss_cooldown', label: '挑战冷却时间（秒）', group: BOSS_RULES, setting: 'world_boss_cooldown', min: 0, max: 86400, precision: 0 },
  { id: 'wb_kill_exp', label: '击杀奖励：当前等级经验（%）', group: BOSS_RULES, setting: 'world_boss', path: 'kill_exp_pct', min: 0, max: 1e6, precision: 0, fallback: 5 },
  { id: 'world_boss_settle_hour', label: '每日结算小时（0～23 点）', group: BOSS_RULES, setting: 'world_boss_settle_hour', min: 0, max: 23, precision: 0 },
  { id: 'world_boss_top_n', label: '排行榜奖励名额数', group: BOSS_RULES, setting: 'world_boss_top_n', min: 1, max: 1000, precision: 0 },
  { id: 'world_boss_participation_coins', label: '参与保底世界币奖励', group: BOSS_RULES, setting: 'world_boss_participation_coins', min: 0, max: 1000000, precision: 0 },
]

const COMBAT = '战斗全局参数'
const GROWTH = '成长与强化淬炼'
const PITY = '副本保底与礼盒跨界解锁'
const SHOP = '系统商品'
const TOWER = '爬塔次数与掉落'
const combatFields: FieldSpec[] = [
  { id: 'max_rounds', label: '默认战斗回合上限', group: COMBAT, setting: 'max_rounds', min: 1, max: 100000, precision: 0 },
  { id: 'draw_idle_rounds', label: '无伤害判平局回合数', group: COMBAT, setting: 'draw_idle_rounds', min: 1, max: 100000, precision: 0 },
  { id: 'default_crit_dmg', label: '默认暴击伤害（%）', group: COMBAT, setting: 'default_crit_dmg', min: 0, max: 100000, precision: 0 },
  { id: 'monster_default_dodge', label: '怪物默认闪避率（%）', group: COMBAT, setting: 'monster_default_dodge', min: 0, max: 100, precision: 0 },
  { id: 'challenge_cooldown', label: '副本挑战冷却（秒）', group: COMBAT, setting: 'challenge_cooldown', min: 0, max: 86400, precision: 0 },
  { id: 'stamina_cap', label: '普通体力基础上限', group: GROWTH, setting: 'stamina_cap', min: 1, max: 1000000, precision: 0, fallback: 2000 },
  { id: 'hp_per_level', label: '角色每升 1 级增加生命', group: GROWTH, setting: 'hp_per_level', min: 0, max: 1000000, precision: 0 },
  { id: 'atk_per_level', label: '角色每升 1 级增加攻击', group: GROWTH, setting: 'atk_per_level', min: 0, max: 1000000, precision: 0 },
  { id: 'temper_cap_pct', label: '装备淬炼百分比上限（%）', group: GROWTH, setting: 'temper_cap_pct', min: 0, max: 100, precision: 0 },
  { id: 'enhance_cost_base', label: '装备强化基础代币费用', group: GROWTH, setting: 'enhance_cost_base', min: 1, max: 1e9, precision: 0 },
  { id: 'enhance_cost_growth', label: '强化每级费用增长倍率', group: GROWTH, setting: 'enhance_cost_growth', min: 0.01, max: 100, precision: 2, step: 0.05 },
  { id: 'enhance_refund_rate', label: '分解退还强化费用比例（%）', group: GROWTH, setting: 'enhance_refund_rate', min: 0, max: 100, precision: 0 },
  { id: 'pity_per_dungeon', label: '每副本装备保底系数', group: PITY, setting: 'pity_per_dungeon', min: 1, max: 100000, precision: 0 },
  { id: 'pity_gem_per_dungeon', label: '定制宝石减免后每副本保底系数', group: PITY, setting: 'pity_gem_per_dungeon', min: 1, max: 100000, precision: 0 },
  { id: 'hidden_gem_pity_per_dungeon', label: '隐秘掉落宝石扣除每副本保底系数', group: PITY, setting: 'hidden_gem_pity_per_dungeon', min: 1, max: 100000, precision: 0 },
  { id: 'pity_gain_hidden', label: '击败隐秘怪基础增加保底值', group: PITY, setting: 'pity_gain', path: 'hidden', min: 0, max: 100000, precision: 0 },
  { id: 'dungeon_unlock_mult', label: '礼盒与跨界解锁等级·副本号系数', group: PITY, setting: 'dungeon_unlock_mult', min: 0, max: 1000, precision: 0 },
  { id: 'dungeon_unlock_base', label: '礼盒与跨界解锁等级·基础偏移', group: PITY, setting: 'dungeon_unlock_base', min: 0, max: 10000, precision: 0 },
]
const shopFields: FieldSpec[] = [
  { id: 'shop_exp_price', label: '副本经验加成默认单价（世界币）', group: SHOP, setting: 'world_shop_exp', path: 'price', min: 1, max: 1e9, precision: 0, fallback: 50 },
  { id: 'shop_exp_pct', label: '副本经验加成：每次加成（%）', group: SHOP, setting: 'world_shop_exp', path: 'pct', min: 0, max: 1000, precision: 0, fallback: 2 },
  { id: 'shop_exp_levels', label: '副本经验加成：每多少级可多买 1 次', group: SHOP, setting: 'world_shop_exp', path: 'levels', min: 1, max: 1000, precision: 0, fallback: 5 },
  { id: 'world_shop_price', label: '世界币礼盒默认单价', group: SHOP, setting: 'world_shop_price', min: 0, max: 1e9, precision: 0 },
  { id: 'tower_free_runs', label: '每日免费爬塔次数（用完后花体力继续，不限次数）', group: TOWER, setting: 'tower_free_runs', min: 0, max: 1000, precision: 0 },
  { id: 'tower_extra_stamina', label: '付费爬塔每次消耗体力', group: TOWER, setting: 'tower_extra_stamina', min: 0, max: 100000, precision: 0 },
  { id: 'drop_keep_normal', label: '爬塔掉率保留：普通怪（%）', group: TOWER, setting: 'drop_keep', path: 'normal', min: 0, max: 100, precision: 0, fallback: 50 },
  { id: 'drop_keep_elite', label: '爬塔掉率保留：精英怪（%）', group: TOWER, setting: 'drop_keep', path: 'elite', min: 0, max: 100, precision: 0, fallback: 50 },
  { id: 'drop_keep_boss', label: '爬塔掉率保留：首领（%）', group: TOWER, setting: 'drop_keep', path: 'boss', min: 0, max: 100, precision: 0, fallback: 50 },
]

onMounted(() => rules.refresh())
</script>

<template>
  <div class="settings-page">
    <div class="intro">
      <h2>全局规则与世界 BOSS</h2>
      <p>管理世界 BOSS 的生命、攻击成长与奖励规则，以及战斗全局参数、角色升级与装备强化淬炼上限。点击保存后自动完成引擎校验并立即生效。赞助卡和定制宝石的权益在左侧「赞助权益」板块里修改。</p>
    </div>
    <el-tabs v-model="activeTab">
      <el-tab-pane label="世界 BOSS 设定" name="boss" />
      <el-tab-pane label="战斗与养成设定" name="combat" />
      <el-tab-pane label="商城与爬塔设定" name="shop" />
    </el-tabs>
    <SettingsPanel v-if="activeTab === 'boss'" :fields="bossFields" :groups="[BOSS, BOSS_RULES]">
      <p>
        世界 BOSS 全服共用一条血：每天第一次挑战时，生命 = 今天以前每天排行榜前 N 名（N 为排行榜奖励名额数）累计伤害之和的最大值 × 生命倍率，且不低于“初始生命”（默认 120 万）。当天还没人打掉过血时，改了生命设定会立即生效。
        打出最后一击的玩家算击杀，获得当前等级升级所需经验的对应百分比。被击杀后当天不再刷新，次日重生。管理员挑战不扣血量。
      </p>
      <p>
        防御与法抗固定为 0、必定先手且免疫标记为“世界 BOSS 免疫”的负面层数。攻击按公式 <code>world_boss_atk</code> 成长：每过一个成长间隔增加一次基础攻击，同时对手的治疗量（含吸血）降低一次，累计生效（间隔 10 回合时，第 1～10 回合为基础值，第 11 回合起攻击 200%、治疗 -2%，第 21 回合起攻击 300%、治疗 -4%……）。
      </p>
    </SettingsPanel>
    <SettingsPanel v-else-if="activeTab === 'combat'" :fields="combatFields" :groups="[COMBAT, GROWTH, PITY]">
      <p>普通体力基础上限默认为 2000，每满 10 级增加 200。按默认设定，10 级上限为 2200，20 级为 2400。特殊体力单独计算。</p>
      强化单级倍率与成功率可在「公式与机制库 → 伤害与系统公式」中直接调整（<code>enhance_stat_mult</code>、<code>enhance_success</code>）。
    </SettingsPanel>
    <SettingsPanel v-else :fields="shopFields" :groups="[SHOP, TOWER]">
      默认单价仅影响跟随规则定价的内置商品。单独定价、库存和上下架请到
      <router-link to="/shop">商城管理</router-link> 调整。
    </SettingsPanel>
  </div>
</template>

<style scoped>
.settings-page { max-width: 1280px; margin: auto; }
.intro { margin: 4px 0 12px; }
h2 { margin: 0 0 8px; }
.intro p { line-height: 1.7; margin: 0; color: var(--el-text-color-regular); font-size: 14px; }
</style>
