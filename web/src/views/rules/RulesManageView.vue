<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRulesStore } from '@/stores/rules'
import { showError } from '@/api/edit'
import {
  deleteRecord,
  fetchRecords,
  HELP,
  TITLES,
  type Category,
  type RuleRecord,
  type RuleRecords,
} from '@/api/rulesManage'
import RuleDialog from './RuleDialog.vue'

const props = withDefaults(defineProps<{ category: Category; embedded?: boolean }>(), {
  embedded: false,
})
const rules = useRulesStore()
const result = ref<RuleRecords | null>(null)
const loading = ref(false)
const error = ref('')
const query = ref('')
const kindFilter = ref('all')
const page = ref(1)
const open = ref(false)
const selected = ref<RuleRecord | null>(null)
const copying = ref(false)
const dirty = ref(false)
const deleting = ref('')
let requestId = 0

const KIND_LABELS: Record<string, string> = { normal: '普通', elite: '精英', boss: 'BOSS', hidden: '隐秘' }
const KIND_TAGS: Record<string, 'info' | 'primary' | 'danger' | 'warning'> = {
  normal: 'info',
  elite: 'primary',
  boss: 'danger',
  hidden: 'warning',
}

const kindCounts = computed(() => {
  const counts: Record<string, number> = { all: 0, normal: 0, elite: 0, boss: 0, hidden: 0 }
  if (props.category !== 'monsters') return counts
  for (const r of result.value?.records ?? []) {
    counts.all = (counts.all ?? 0) + 1
    const k = String(r.data.kind ?? 'normal')
    counts[k] = (counts[k] ?? 0) + 1
  }
  return counts
})

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return (result.value?.records ?? []).filter((r) => {
    if (props.category === 'monsters' && kindFilter.value !== 'all' && r.data.kind !== kindFilter.value) {
      return false
    }
    return !q || `${r.key} ${r.name} ${r.summary}`.toLowerCase().includes(q)
  })
})
const rows = computed(() => filtered.value.slice((page.value - 1) * 20, page.value * 20))
const canEdit = computed(() => rules.canEdit)

async function load() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  try {
    const value = await fetchRecords(props.category)
    if (id === requestId) {
      result.value = value
      page.value = Math.min(page.value, Math.max(1, Math.ceil(filtered.value.length / 20)))
    }
  } catch (e) {
    if (id === requestId) {
      result.value = null
      error.value = (e as Error).message
    }
  } finally {
    if (id === requestId) loading.value = false
  }
}

function edit(row: RuleRecord | null, copy = false) {
  selected.value = row
  copying.value = copy
  open.value = true
}

async function saved() {
  await rules.changed()
  await load()
}

