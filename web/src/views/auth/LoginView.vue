<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BackendSettingsDialog from '@/components/BackendSettingsDialog.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const username = ref('')
const password = ref('')
const busy = ref(false)
const settingsOpen = ref(false)
const error = ref(auth.error)

async function submit() {
  if (busy.value) return
  error.value = ''
  if (!username.value.trim() || !password.value) { error.value = '请填写账号和密码'; return }
  busy.value = true
  try {
    await auth.signIn(username.value.trim(), password.value)
    password.value = ''
    const next = typeof route.query.redirect === 'string' ? route.query.redirect : '/dashboard'
    await router.replace(next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login') ? next : '/dashboard')
  } catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}
</script>

<template>
  <main class="login-page">
    <section class="login-card">
      <div class="top-row">
        <div class="brand-mark" aria-hidden="true">A</div>
        <el-button size="small" plain @click="settingsOpen = true">连接设置</el-button>
      </div>
      <p class="eyebrow">AVALON ADMIN</p>
      <h1>登录阿瓦隆管理后台</h1>
      <p class="intro">仅限管理员访问。登录后可管理规则、商城与账号。</p>
      <div class="endpoint-bar" @click="settingsOpen = true">
        <span class="endpoint-label">目标后端：</span>
        <b class="endpoint-val">{{ auth.apiLabel }}</b>
        <span class="endpoint-edit">切换</span>
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon role="alert" />
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="管理员账号">
          <el-input v-model="username" name="username" autocomplete="username" :maxlength="64" autofocus placeholder="输入目标后端的管理员账号" :disabled="busy" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="password" name="password" type="password" autocomplete="current-password" show-password :maxlength="128" placeholder="输入密码" :disabled="busy" />
        </el-form-item>
        <el-button class="login-button" type="primary" native-type="submit" :loading="busy">登录</el-button>
      </el-form>
      <p class="help">首次部署后，可在服务器执行 <code>uv run app.py create-admin 用户名</code> 创建管理员。</p>
    </section>
    <BackendSettingsDialog v-model="settingsOpen" @changed="error = ''; password = ''" />
  </main>
</template>

<style scoped>
.login-page { min-height: 100%; display: grid; place-items: center; padding: 32px 20px; box-sizing: border-box; background: radial-gradient(ellipse at 15% 15%, #e2edff, transparent 55%), #f5f7fb; }
.login-card { width: 100%; max-width: 400px; padding: 34px; background: white; border: 1px solid #e8edf5; border-radius: 16px; box-shadow: 0 16px 60px #243e6a12; }
.top-row { display: flex; align-items: center; justify-content: space-between; }
.brand-mark { display: grid; place-items: center; width: 46px; height: 46px; background: #245cc6; color: white; border-radius: 12px; font-size: 26px; font-weight: 700; }
.eyebrow { margin: 20px 0 8px; color: #66758d; letter-spacing: 3px; font-size: 12px; }
h1 { font-size: 24px; margin: 0 0 10px; color: #1f2d44; }
.intro, .help { color: #6b7689; font-size: 13px; line-height: 1.7; }
.intro { margin-bottom: 14px; }
.endpoint-bar { display: flex; align-items: center; gap: 6px; padding: 8px 12px; margin-bottom: 18px; background: #f4f7fc; border: 1px solid #dce5f4; border-radius: 8px; font-size: 12px; color: #3d4d66; cursor: pointer; transition: border-color 0.15s; }
.endpoint-bar:hover { border-color: #409eff; }
.endpoint-val { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #1f2d44; }
.endpoint-edit { color: #245cc6; font-weight: 500; flex-shrink: 0; }
.el-alert { margin-bottom: 18px; }
.login-button { width: 100%; margin-top: 8px; height: 40px; }
.help { margin: 20px 0 0; font-size: 12px; }
code { background: #eef2f9; padding: 1px 5px; border-radius: 4px; font-size: 11px; }
@media (max-width: 480px) { .login-card { padding: 24px; width: auto; } }
</style>
