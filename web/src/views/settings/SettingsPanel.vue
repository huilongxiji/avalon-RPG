<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { request } from '@/api/client'
import { showError } from '@/api/edit'
import { useRulesStore } from '@/stores/rules'
import { readField, writeField, type FieldSpec, type Setting } from './settingFields'

/** 一组设定的编辑面板：按分组显示数值输入框，保存时只提交本面板用到的设定。 */
const props = defineProps<{ fields: FieldSpec[]; groups: string[] }>()

const rules = useRulesStore()
const settings = ref<Setting[]>([])
const form = reactive<Record<string, number>>({})
const loading = ref(false)
const saving = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  try {
    settings.value = await request<Setting[]>('/api/v1/rules/catalog/settings')
    for (const field of props.fields) form[field.id] = readField(settings.value, field)
    error.value = ''
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    const keys = new Set(props.fields.map((f) => f.setting))
    const changed: Setting[] = JSON.parse(JSON.stringify(settings.value.filter((s) => keys.has(s.key))))
    for (const field of props.fields) {
      const row = changed.find((s) => s.key === field.setting)
      if (row) writeField(row, field, form[field.id]!)
    }
    await request('/api/v1/rules/settings', { method: 'PUT', body: JSON.stringify(changed) })
    ElMessage.success('设定已保存并立即对全服和桌面模拟器生效')
    await rules.changed()
  } catch (e) {
    await showError(e, '没有保存')
  } finally {
    saving.value = false
  }
}

onMounted(load)
watch(() => rules.revision, load)
</script>

<template>
  <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
  <el-skeleton v-else-if="loading" :rows="10" animated />
  <el-form v-else label-position="top" :disabled="!rules.canEdit || saving">
    <div class="groups">
      <el-card v-for="group in groups" :key="group" shadow="never">
        <template #header>{{ group }}</template>
        <el-form-item v-for="field in fields.filter((f) => f.group === group)" :key="field.id" :label="field.label">
          <el-input-number
            v-model="form[field.id]"
            :min="field.min"
            :max="field.max"
            :precision="field.precision"
            :step="field.step ?? 1"
            controls-position="right"
          />
        </el-form-item>
      </el-card>
    </div>
    <div class="hint"><slot /></div>
    <div class="save-bar">
      <el-button type="primary" :loading="saving" :disabled="!rules.canEdit || !!error" @click="save">
        立即保存并生效
      </el-button>
      <span v-if="!rules.canEdit" class="hint">{{ rules.whyNot }}</span>
    </div>
  </el-form>
</template>

<style scoped>
.groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; margin-top: 8px; }
.el-input-number { width: 100%; }
.hint { color: var(--el-text-color-secondary); font-size: 13px; margin: 14px 0; line-height: 1.7; }
.hint :deep(p) { margin: 0 0 4px; }
.save-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.hint :deep(code) { background: var(--el-fill-color-light); padding: 1px 5px; border-radius: 4px; font-size: 12px; }
</style>
