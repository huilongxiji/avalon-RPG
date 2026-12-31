<script setup lang="ts">
defineProps<{ activeMenu: string }>()
const emit = defineEmits<{ select: [] }>()
</script>

<template>
  <el-menu class="navigation-menu" router :default-active="activeMenu" @select="emit('select')">
    <div class="nav-group-label">概览监控</div>
    <el-menu-item index="/dashboard">运行概览</el-menu-item>

    <div class="nav-group-label">核心内容工作台</div>
    <el-menu-item index="/items">装备与效果工坊</el-menu-item>
    <el-menu-item index="/dungeons">副本与怪物编排</el-menu-item>
    <el-menu-item index="/shop">商城管理</el-menu-item>

    <div class="nav-group-label">规则积木库</div>
    <el-menu-item index="/formulas">公式与机制库</el-menu-item>
    <el-menu-item index="/props">道具与合成配方</el-menu-item>

    <div class="nav-group-label">赞助权益</div>
    <el-menu-item index="/sponsor">赞助卡与定制宝石</el-menu-item>
    <el-menu-item index="/sponsor/gems">定制宝石管理</el-menu-item>

    <div class="nav-group-label">全局设置与权限</div>
    <el-menu-item index="/settings">全局规则与世界 BOSS</el-menu-item>
    <el-menu-item index="/users">账号管理</el-menu-item>
  </el-menu>
</template>

<style scoped>
.navigation-menu {
  border-right: 0;
  padding-bottom: 16px;
}
.nav-group-label {
  padding: 14px 20px 4px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.5px;
  color: var(--el-text-color-secondary);
  user-select: none;
}
.navigation-menu :deep(.el-menu-item) {
  height: 42px;
  line-height: 42px;
  margin: 2px 8px;
  border-radius: 6px;
}
.navigation-menu :deep(.el-menu-item.is-active) {
  background: var(--el-color-primary-light-9);
  font-weight: 600;
}
</style>
