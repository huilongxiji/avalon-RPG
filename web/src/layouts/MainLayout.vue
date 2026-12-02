<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useSystemStore } from '@/stores/system'
import { useAuthStore } from '@/stores/auth'
import { useRulesStore } from '@/stores/rules'
import { ROLE_LABELS } from '@/api/accounts'
import {
  createSnapshot,
  fetchVersions,
  rollbackTo,
  showError,
  showProblems,
  STATUS_LABELS,
  validateRules,
  type VersionInfo,
} from '@/api/edit'
import BackendSettingsDialog from '@/components/BackendSettingsDialog.vue'
import PasswordDialog from '@/components/PasswordDialog.vue'
import NavigationMenu from './NavigationMenu.vue'

const route = useRoute()
const system = useSystemStore()
const auth = useAuthStore()
const rules = useRulesStore()
const passwordOpen = ref(false)
const backendOpen = ref(false)
const versionsOpen = ref(false)
const versions = ref<VersionInfo[]>([])
const snapshotNote = ref('')
const busyAction = ref('')
const loggingOut = ref(false)
const mobileMenuOpen = ref(false)
let mobileQuery: MediaQueryList | undefined

async function signOut() {
  loggingOut.value = true
  try {
    await auth.signOut()
  } catch (e) {
    await showError(e, '退出失败')
  } finally {
    loggingOut.value = false
  }
}

function accountAction(command: string) {
  if (command === 'backend') backendOpen.value = true
  if (command === 'validate') void runValidate()
  if (command === 'versions') void openVersions()
  if (command === 'password') passwordOpen.value = true
  if (command === 'logout') void signOut()
}

function closeDesktopDrawer() {
  if (!mobileQuery?.matches) mobileMenuOpen.value = false
}

const title = computed(() => (route.meta.title as string) ?? '')
const activeMenu = computed(() => {
  const p = route.path
  if (p.startsWith('/items')) return '/items'
  if (p.startsWith('/dungeons') || p.startsWith('/monsters') || p.startsWith('/drops')) return '/dungeons'
  if (p.startsWith('/formulas') || p.startsWith('/effects') || p.startsWith('/stacks') || p.startsWith('/sets')) return '/formulas'
  if (p.startsWith('/props') || p.startsWith('/recipes') || p.startsWith('/prop-recipes')) return '/props'
  return p
})
const rulesVersion = computed(() => rules.activeVersionId ?? system.health?.rules_version)

async function runValidate() {
  busyAction.value = 'validate'
  try {
    const r = await validateRules()
    if (r.ok) {
      ElMessage.success(`全服规则自检通过：引擎编译正常，自动模拟了 ${r.battles} 场战斗，0 异常`)
    } else {
      await showProblems('规则自检发现问题', `共发现 ${r.problems.length} 项异常：`, r.problems)
    }
  } catch (e) {
    await showError(e, '规则自检失败')
  } finally {
    busyAction.value = ''
  }
}

async function openVersions() {
  busyAction.value = 'versions'
  try {
    versions.value = await fetchVersions()
    versionsOpen.value = true
  } catch (e) {
    await showError(e, '读取版本记录失败')
  } finally {
    busyAction.value = ''
  }
}

async function onCreateSnapshot() {
  busyAction.value = 'snapshot'
  try {
    const snap = await createSnapshot(snapshotNote.value.trim() || '手动备份快照')
    snapshotNote.value = ''
    versions.value = await fetchVersions()
    ElMessage.success(`已保存规则备份快照 #${snap.id}`)
  } catch (e) {
    await showError(e, '创建快照失败')
  } finally {
    busyAction.value = ''
  }
}

