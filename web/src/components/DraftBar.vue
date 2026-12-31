<script setup lang="ts">
// 兼容旧页面，按需加载当前规则状态。规则自检入口位于全局顶栏。
import { onMounted } from 'vue'
import { useRulesStore } from '@/stores/rules'

const rules = useRulesStore()
onMounted(() => {
  if (!rules.state) void rules.refresh()
})
</script>

<template>
  <span style="display: none" />
</template>
