<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { createGem, deleteGem, fetchGems, grantGem, updateGem, type SponsorGem } from '@/api/sponsorGems'

const gems = ref<SponsorGem[]>([])
const labels = ref<Record<string, string>>({})
const loading = ref(false)
const error = ref('')
const keyword = ref('')

// 创建 / 修改共用一个对话框：editing 为空表示创建
const editOpen = ref(false)
const editing = ref<SponsorGem | null>(null)
const form = reactive<{ name: string; features: string[] }>({ name: '', features: [] })
const grantOpen = ref(false)
const granting = ref<SponsorGem | null>(null)
const target = ref('')
const saving = ref(false)
const dialogError = ref('')

const shown = computed(() => {
  const q = keyword.value.trim()
  return q ? gems.value.filter((g) => g.name.includes(q) || g.owner_name.includes(q) || (g.owner ?? '').includes(q)) : gems.value
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchGems()
    gems.value = data.gems
    labels.value = data.features
  } catch (e) { error.value = (e as Error).message }
  finally { loading.value = false }
}
function openCreate() {
  editing.value = null
  form.name = ''; form.features = []
  dialogError.value = ''; editOpen.value = true
}
function openEdit(gem: SponsorGem) {
  editing.value = gem
  form.name = gem.name; form.features = [...gem.features]
  dialogError.value = ''; editOpen.value = true
}
async function save() {
  if (saving.value) return
  if (!form.name.trim() || !form.features.length) { dialogError.value = '请填写宝石名并至少选择一项功能'; return }
  saving.value = true
  dialogError.value = ''
  try {
    if (editing.value) await updateGem(editing.value.name, form.features)
    else await createGem(form.name.trim(), form.features)
    ElMessage.success(editing.value ? '已修改，穿着的玩家立即生效' : '已创建，可以发放给玩家了')
    editOpen.value = false
    await load()
  } catch (e) { dialogError.value = (e as Error).message }
  finally { saving.value = false }
}
function openGrant(gem: SponsorGem) {
  granting.value = gem
  target.value = gem.owner ?? ''
  dialogError.value = ''; grantOpen.value = true
}
async function grant() {
  if (!granting.value || saving.value) return
  if (!target.value.trim()) { dialogError.value = '请填写玩家 openid 或 QQ 号'; return }
  saving.value = true
  dialogError.value = ''
  try {
    const result = await grantGem(granting.value.name, target.value.trim())
    ElMessage.success(`「${result.name}」已放入 ${result.owner_name || result.owner} 的背包`)
    grantOpen.value = false
    await load()
  } catch (e) { dialogError.value = (e as Error).message }
  finally { saving.value = false }
}
async function remove(gem: SponsorGem) {
  try {
    await ElMessageBox.confirm(
      `删除后会从所有玩家的背包和宝石栏里拿走「${gem.name}」（现有 ${gem.held} 处），并从装备规则中删除，不能恢复。`,
      '删除定制宝石', { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' })
  } catch { return }
  try {
    const result = await deleteGem(gem.name)
    ElMessage.success(result.text.replace(/\*\*/g, ''))
    await load()
  } catch (e) { ElMessage.error((e as Error).message) }
}
onMounted(load)
</script>

<template>
  <section class="gems-page">
    <div class="heading">
      <div>
        <h2>定制宝石管理</h2>
        <p>创建定制宝石后再发放到玩家背包；宝石专属第一位收到的玩家，穿上后生效、不能上架。功能数值在「赞助卡与定制宝石」里设置。</p>
      </div>
      <el-tag type="info">共 {{ gems.length }} 颗</el-tag>
    </div>
    <div class="toolbar">
      <el-input v-model="keyword" placeholder="搜索宝石名或玩家" clearable style="max-width: 260px" />
      <el-button :disabled="loading" @click="load">刷新</el-button>
      <el-button type="primary" @click="openCreate">创建定制宝石</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon role="alert" />
    <el-table v-loading="loading" :data="shown" row-key="name" empty-text="还没有定制宝石">
      <el-table-column label="宝石" min-width="140"><template #default="{ row }"><b>{{ row.name }}</b></template></el-table-column>
      <el-table-column label="功能" min-width="280">
        <template #default="{ row }">
          <el-tooltip placement="top" :disabled="!row.descriptions.length">
            <template #content><div v-for="line in row.descriptions" :key="line">{{ line }}</div></template>
            <div class="tags"><el-tag v-for="label in row.labels" :key="label" size="small">{{ label }}</el-tag></div>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="归属玩家" min-width="160">
        <template #default="{ row }"><span v-if="row.owner">{{ row.owner_name || row.owner }}</span><span v-else class="muted">未发放</span></template>
      </el-table-column>
      <el-table-column label="持有" width="80"><template #default="{ row }">{{ row.held }}</template></el-table-column>
      <el-table-column label="操作" width="190" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openGrant(row)">发放</el-button>
          <el-button link type="primary" @click="openEdit(row)">修改</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="editOpen" :title="editing ? `修改定制宝石 · ${editing.name}` : '创建定制宝石'" width="min(520px, 94vw)"
               :close-on-click-modal="false" :show-close="!saving" destroy-on-close>
      <el-alert v-if="dialogError" :title="dialogError" type="error" :closable="false" show-icon />
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item label="宝石名">
          <el-input v-model="form.name" :disabled="!!editing || saving" :maxlength="128" placeholder="不能和已有装备重名" />
          <span v-if="editing" class="muted">改名请到「装备与效果工坊」修改装备名称。</span>
        </el-form-item>
        <el-form-item label="功能（至少一项）">
          <el-checkbox-group v-model="form.features" :disabled="saving">
            <el-checkbox v-for="(label, key) in labels" :key="key" :value="key">{{ label }}</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <div class="actions"><el-button :disabled="saving" @click="editOpen = false">取消</el-button><el-button type="primary" native-type="submit" :loading="saving">保存</el-button></div>
      </el-form>
    </el-dialog>

    <el-dialog v-model="grantOpen" :title="`发放定制宝石 · ${granting?.name ?? ''}`" width="min(460px, 94vw)"
               :close-on-click-modal="false" :show-close="!saving" destroy-on-close>
      <el-alert v-if="dialogError" :title="dialogError" type="error" :closable="false" show-icon />
      <el-form label-position="top" @submit.prevent="grant">
        <el-form-item label="玩家">
          <el-input v-model="target" :disabled="saving" :maxlength="64" placeholder="openid 或登记过的 QQ 号" />
          <span class="muted">放进背包 1 颗。{{ granting?.owner ? '已归属这位玩家，只能补发给他本人。' : '发放后这颗宝石专属这位玩家。' }}</span>
        </el-form-item>
        <div class="actions"><el-button :disabled="saving" @click="grantOpen = false">取消</el-button><el-button type="primary" native-type="submit" :loading="saving">发放</el-button></div>
      </el-form>
    </el-dialog>
  </section>
</template>

<style scoped>
.gems-page { max-width: 1280px; margin: auto; }
.heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 20px; }
h2 { margin: 0 0 8px; font-size: 22px; }
.heading p, .muted { color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.7; }
.heading p { margin: 0; }
.toolbar { display: flex; gap: 10px; margin-bottom: 16px; flex-wrap: wrap; }
.tags { display: flex; flex-wrap: wrap; gap: 6px; }
.actions { display: flex; justify-content: flex-end; margin-top: 20px; }
.el-alert { margin-bottom: 16px; }
</style>
