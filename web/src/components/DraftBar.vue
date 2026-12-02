<script setup lang="ts">
// 已全面升级为无草稿独立即时生效模式；保留空组件以兼容任意旧引用，版本自检与快照备份已收口至全局顶栏。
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
