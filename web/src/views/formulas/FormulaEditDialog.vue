<script setup lang="ts">
// 新建 / 修改伤害计算与系统公式：支持变量定义、智能表达式积木、在线数值试算沙盒，保存后立即生效。
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import SmartExprInput from '@/components/SmartExprInput.vue'
import { fetchFormulas, type FormulaDef, type FormulaRef } from '@/api/catalog'
import { createFormula, showError, updateFormula } from '@/api/edit'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    formula: FormulaRef | null
    all?: FormulaRef[]
    suggestedName?: string
  }>(),
  {
    all: () => [],
    suggestedName: '',
  },
)
const emit = defineEmits<{ 'update:modelValue': [v: boolean]; saved: [f: FormulaRef] }>()

const open = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})
const creating = computed(() => props.formula == null)
const locked = computed(() => !!props.formula?.required)

const form = reactive({
  name: '',
  title: '',
  description: '',
  expr: '',
  vars: [] as { key: string; label: string }[],
})
const exprValid = ref(false)
const saving = ref(false)
const localFormulas = ref<FormulaRef[]>([])

const allFormulas = computed(() => (props.all.length ? props.all : localFormulas.value))

const PRESET_TEMPLATES: { label: string; vars: { key: string; label: string }[]; expr: string; desc: string }[] = [
  {
    label: '攻击倍率型伤害',
    vars: [
      { key: 'atk', label: '自身攻击' },
      { key: 'rate', label: '技能倍率%' },
    ],
    expr: 'floor(atk * rate / 100)',
    desc: '按自身攻击百分比造成伤害',
  },
  {
    label: '攻法双修混合伤害',
    vars: [
      { key: 'atk', label: '自身攻击' },
      { key: 'mp', label: '自身法力' },
    ],
    expr: 'floor(atk * 1.2 + mp * 0.8)',
    desc: '同时受攻击与法力加成的混合伤害',
  },
  {
    label: '斩杀/已损生命附加伤害',
    vars: [
      { key: 'atk', label: '自身攻击' },
      { key: 'lost_hp', label: '对手已损生命' },
    ],
    expr: 'floor(atk * 0.8 + lost_hp * 0.08)',
    desc: '对手生命越低伤害越高',
  },
  {
    label: '带上限成长加成',
    vars: [
      { key: 'level', label: '等级或层数' },
      { key: 'cap', label: '最高上限' },
    ],
    expr: 'min(cap, floor(level * 2.5))',
    desc: '随等级或层数线性成长并受上限约束',
  },
]

function applyTemplate(tpl: (typeof PRESET_TEMPLATES)[number]) {
  if (!locked.value) {
    form.vars = tpl.vars.map((v) => ({ ...v }))
  }
  form.expr = tpl.expr
  if (!form.description) form.description = tpl.desc
}

watch(
  () => props.modelValue,
  async (v) => {
    if (!v) return
    if (!props.all.length) {
      try {
        localFormulas.value = await fetchFormulas()
      } catch {
        localFormulas.value = []
      }
    }
    const f = props.formula
    form.name = f?.name ?? props.suggestedName ?? ''
    form.title = f?.title ?? ''
    form.description = f?.description ?? ''
    form.expr = f?.expr ?? 'floor(atk * 1.2)'
    form.vars = Object.entries(f?.variables ?? {}).map(([key, label]) => ({ key, label }))
    if (!f && !form.vars.length) {
      form.vars = [{ key: 'atk', label: '自身攻击' }]
    }
  },
)

async function save() {
  const keys = form.vars.map((v) => v.key.trim())
  if (keys.some((k) => !k)) return ElMessage.warning('变量名不能为空')
  if (new Set(keys).size !== keys.length) return ElMessage.warning('变量名不能重复')
  const body: FormulaDef = {
    name: form.name.trim(),
    title: form.title.trim() || form.name.trim(),
    description: form.description.trim(),
    expr: form.expr.trim(),
    params: Object.fromEntries(form.vars.map((v) => [v.key.trim(), v.label.trim()])),
  }
  if (!body.name) return ElMessage.warning('请填写公式代号')
  saving.value = true
  try {
    const saved = props.formula ? await updateFormula(props.formula.name, body) : await createFormula(body)
    ElMessage.success(props.formula ? '公式修改已保存并立即生效' : `已新建公式「${saved.title || saved.name}」，可直接在装备效果中调用`)
    emit('saved', saved)
    open.value = false
  } catch (e) {
    await showError(e)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="open"
    :title="creating ? '新建伤害/数值公式' : `修改公式：${formula?.title || formula?.name}`"
    width="min(880px, 95vw)"
    top="4vh"
    append-to-body
    destroy-on-close
  >
    <el-form label-width="90px">
      <div v-if="creating" class="tpl-bar">
        <span class="tpl-label">一键套用常用模板：</span>
        <el-button v-for="tpl in PRESET_TEMPLATES" :key="tpl.label" size="small" plain @click="applyTemplate(tpl)">
          {{ tpl.label }}
        </el-button>
      </div>

      <div class="two-col">
        <el-form-item label="公式代号" required>
          <el-input
            v-model="form.name"
            :disabled="locked"
            maxlength="64"
            placeholder="如：星辉斩伤害 或 star_slash（支持中文，不以数字开头）"
          />
          <div class="tip">
            {{
              locked
                ? '战斗内核固定按此代号调用，不可修改代号。'
                : '在装备效果或其他公式中写 代号(参数1, 参数2) 即可直接调用。'
            }}
          </div>
        </el-form-item>
        <el-form-item label="中文名称">
          <el-input v-model="form.title" maxlength="64" placeholder="显示在流程图和列表中的名称，如：星辉斩法术伤害" />
        </el-form-item>
      </div>

      <el-form-item label="用途说明">
        <el-input v-model="form.description" placeholder="简要说明该公式用于哪类装备或战斗阶段" />
      </el-form-item>

      <el-form-item label="入参变量">
        <div class="vars">
          <div v-for="(v, i) in form.vars" :key="i" class="var-row">
            <el-input v-model="v.key" :disabled="locked" placeholder="英文变量名，如 atk" class="var-key" />
            <el-input v-model="v.label" placeholder="中文含义，如 自身攻击（用于生成中文读法）" />
            <el-button v-if="!locked && form.vars.length > 1" link type="danger" @click="form.vars.splice(i, 1)">
              移除
            </el-button>
          </div>
          <div>
            <el-button v-if="!locked" size="small" @click="form.vars.push({ key: '', label: '' })">
              + 添加输入变量
            </el-button>
            <span v-else class="tip">内置公式入参顺序固定，可修改中文说明与下方计算原式。</span>
          </div>
        </div>
      </el-form-item>

      <el-form-item label="计算原式" required>
        <SmartExprInput
          v-model="form.expr"
          mode="formula"
          multiline
          :rows="4"
          required
          :vars="form.vars"
          :formulas="allFormulas"
          :exclude-formula="form.name"
          default-open-helper
          @validity="exprValid = $event"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="open = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!exprValid" @click="save">
        立即保存并生效
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.tpl-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 12px;
  margin-bottom: 14px;
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
  font-size: 12px;
}
.tpl-label {
  font-weight: 600;
  color: var(--el-color-primary);
}
.two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}
.tip {
  width: 100%;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.5;
  margin-top: 2px;
}
.vars {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.var-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.var-key {
  width: 180px;
  flex-shrink: 0;
}
@media (max-width: 680px) {
  .two-col {
    grid-template-columns: 1fr;
  }
}
</style>
