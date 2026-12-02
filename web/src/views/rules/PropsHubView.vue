<script setup lang="ts">
// 道具与合成配方聚合工作台：统一管理道具与礼盒定义、装备合成配方与道具合成配方。
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RulesManageView from './RulesManageView.vue'

const route = useRoute()
const router = useRouter()

type TabKey = 'props' | 'recipes' | 'prop_recipes'
const VALID_TABS: TabKey[] = ['props', 'recipes', 'prop_recipes']

const activeTab = computed<TabKey>({
  get: () => {
    const q = String(route.query.tab ?? 'props') as TabKey
    return VALID_TABS.includes(q) ? q : 'props'
  },
  set: (val: TabKey) => {
    router.replace({ path: '/props', query: val === 'props' ? {} : { tab: val } })
  },
})
</script>

<template>
  <div class="hub-page">
    <div class="hub-intro">
      <h2>道具与合成配方库</h2>
      <p>统一管理消耗品、副本礼盒/BOSS 自选盒、装备合成路线与道具合成配方，修改保存后立即生效。</p>
    </div>

    <el-tabs v-model="activeTab" class="hub-tabs">
      <el-tab-pane label="道具与礼盒定义" name="props" lazy>
        <RulesManageView category="props" embedded />
      </el-tab-pane>
      <el-tab-pane label="装备合成配方" name="recipes" lazy>
        <RulesManageView category="recipes" embedded />
      </el-tab-pane>
      <el-tab-pane label="道具合成配方" name="prop_recipes" lazy>
        <RulesManageView category="prop_recipes" embedded />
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
