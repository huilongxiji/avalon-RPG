<script setup lang="ts">
// 公式与机制库聚合工作台：统一收纳伤害与系统公式、公共效果模板、状态层数定义与套装档位定义。
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import FormulasView from './FormulasView.vue'
import RulesManageView from '@/views/rules/RulesManageView.vue'

const route = useRoute()
const router = useRouter()

type TabKey = 'formulas' | 'effects' | 'stacks' | 'sets'
const VALID_TABS: TabKey[] = ['formulas', 'effects', 'stacks', 'sets']

const activeTab = computed<TabKey>({
  get: () => {
    const q = String(route.query.tab ?? 'formulas') as TabKey
    return VALID_TABS.includes(q) ? q : 'formulas'
  },
  set: (val: TabKey) => {
    router.replace({ path: '/formulas', query: val === 'formulas' ? {} : { tab: val } })
  },
})
</script>

<template>
  <div class="hub-page">
    <div class="hub-intro">
      <div>
        <h2>公式与机制积木库</h2>
        <p>集中管理全服通用的伤害/成长计算公式、可复用的战斗效果模板、状态叠层规则与套装件数档位，任意修改即时生效。</p>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="hub-tabs">
      <el-tab-pane label="伤害与系统公式" name="formulas" lazy>
        <FormulasView embedded />
      </el-tab-pane>
      <el-tab-pane label="公共效果模板库" name="effects" lazy>
        <RulesManageView category="effects" embedded />
      </el-tab-pane>
      <el-tab-pane label="状态层数定义" name="stacks" lazy>
        <RulesManageView category="stacks" embedded />
      </el-tab-pane>
      <el-tab-pane label="套装件数档位" name="sets" lazy>
        <RulesManageView category="sets" embedded />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.hub-page {
  max-width: 1360px;
}
.hub-intro {
  margin-bottom: 10px;
}
.hub-intro h2 {
  margin: 0 0 6px;
  font-size: 20px;
}
.hub-intro p {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
</style>
