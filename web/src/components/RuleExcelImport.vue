<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { request, requestWithHeaders, RequestError } from '@/api/client'

const props = defineProps<{
  category: 'items' | 'monsters'
  size?: 'small' | 'default'
  disabled?: boolean
}>()
const emit = defineEmits<{ saved: [] }>()
interface Result {
  applied: boolean
  records: { row: number; key: string | number | null; name: string; kind: string; value: number }[]
}

const mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
const url = computed(() => '/api/v1/rules/excel/' + props.category)
const equipment = computed(() => props.category === 'items')
const label = computed(() => equipment.value ? '装备' : '怪物')
const visible = ref(false)
const input = ref<HTMLInputElement>()
const selected = ref<File>()
const preview = ref<Result>()
const problems = ref<string[]>([])
const working = ref<'download' | 'check' | 'save' | ''>('')

function reset() {
  preview.value = undefined
  selected.value = undefined
  problems.value = []
  if (input.value) input.value.value = ''
}

function problem(e: unknown) {
  problems.value = e instanceof RequestError ? [e.message, ...e.problems] : [(e as Error).message]
}

async function download() {
  working.value = 'download'
  problems.value = []
  try {
    const { data } = await requestWithHeaders<Blob>(url.value + '/template', {}, mime)
    const anchor = document.createElement('a')
    anchor.href = URL.createObjectURL(data)
    anchor.download = label.value + '导入模板.xlsx'
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
  } catch (e) {
    problem(e)
  } finally {
    working.value = ''
  }
}

function choose() {
  const file = input.value?.files?.[0]
  if (!file) return
  reset()
  if (!/\.xlsx$/i.test(file.name) || !file.size || file.size > 2 * 1024 * 1024) {
    problems.value = ['请选择不超过 2 MiB 的非空 .xlsx 文件。']
    return
  }
  selected.value = file
  void submit(false)
}

async function submit(apply: boolean) {
  if (!selected.value || working.value || (apply && !preview.value)) return
  working.value = apply ? 'save' : 'check'
  problems.value = []
  try {
    const result = await request<Result>(url.value + '?apply=' + apply, {
      method: 'POST', headers: { 'Content-Type': mime }, body: selected.value,
    })
    if (result.applied) {
      ElMessage.success('已新增 ' + result.records.length + ' 条' + label.value + '规则')
      visible.value = false
      emit('saved')
    } else {
      preview.value = result
    }
  } catch (e) {
    preview.value = undefined
    problem(e)
  } finally {
    working.value = ''
  }
}
</script>

<template>
  <el-button :size="size" :disabled="disabled" plain @click="visible = true">导入 Excel</el-button>
  <el-dialog v-model="visible" :title="'批量新增' + label" width="min(740px, 94vw)"
    append-to-body destroy-on-close :close-on-click-modal="false" :close-on-press-escape="!working"
    :show-close="!working" @closed="reset">
    <p class="guide">请填写模板第一张表，示例在第二张表。每次最多 500 条，仅新增，遇到重名、重复编号或错误引用会整批取消。</p>
    <p class="hint">{{ equipment ? '必填名称、部位。编号留空可自动分配。' : '必填代号、名称、生命。导入后可到副本管理配置遇怪。' }}</p>
    <div class="file-actions">
      <input ref="input" type="file" accept=".xlsx" hidden @change="choose" />
      <el-button :disabled="!!working" :loading="working === 'download'" @click="download">下载模板</el-button>
      <el-button type="primary" plain :disabled="!!working" :loading="working === 'check'" @click="input?.click()">
        {{ selected ? '重新选择文件' : '选择 .xlsx 并预检' }}
      </el-button>
      <span class="hint">{{ selected?.name ?? '不超过 2 MiB' }}</span>
    </div>
    <div v-if="problems.length" class="problems" role="alert">
      <p v-for="(p, index) in problems" :key="index">{{ p }}</p>
    </div>
    <template v-if="preview">
      <p>预检通过，共 {{ preview.records.length }} 条。确认后立即生效。</p>
      <el-table :data="preview.records" max-height="320" stripe size="small" row-key="row">
        <el-table-column prop="row" label="行" width="58" />
        <el-table-column :label="equipment ? '编号' : '代号'" min-width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.key ?? '自动分配' }}</template>
        </el-table-column>
        <el-table-column prop="name" label="名称" min-width="128" show-overflow-tooltip />
        <el-table-column prop="kind" :label="equipment ? '部位' : '种类'" width="85" />
        <el-table-column prop="value" :label="equipment ? '价格' : '等级'" min-width="86" />
      </el-table>
    </template>
    <template #footer>
      <el-button :disabled="!!working" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="working === 'save'" :disabled="!!working || !preview || disabled" @click="submit(true)">
        确认导入{{ preview ? ' ' + preview.records.length + ' 条' : '' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.guide { margin-top: 0; line-height: 1.7; }
.hint { color: var(--el-text-color-secondary); font-size: 13px; overflow-wrap: anywhere; }
.file-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin: 18px 0; }
.file-actions .el-button { margin: 0; }
.problems { max-height: 220px; overflow: auto; padding: 8px 14px; color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.problems p { margin: 6px 0; overflow-wrap: anywhere; }
</style>