async function remove(row: RuleRecord) {
  try {
    await ElMessageBox.confirm(`确定删除「${row.name}」吗？删除后立即生效。`, '删除规则', {
      type: 'warning',
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  deleting.value = row.key
  try {
    await deleteRecord(props.category, row, result.value?.version_id ?? 0)
    ElMessage.success('已删除并生效')
    await saved()
  } catch (e) {
    await showError(e, '删除没有成功')
  } finally {
    deleting.value = ''
  }
}

async function beforeLeave() {
  if (open.value && dirty.value) {
    try {
      await ElMessageBox.confirm('编辑内容尚未保存，离开会放弃这些修改。', '离开此页', {
        confirmButtonText: '放弃并离开',
        cancelButtonText: '继续编辑',
        type: 'warning',
      })
    } catch {
      return false
    }
  }
  open.value = false
}

onBeforeRouteLeave(beforeLeave)
onBeforeRouteUpdate(beforeLeave)
watch(
  () => props.category,
  () => {
    query.value = ''
    kindFilter.value = 'all'
    result.value = null
  },
)
watch([query, kindFilter], () => {
  page.value = 1
})
watch(
  () => [props.category, rules.revision],
  () => {
    page.value = 1
    void load()
  },
)
onMounted(async () => {
  await rules.refresh()
  await load()
})
</script>

<template>
  <section>
    <div class="heading" :class="{ embedded }">
      <div>
        <h2 v-if="!embedded">{{ category === 'monsters' ? '怪物与 BOSS 管理' : `${TITLES[category]}管理` }}</h2>
        <p>{{ HELP[category] }}</p>
      </div>
      <el-tooltip :disabled="canEdit" :content="rules.whyNot">
        <span>
          <el-button
            v-if="category !== 'drops'"
            type="primary"
            :disabled="!canEdit || loading"
            @click="edit(null)"
          >
            + 新建{{ TITLES[category] }}
          </el-button>
        </span>
      </el-tooltip>
    </div>
    <div class="toolbar">
      <el-input v-model="query" clearable placeholder="搜索编号、名称或内容说明" class="search" />
      <el-radio-group v-if="category === 'monsters'" v-model="kindFilter" size="default">
        <el-radio-button value="all">全部 ({{ kindCounts.all }})</el-radio-button>
        <el-radio-button value="boss">BOSS ({{ kindCounts.boss }})</el-radio-button>
        <el-radio-button value="hidden">隐秘 ({{ kindCounts.hidden }})</el-radio-button>
        <el-radio-button value="elite">精英 ({{ kindCounts.elite }})</el-radio-button>
        <el-radio-button value="normal">普通 ({{ kindCounts.normal }})</el-radio-button>
      </el-radio-group>
      <el-button :loading="loading" @click="load">刷新</el-button>
      <span class="muted">共 {{ filtered.length }} 条 · 生效版本 v{{ result?.version_id ?? '—' }}</span>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-table v-loading="loading" :data="rows" row-key="key" empty-text="没有符合条件的规则" stripe>
      <el-table-column prop="key" label="编号 / 代号" min-width="140" show-overflow-tooltip />
      <el-table-column prop="name" label="名称" min-width="170" show-overflow-tooltip />
      <el-table-column v-if="category === 'monsters'" label="种类 / 等级" width="140">
        <template #default="{ row }">
          <el-tag size="small" :type="KIND_TAGS[String(row.data.kind)] ?? 'info'">
            {{ KIND_LABELS[String(row.data.kind)] ?? row.data.kind }}
          </el-tag>
          <span class="lv-text">Lv.{{ row.data.level }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="summary" label="内容摘要" min-width="280" show-overflow-tooltip />
      <el-table-column label="被引用" width="95">
        <template #default="{ row }">
          <el-popover v-if="row.references.length" placement="left" trigger="hover" :width="320">
            <template #reference>
              <el-tag type="info" size="small">{{ row.references.length }} 处</el-tag>
            </template>
            <div v-for="refItem in row.references" :key="refItem">{{ refItem }}</div>
          </el-popover>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="210" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="edit(row)">{{ canEdit ? '编辑' : '查看' }}</el-button>
          <template v-if="canEdit && category !== 'drops'">
            <el-button link type="primary" @click="edit(row, true)">克隆</el-button>
            <el-tooltip
              :disabled="!row.protected_reason && !row.references.length"
              :content="row.protected_reason || ('请先解除引用。' + row.references.join('、'))"
            >
              <span>
                <el-button
                  link
                  type="danger"
                  :loading="deleting === row.key"
                  :disabled="!!row.protected_reason || !!row.references.length || !!deleting"
                  @click="remove(row)"
                >
                  删除
                </el-button>
              </span>
            </el-tooltip>
          </template>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination
      v-model:current-page="page"
      class="pagination"
      :total="filtered.length"
      :page-size="20"
      layout="total, prev, pager, next"
    />
    <RuleDialog
      v-model="open"
      :category="category"
      :record="selected"
      :copy="copying"
      :readonly="!canEdit"
      :version-id="result?.version_id ?? 0"
      @saved="saved"
      @dirty="dirty = $event"
    />
  </section>
</template>

<style scoped>
.heading { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin: 12px 0 18px; }
.heading.embedded { margin: 4px 0 14px; }
h2 { margin: 0 0 6px; font-size: 20px; }
p, .muted { color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.7; margin: 0; }
.toolbar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 14px; }
.search { max-width: 300px; }
.lv-text { margin-left: 8px; font-size: 13px; color: var(--el-text-color-regular); }
.pagination { justify-content: flex-end; margin-top: 16px; }
.el-alert { margin-bottom: 14px; }
</style>
