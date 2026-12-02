<script setup lang="ts">
// 公式管理视图：支持无代码新建/编辑/删除伤害与系统公式，实时生效。
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import FormulaBlock from '@/components/FormulaBlock.vue'
import FormulaEditDialog from './FormulaEditDialog.vue'
import { fetchFormulas, type FormulaRef } from '@/api/catalog'
import { deleteFormula, showError } from '@/api/edit'
import { useRulesStore } from '@/stores/rules'

withDefaults(defineProps<{ embedded?: boolean }>(), { embedded: false })

const route = useRoute()
const rules = useRulesStore()
const formulas = ref<FormulaRef[]>([])
const loading = ref(true)
const error = ref('')
const text = ref('')
const kind = ref('all')
const editing = ref(false)
const current = ref<FormulaRef | null>(null)

async function load() {
  try {
    formulas.value = await fetchFormulas()
    error.value = ''
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await rules.refresh()
  await load()
  if (route.hash) {
    await nextTick()
    document.querySelector(decodeURIComponent(route.hash))?.scrollIntoView({ block: 'start' })
  }
})
watch(() => rules.revision, load)

const counts = computed(() => ({
  all: formulas.value.length,
  custom: formulas.value.filter((f) => !f.required).length,
  builtin: formulas.value.filter((f) => f.required).length,
}))

const titles = computed(() => Object.fromEntries(formulas.value.map((f) => [f.name, f.title || f.name])))
const shown = computed(() => {
  const t = text.value.trim().toLowerCase()
  return formulas.value.filter((f) => {
    if (kind.value === 'builtin' && !f.required) return false
    if (kind.value === 'custom' && f.required) return false
    if (!t) return true
    return [f.name, f.title, f.description, f.readable, f.expr, ...Object.values(f.variables), ...f.used_by].some((s) =>
      s.toLowerCase().includes(t),
    )
  })
})

function edit(f: FormulaRef | null) {
  current.value = f
  editing.value = true
}

async function remove(f: FormulaRef) {
  try {
    await ElMessageBox.confirm(`确定删除公式「${f.title || f.name}」吗？删除后立即生效。`, '删除公式', {
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await deleteFormula(f.name)
    ElMessage.success('已删除公式并立即生效')
    await rules.changed()
  } catch (e) {
    await showError(e, '无法删除公式')
  }
}

async function onSaved() {
  await rules.changed()
}
</script>

<template>
  <div class="page">
    <div class="bar">
      <el-input v-model="text" placeholder="搜索公式名称、代号、变量、原式或调用方效果" clearable class="search" />
      <el-radio-group v-model="kind" size="default">
        <el-radio-button value="all">全部 ({{ counts.all }})</el-radio-button>
        <el-radio-button value="custom">自定义伤害/装备公式 ({{ counts.custom }})</el-radio-button>
        <el-radio-button value="builtin">战斗系统内置 ({{ counts.builtin }})</el-radio-button>
      </el-radio-group>
      <span class="spacer" />
      <el-tooltip :disabled="rules.canEdit" :content="rules.whyNot" placement="bottom">
        <span>
          <el-button type="primary" :disabled="!rules.canEdit" @click="edit(null)">+ 新建伤害公式</el-button>
        </span>
      </el-tooltip>
    </div>
    <div class="hint">
      新建的自定义公式无需修改任何后端代码，可在任意装备效果（静态加成、持续光环、触发伤害/治疗/护盾）或其他公式中通过
      <code>公式代号(参数1, 参数2)</code> 直接调用；保存后即时通过编译自检并全服生效。
    </div>
    <el-skeleton v-if="loading" :rows="10" animated />
    <el-result v-else-if="error" icon="error" title="读取公式失败" :sub-title="error" />
    <template v-else>
      <el-empty v-if="!shown.length" description="没有符合条件的公式" />
      <FormulaBlock v-for="f in shown" :key="f.name" :formula="f" :titles="titles">
        <template #actions>
          <el-tooltip :disabled="rules.canEdit" :content="rules.whyNot" placement="top">
            <span>
              <el-button size="small" link type="primary" :disabled="!rules.canEdit" @click="edit(f)">
                编辑与试算
              </el-button>
              <el-button
                v-if="!f.required"
                size="small"
                link
                type="danger"
                :disabled="!rules.canEdit"
                @click="remove(f)"
              >
                删除
              </el-button>
            </span>
          </el-tooltip>
        </template>
      </FormulaBlock>
    </template>
    <FormulaEditDialog v-model="editing" :formula="current" :all="formulas" @saved="onSaved" />
  </div>
</template>

<style scoped>
.page {
  max-width: 1180px;
}
.bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 8px;
}
.search {
  width: 320px;
}
.spacer {
  flex: 1;
}
.hint {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 10px;
  line-height: 1.7;
}
code {
  background: var(--el-fill-color-light);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 12px;
}
</style>