async function onRollback(v: VersionInfo) {
  try {
    await ElMessageBox.confirm(
      h('div', [
        h('p', `确定将当前生效规则恢复为历史快照 #${v.id} 吗？`),
        h('p', '目标快照中不存在的装备将从玩家背包和市场挂单中清理，请确认无误后执行。'),
      ]),
      '恢复历史快照',
      { confirmButtonText: '确认恢复', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  busyAction.value = 'rollback'
  try {
    const active = await rollbackTo(v.id)
    versions.value = await fetchVersions()
    await rules.changed()
    ElMessage.success(`已恢复到快照 #${active.id} 并立即生效`)
  } catch (e) {
    await showError(e, '恢复快照失败')
  } finally {
    busyAction.value = ''
  }
}

const formatTime = (t: string | null) => (t ? new Date(t).toLocaleString('zh-CN') : '—')

watch(() => route.fullPath, () => {
  mobileMenuOpen.value = false
})
onMounted(() => {
  auth.syncEndpoint()
  void system.refresh()
  void rules.refresh()
  mobileQuery = window.matchMedia('(max-width: 640px)')
  mobileQuery.addEventListener('change', closeDesktopDrawer)
})
onBeforeUnmount(() => mobileQuery?.removeEventListener('change', closeDesktopDrawer))
</script>

<template>
  <el-container class="layout">
    <el-aside width="220px" class="aside">
      <div class="logo">
        <span class="logo-title">阿瓦隆规则工作台</span>
        <span class="logo-sub">实时规则与数值中心</span>
      </div>
      <NavigationMenu :active-menu="activeMenu" :can-manage-users="auth.canManageUsers" />
    </el-aside>
    <el-container class="content">
      <el-header class="header">
        <div class="heading">
          <el-button
            class="mobile-menu-button"
            size="small"
            aria-label="打开导航菜单"
            aria-controls="mobile-navigation"
            :aria-expanded="mobileMenuOpen"
            @click="mobileMenuOpen = true"
          >
            菜单
          </el-button>
          <span class="title">{{ title }}</span>
        </div>
        <div class="meta">
          <el-tooltip content="点击切换连接的远程或本地后端服务器" placement="bottom">
            <el-tag
              class="rule-tag clickable"
              :type="auth.apiBase ? 'primary' : 'info'"
              effect="plain"
              @click="backendOpen = true"
            >
              后端：{{ auth.apiLabel }}
            </el-tag>
          </el-tooltip>
          <el-tag v-if="system.error" class="rule-tag" type="danger">{{ system.error }}</el-tag>
          <el-tooltip v-else content="所有单项保存后自动编译校验并即时生效，点击可查看/备份历史快照" placement="bottom">
            <el-tag class="rule-tag clickable" type="success" effect="plain" @click="openVersions">
              实时生效 · v{{ rulesVersion ?? '—' }}
            </el-tag>
          </el-tooltip>
          <div class="desktop-actions">
            <el-button
              v-if="rules.editable"
              size="small"
              plain
              :loading="busyAction === 'validate'"
              @click="runValidate"
            >
              规则自检
            </el-button>
            <el-button size="small" plain :loading="busyAction === 'versions'" @click="openVersions">
              快照备份
            </el-button>
            <el-divider direction="vertical" />
            <span v-if="auth.user" class="desktop-account">
              {{ auth.user.username }} · {{ ROLE_LABELS[auth.user.role] }}
            </span>
            <el-button text size="small" @click="backendOpen = true">切换后端</el-button>
            <el-button text size="small" @click="passwordOpen = true">改密</el-button>
            <el-button text size="small" :loading="loggingOut" @click="signOut">退出</el-button>
          </div>
          <el-dropdown class="mobile-account" trigger="click" placement="bottom-end" @command="accountAction">
            <el-button size="small" :loading="loggingOut" aria-label="账户操作">
              <span class="account-name">{{ auth.user?.username ?? '账户' }}</span>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-if="auth.user" disabled>{{ ROLE_LABELS[auth.user.role] }}</el-dropdown-item>
                <el-dropdown-item v-if="rules.editable" command="validate">运行规则自检</el-dropdown-item>
                <el-dropdown-item command="versions">快照备份与恢复</el-dropdown-item>
                <el-dropdown-item command="backend">切换后端服务器</el-dropdown-item>
                <el-dropdown-item command="password">修改密码</el-dropdown-item>
                <el-dropdown-item command="logout" :disabled="loggingOut">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>

  <el-drawer
    id="mobile-navigation"
    v-model="mobileMenuOpen"
    class="mobile-navigation"
    title="阿瓦隆规则工作台"
    direction="ltr"
    size="min(280px, 86vw)"
    append-to-body
  >
    <NavigationMenu :active-menu="activeMenu" :can-manage-users="auth.canManageUsers" @select="mobileMenuOpen = false" />
  </el-drawer>

  <el-dialog v-model="versionsOpen" title="规则快照备份与历史恢复" width="760px">
    <div v-if="rules.editable" class="snapshot-bar">
      <el-input
        v-model="snapshotNote"
        placeholder="在大规模改版前保存一份快照备注，例如：S2 新副本上线前备份"
        clearable
      />
      <el-button type="primary" :loading="busyAction === 'snapshot'" @click="onCreateSnapshot">
        + 创建当前规则快照
      </el-button>
    </div>
    <el-table :data="versions" size="small" max-height="55vh" stripe>
      <el-table-column prop="id" label="版本" width="70" />
      <el-table-column label="状态" width="95">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'">
            {{ STATUS_LABELS[row.status as VersionInfo['status']] ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="created_by" label="操作人" width="120" />
      <el-table-column label="时间" width="170">
        <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column prop="note" label="备注说明" min-width="180" show-overflow-tooltip />
      <el-table-column v-if="rules.publishable" label="操作" width="95" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="row.status === 'archived'"
            size="small"
            link
            type="primary"
            :loading="busyAction === 'rollback'"
            @click="onRollback(row)"
          >
            恢复此快照
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </el-dialog>

  <PasswordDialog v-model="passwordOpen" />
  <BackendSettingsDialog v-model="backendOpen" />
</template>

<style scoped>
.layout { height: 100%; }
.aside { border-right: 1px solid var(--el-border-color); background: var(--el-bg-color); }
.content { min-width: 0; }
.logo { padding: 16px 20px 10px; display: flex; flex-direction: column; gap: 2px; border-bottom: 1px solid var(--el-border-color-lighter); }
.logo-title { font-weight: 700; font-size: 16px; color: var(--el-text-color-primary); }
.logo-sub { font-size: 11px; color: var(--el-text-color-secondary); }
.header { display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid var(--el-border-color); min-height: 58px; height: auto; padding-block: 8px; gap: 12px; }
.heading { display: flex; align-items: center; gap: 12px; min-width: 0; }
.title { font-size: 18px; font-weight: 600; }
.meta { display: flex; align-items: center; gap: 8px; font-size: 13px; flex-wrap: wrap; min-width: 0; }
.desktop-actions { display: flex; align-items: center; gap: 4px; }
.desktop-account { font-size: 13px; color: var(--el-text-color-regular); margin-right: 4px; }
.rule-tag { max-width: 100%; height: auto; min-height: 24px; white-space: normal; line-height: 1.5; padding-block: 2px; }
.clickable { cursor: pointer; }
.snapshot-bar { display: flex; gap: 10px; margin-bottom: 14px; }
.mobile-menu-button, .mobile-account { display: none; }
.mobile-navigation :deep(.el-drawer__body) { padding: 0; }
@media (min-width: 641px) and (max-width: 760px) {
  .aside { width: 175px !important; }
  .header { align-items: flex-start; flex-direction: column; }
}
@media (max-width: 640px) {
  .aside { display: none; }
  .header { padding: 10px 12px; align-items: stretch; flex-direction: column; gap: 8px; }
  .heading { gap: 10px; }
  .title { font-size: 17px; }
  .mobile-menu-button { display: inline-flex; }
  .desktop-account, .desktop-actions { display: none; }
  .meta { flex-wrap: wrap; justify-content: space-between; gap: 8px; }
  .rule-tag { min-width: 0; }
  .mobile-account { display: inline-flex; flex-shrink: 0; }
  .account-name { display: block; max-width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .main { padding: 16px 12px; }
}
</style>
