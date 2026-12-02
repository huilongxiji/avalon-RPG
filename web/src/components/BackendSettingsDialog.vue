<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getApiBase, probeBackend, validateApiBase } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useRulesStore } from '@/stores/rules'
import { useSystemStore } from '@/stores/system'

const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ changed: [url: string] }>()

const router = useRouter()
const auth = useAuthStore()
const rules = useRulesStore()
const system = useSystemStore()

const address = ref('')
const testing = ref(false)
const status = ref<{ ok: boolean; text: string } | null>(null)
const isDev = import.meta.env.DEV
const pageOrigin = typeof window !== 'undefined' ? window.location.origin : ''

const previewLabel = computed(() => {
  const trimmed = address.value.trim()
  return trimmed ? trimmed : '默认后端（同源 / 本地代理配置）'
})

watch(open, (v) => {
  if (!v) return
  address.value = getApiBase()
  status.value = null
})

async function onTest() {
  status.value = null
  try {
    validateApiBase(address.value)
  } catch (e) {
    status.value = { ok: false, text: (e as Error).message }
    return
  }
  testing.value = true
  try {
    const res = await probeBackend(address.value)
    address.value = res.normalized
    status.value = { ok: res.ok, text: res.message }
  } finally {
    testing.value = false
  }
}

function useDefault() {
  address.value = ''
  status.value = null
}

async function onSave() {
  let normalized = ''
  try {
    normalized = validateApiBase(address.value)
  } catch (e) {
    status.value = { ok: false, text: (e as Error).message }
    return
  }
  const previous = getApiBase()
  auth.switchBackend(normalized)
  rules.$reset()
  system.health = null
  system.services = []
  system.error = ''
  open.value = false
  emit('changed', normalized)
  if (previous !== normalized) {
    ElMessage.success(normalized ? `已切换后端至 ${normalized}，请使用该服务器账号登录` : '已恢复连接默认后端')
    await router.replace('/login')
  } else {
    ElMessage.success('后端连接设置已保存')
  }
}
</script>

<template>
  <el-dialog v-model="open" title="后端服务器连接设置" width="min(540px, 94vw)" append-to-body>
    <p class="desc">
      可连接任意远程服务器上运行的阿瓦隆 FastAPI 后端（需开启 <code>AVALON_API_HOST=0.0.0.0</code>），直接管理该服务器的装备、副本、怪物、BOSS 及全局规则。
    </p>
    <el-form label-position="top" @submit.prevent="onSave">
      <el-form-item label="后端 API 地址（留空则使用默认同源/本地代理后端）">
        <el-input
          v-model="address"
          clearable
          placeholder="例如：http://47.100.xx.xx:7900 或 https://api.example.com"
          :disabled="testing"
        />
      </el-form-item>
    </el-form>
    <div class="hint">
      <div>当前选择：<b>{{ previewLabel }}</b></div>
      <div v-if="isDev">当前为本地开发模式：请求将通过本地开发代理安全转发至目标远程服务器，无需额外配置跨域。</div>
      <div v-else>当前为静态部署模式：若连接非同源的异地后端，请在目标后端的 <code>servers/.env</code> 中配置 <code>AVALON_CORS_ORIGINS={{ pageOrigin }}</code>。</div>
    </div>
    <el-alert
      v-if="status"
      :title="status.text"
      :type="status.ok ? 'success' : 'error'"
      show-icon
      :closable="false"
      class="status-alert"
    />
    <template #footer>
      <div class="footer-bar">
        <el-button text :disabled="testing || !address" @click="useDefault">恢复默认后端</el-button>
        <div class="actions">
          <el-button :loading="testing" @click="onTest">测试连接</el-button>
          <el-button :disabled="testing" @click="open = false">取消</el-button>
          <el-button type="primary" :disabled="testing" @click="onSave">保存并切换</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.desc { margin: 0 0 16px; font-size: 13px; line-height: 1.7; color: var(--el-text-color-regular); }
.hint { font-size: 12px; line-height: 1.7; color: var(--el-text-color-secondary); background: var(--el-fill-color-light); padding: 10px 12px; border-radius: 6px; }
.status-alert { margin-top: 12px; }
.footer-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.actions { display: flex; gap: 8px; }
code { background: var(--el-fill-color); padding: 1px 5px; border-radius: 4px; font-size: 12px; }
</style>
