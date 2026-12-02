<script setup lang="ts">
// 智能表达式输入器：支持公式/静态加成/战斗触发三种上下文，提供变量与自定义公式点选、实时语法检查、中文可读翻译和在线数值试算沙盒。
import { computed, reactive, ref, watch } from 'vue'
import type { FormulaRef, StatInfo } from '@/api/catalog'
import type { Choice } from '@/api/rulesManage'
import { checkExpr, evalExpr, type ExprCheckResult, type ExprEvalResult } from '@/api/edit'

const props = withDefaults(
  defineProps<{
    modelValue: string | number | undefined | null
    mode?: 'formula' | 'static' | 'battle'
    multiline?: boolean
    rows?: number
    placeholder?: string
    required?: boolean
    vars?: { key: string; label: string }[]
    params?: Record<string, number>
    stats?: StatInfo[]
    stacks?: Choice[]
    formulas?: FormulaRef[]
    excludeFormula?: string
    defaultOpenHelper?: boolean
  }>(),
  {
    mode: 'battle',
    multiline: false,
    rows: 3,
    placeholder: '输入数字或表达式，例如 floor(self.atk * 1.35)',
    required: false,
    vars: () => [],
    params: () => ({}),
    stats: () => [],
    stacks: () => [],
    formulas: () => [],
    excludeFormula: '',
    defaultOpenHelper: false,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string | number]
  validity: [ok: boolean]
  createFormula: []
}>()

const text = computed({
  get: () => (props.modelValue === undefined || props.modelValue === null ? '' : String(props.modelValue)),
  set: (val: string) => {
    const trimmed = val.trim()
    if (props.mode !== 'formula' && trimmed !== '' && /^-?\d+(\.\d+)?$/.test(trimmed)) {
      emit('update:modelValue', Number(trimmed))
    } else {
      emit('update:modelValue', val)
    }
  },
})

const inputRef = ref<{ textarea?: HTMLTextAreaElement; input?: HTMLInputElement } | null>(null)
const helperOpen = ref(props.defaultOpenHelper || props.multiline)
const sandboxOpen = ref(false)
const check = ref<ExprCheckResult | null>(null)
const checking = ref(false)
const evalResult = ref<ExprEvalResult | null>(null)
const evaluating = ref(false)

const sandbox = reactive({
  atk: 500,
  mp: 250,
  hp: 3000,
  agi: 120,
  defense: 150,
  crit: 30,
  crit_dmg: 160,
  self_level: 60,
  foe_def: 120,
  foe_resist: 80,
  foe_hp: 8000,
  hit_damage: 600,
  round_no: 1,
  pieces: 2,
  formulaVars: {} as Record<string, number>,
})

watch(
  () => props.vars,
  (list) => {
    for (const v of list) {
      if (v.key && !(v.key in sandbox.formulaVars)) {
        sandbox.formulaVars[v.key] = v.key.includes('level') ? 50 : v.key.includes('rate') || v.key.includes('pct') ? 25 : 100
      }
    }
  },
  { immediate: true, deep: true },
)

const allowedNames = computed<string[] | undefined>(() => {
  if (props.mode === 'formula') {
    return props.vars.map((v) => v.key).filter((k) => !!k)
  }
  const paramKeys = Object.keys(props.params || {})
  if (props.mode === 'static') {
    return ['self', 'weapon', 'pieces', ...paramKeys]
  }
  return ['self', 'foe', 'round_no', 'pieces', 'weapon', 'hit', 'seg', 'dealt', 'stack', 'last', ...paramKeys]
})

const customLabels = computed<Record<string, string>>(() => {
  if (props.mode === 'formula') {
    return Object.fromEntries(props.vars.filter((v) => v.key && v.label).map((v) => [v.key, v.label]))
  }
  return Object.fromEntries(Object.entries(props.params || {}).map(([k, v]) => [k, `参数 ${k}(${v})`]))
})

let checkTimer: ReturnType<typeof setTimeout> | undefined

async function runCheck() {
  const raw = text.value.trim()
  if (!raw) {
    if (props.required) {
      check.value = { ok: false, message: '请填写表达式', readable: '' }
      emit('validity', false)
    } else {
      check.value = null
      emit('validity', true)
    }
    return
  }
  checking.value = true
  try {
    const res = await checkExpr({
      expr: raw,
      names: allowedNames.value,
      labels: customLabels.value,
      formulas: true,
    })
    check.value = res
    emit('validity', res.ok)
  } catch (e) {
    check.value = { ok: false, message: (e as Error).message, readable: '' }
    emit('validity', false)
  } finally {
    checking.value = false
  }
}

watch(
  () => [text.value, allowedNames.value?.join(','), JSON.stringify(customLabels.value)],
  () => {
    clearTimeout(checkTimer)
    checkTimer = setTimeout(() => {
      void runCheck()
      if (sandboxOpen.value) void runEval()
    }, 260)
  },
  { immediate: true },
)

async function runEval() {
  const raw = text.value.trim()
  if (!raw) {
    evalResult.value = null
    return
  }
  evaluating.value = true
  try {
    const varsPayload: Record<string, number> =
      props.mode === 'formula'
        ? { ...sandbox.formulaVars }
        : { ...(props.params || {}) }
    evalResult.value = await evalExpr({
      expr: raw,
      names: allowedNames.value,
      labels: customLabels.value,
      formulas: true,
      context: {
        vars: varsPayload,
        round_no: sandbox.round_no,
        pieces: sandbox.pieces,
        self_level: sandbox.self_level,
        hit_damage: sandbox.hit_damage,
        self_stats: {
          atk: sandbox.atk,
          mp: sandbox.mp,
          hp: sandbox.hp,
          agi: sandbox.agi,
          defense: sandbox.defense,
          crit: sandbox.crit,
          crit_dmg: sandbox.crit_dmg,
        },
        foe_stats: {
          defense: sandbox.foe_def,
          magic_resist: sandbox.foe_resist,
          hp: sandbox.foe_hp,
        },
      },
    })
  } catch (e) {
    evalResult.value = { ok: false, message: (e as Error).message, readable: '', value: null }
  } finally {
    evaluating.value = false
  }
}

watch(
  () => [sandboxOpen.value, JSON.stringify(sandbox)],
  ([open]) => {
    if (open) void runEval()
  },
)

function insertToken(snippet: string) {
  const el = inputRef.value?.textarea ?? inputRef.value?.input
  const cur = text.value
  const start = el?.selectionStart ?? cur.length
  const end = el?.selectionEnd ?? start
  const needSpaceBefore = start > 0 && /[A-Za-z0-9_\u4e00-\u9fa5)]$/.test(cur.slice(0, start)) && /^[A-Za-z_\u4e00-\u9fa5]/.test(snippet)
  const prefix = needSpaceBefore ? ' + ' : ''
  text.value = cur.slice(0, start) + prefix + snippet + cur.slice(end)
}

const FUNCTIONS: [string, string][] = [
  ['floor(x)', '向下取整'],
  ['round(x)', '四舍五入'],
  ['ceil(x)', '向上取整'],
  ['min(a, b)', '取较小值'],
  ['max(a, b)', '取较大值'],
  ['clamp(x, 0, 100)', '限制区间'],
  ['abs(x)', '绝对值'],
  ['sqrt(x)', '平方根'],
]

const selfTokens = computed<[string, string][]>(() => {
  if (props.mode === 'formula') return []
  if (props.mode === 'static') {
    return [
      ['self.base.atk', '基础攻击'],
      ['self.base.hp', '基础生命'],
      ['self.base.mp', '基础法力'],
      ['self.base.defense', '基础防御'],
      ['self.base.agi', '基础敏捷'],
      ['self.level', '角色等级'],
      ['pieces', '同套装穿戴件数'],
      ['weapon.physical', '穿戴物理武器'],
      ['weapon.magic', '穿戴法术武器'],
      ['weapon.precision', '穿戴精准武器'],
    ]
  }
  return [
    ['self.atk', '自身攻击'],
    ['self.mp', '自身法力'],
    ['self.agi', '自身敏捷'],
    ['self.defense', '自身防御'],
    ['self.hp_now', '自身当前生命'],
    ['self.hp_max', '自身最大生命'],
    ['self.shield', '自身当前护盾'],
    ['self.crit', '自身暴击率'],
    ['self.crit_dmg', '自身暴伤%'],
    ['self.level', '自身等级'],
    ['pieces', '套装件数'],
  ]
})

const battleContextTokens = computed<[string, string][]>(() => {
  if (props.mode !== 'battle') return []
  return [
    ['foe.defense', '对手防御'],
    ['foe.magic_resist', '对手法抗'],
    ['foe.hp_now', '对手当前生命'],
    ['foe.hp_max', '对手最大生命'],
    ['foe.atk', '对手攻击'],
    ['foe.is_world_boss', '对手是世界BOSS'],
    ['round_no', '当前回合数'],
    ['hit.damage', '本次普攻伤害'],
    ['hit.crit', '本次是否暴击'],
    ['not hit.dodged', '本次命中未闪避'],
    ['hit.magic', '法术普攻'],
    ['dealt.amount', '刚造成的伤害'],
    ['stack.count', '当前触发层数'],
  ]
})

const callableFormulas = computed(() =>
  (props.formulas ?? []).filter((f) => f.name !== props.excludeFormula),
)
const customFormulas = computed(() => callableFormulas.value.filter((f) => !f.required))
const builtinFormulas = computed(() => callableFormulas.value.filter((f) => f.required))

function formulaCallSnippet(f: FormulaRef): string {
  const keys = Object.keys(f.variables || {})
  if (props.mode === 'battle') {
    const mapped = keys.map((k) => {
      if (k === 'atk') return 'self.atk'
      if (k === 'mp') return 'self.mp'
      if (k === 'hp') return 'self.hp_max'
      if (k === 'agi') return 'self.agi'
      if (k === 'def' || k === 'defense') return 'foe.defense'
      if (k === 'resist' || k === 'magic_resist') return 'foe.magic_resist'
      if (k === 'level') return 'self.level'
      return k
    })
    return `${f.name}(${mapped.join(', ')})`
  }
  return `${f.name}(${keys.join(', ')})`
}
</script>

<template>
  <div class="smart-expr">
    <div class="input-row">
      <el-input
        ref="inputRef"
        v-model="text"
        :type="multiline ? 'textarea' : 'text'"
        :rows="multiline ? rows : undefined"
        :placeholder="placeholder"
        class="mono-input"
      />
      <el-button
        v-if="!multiline"
        size="small"
        plain
        class="toggle-btn"
        @click="helperOpen = !helperOpen"
      >
        {{ helperOpen ? '收起积木' : '公式/变量' }}
      </el-button>
    </div>

    <div v-if="checking || check || text.trim()" class="status-bar">
      <span v-if="checking" class="muted">检查语法中…</span>
      <template v-else-if="check?.ok">
        <span class="ok">✓ 语法有效</span>
        <span v-if="check.readable" class="readable">读作：{{ check.readable }}</span>
      </template>
      <span v-else-if="check" class="bad">✗ {{ check.message }}</span>
      <span class="spacer" />
      <el-button link size="small" type="primary" @click="helperOpen = !helperOpen">
        {{ helperOpen ? '隐藏变量与公式面板' : '展开变量与公式面板' }}
      </el-button>
      <el-button link size="small" type="success" @click="sandboxOpen = !sandboxOpen">
        {{ sandboxOpen ? '收起试算' : '在线试算' }}
      </el-button>
    </div>

    <div v-if="helperOpen" class="helper-panel">
      <!-- 公式自定义变量 / 效果数值参数 -->
      <div v-if="mode === 'formula' && vars.some((v) => v.key)" class="chip-group">
        <span class="group-label">本公式变量：</span>
        <el-tag
          v-for="v in vars.filter((x) => x.key)"
          :key="v.key"
          size="small"
          type="warning"
          effect="plain"
          class="chip"
          @click="insertToken(v.key)"
        >
          {{ v.key }}{{ v.label ? ` (${v.label})` : '' }}
        </el-tag>
      </div>

      <div v-if="mode !== 'formula' && Object.keys(params || {}).length" class="chip-group">
        <span class="group-label">本效果参数：</span>
        <el-tag
          v-for="(val, key) in params"
          :key="key"
          size="small"
          type="warning"
          effect="plain"
          class="chip"
          @click="insertToken(String(key))"
        >
          {{ key }} = {{ val }}
        </el-tag>
      </div>

      <div v-if="selfTokens.length" class="chip-group">
        <span class="group-label">自身/穿戴：</span>
        <el-tooltip v-for="[code, label] in selfTokens" :key="code" :content="code" placement="top">
          <el-tag size="small" effect="plain" class="chip" @click="insertToken(code)">
            {{ label }} <code>{{ code }}</code>
          </el-tag>
        </el-tooltip>
      </div>

      <div v-if="battleContextTokens.length" class="chip-group">
        <span class="group-label">对手/战况：</span>
        <el-tooltip v-for="[code, label] in battleContextTokens" :key="code" :content="code" placement="top">
          <el-tag size="small" type="info" effect="plain" class="chip" @click="insertToken(code)">
            {{ label }} <code>{{ code }}</code>
          </el-tag>
        </el-tooltip>
      </div>

      <div v-if="mode === 'battle' && stacks && stacks.length" class="chip-group">
        <span class="group-label">层数状态：</span>
        <el-tooltip
          v-for="s in stacks.slice(0, 16)"
          :key="s.key"
          :content="`自身 self.stacks.${s.key} / 对手 foe.stacks.${s.key}`"
          placement="top"
        >
          <el-tag
            size="small"
            type="danger"
            effect="plain"
            class="chip"
            @click="insertToken(`foe.stacks.${s.key}`)"
          >
            对手·{{ s.name }}
          </el-tag>
        </el-tooltip>
      </div>

      <div class="chip-group">
        <span class="group-label">数学函数：</span>
        <el-tooltip v-for="[fn, desc] in FUNCTIONS" :key="fn" :content="desc" placement="top">
          <el-tag size="small" effect="plain" class="chip" @click="insertToken(fn)">{{ fn }}</el-tag>
        </el-tooltip>
      </div>

      <div class="chip-group">
        <span class="group-label">调用公式：</span>
        <el-tooltip
          v-for="f in customFormulas"
          :key="f.name"
          :content="`${formulaCallSnippet(f)} ＝ ${f.expr}`"
          placement="top"
        >
          <el-tag size="small" type="success" class="chip" @click="insertToken(formulaCallSnippet(f))">
            ★ {{ f.title || f.name }}
          </el-tag>
        </el-tooltip>
        <el-tooltip
          v-for="f in builtinFormulas"
          :key="f.name"
          :content="`${formulaCallSnippet(f)} ＝ ${f.expr}`"
          placement="top"
        >
          <el-tag size="small" type="success" effect="plain" class="chip" @click="insertToken(formulaCallSnippet(f))">
            {{ f.title || f.name }}
          </el-tag>
        </el-tooltip>
        <el-button size="small" type="primary" link @click="emit('createFormula')">
          + 新建伤害公式
        </el-button>
      </div>
    </div>

    <div v-if="sandboxOpen" class="sandbox-panel">
      <div class="sandbox-head">
        <b>在线伤害/数值沙盒试算</b>
        <span v-if="evaluating" class="muted">计算中…</span>
        <span v-else-if="evalResult?.ok" class="eval-value">
          试算结果：<b>{{ String(evalResult.value) }}</b>
        </span>
        <span v-else-if="evalResult" class="bad">{{ evalResult.message }}</span>
      </div>

      <div v-if="mode === 'formula'" class="sandbox-grid">
        <label v-for="v in vars.filter((x) => x.key)" :key="v.key" class="sb-field">
          <span>{{ v.label || v.key }} (<code>{{ v.key }}</code>)</span>
          <el-input-number v-model="sandbox.formulaVars[v.key]" size="small" :controls="false" />
        </label>
      </div>
      <div v-else class="sandbox-grid">
        <label class="sb-field"><span>自身攻击</span><el-input-number v-model="sandbox.atk" size="small" :controls="false" /></label>
        <label class="sb-field"><span>自身法力</span><el-input-number v-model="sandbox.mp" size="small" :controls="false" /></label>
        <label class="sb-field"><span>自身生命</span><el-input-number v-model="sandbox.hp" size="small" :controls="false" /></label>
        <label class="sb-field"><span>自身敏捷</span><el-input-number v-model="sandbox.agi" size="small" :controls="false" /></label>
        <label class="sb-field"><span>角色等级</span><el-input-number v-model="sandbox.self_level" size="small" :controls="false" /></label>
        <label class="sb-field"><span>套装件数</span><el-input-number v-model="sandbox.pieces" size="small" :min="1" :max="6" :controls="false" /></label>
        <template v-if="mode === 'battle'">
          <label class="sb-field"><span>对手防御</span><el-input-number v-model="sandbox.foe_def" size="small" :controls="false" /></label>
          <label class="sb-field"><span>对手法抗</span><el-input-number v-model="sandbox.foe_resist" size="small" :controls="false" /></label>
          <label class="sb-field"><span>普攻伤害</span><el-input-number v-model="sandbox.hit_damage" size="small" :controls="false" /></label>
          <label class="sb-field"><span>当前回合</span><el-input-number v-model="sandbox.round_no" size="small" :min="1" :controls="false" /></label>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.smart-expr {
  width: 100%;
}
.input-row {
  display: flex;
  gap: 6px;
  align-items: flex-start;
}
.mono-input :deep(input),
.mono-input :deep(textarea) {
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 13px;
}
.toggle-btn {
  flex-shrink: 0;
}
.status-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.5;
}
.spacer {
  flex: 1;
}
.ok {
  color: var(--el-color-success);
  font-weight: 600;
}
.bad {
  color: var(--el-color-danger);
}
.readable {
  color: var(--el-text-color-regular);
}
.muted {
  color: var(--el-text-color-secondary);
}
.helper-panel {
  margin-top: 6px;
  padding: 8px 10px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.chip-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}
.group-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-right: 2px;
}
.chip {
  cursor: pointer;
  user-select: none;
}
.chip code {
  font-size: 11px;
  opacity: 0.8;
  margin-left: 3px;
}
.sandbox-panel {
  margin-top: 6px;
  padding: 8px 10px;
  background: var(--el-color-success-light-9);
  border: 1px solid var(--el-color-success-light-7);
  border-radius: 6px;
}
.sandbox-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  margin-bottom: 6px;
}
.eval-value {
  font-size: 13px;
  color: var(--el-color-success-dark-2);
}
.eval-value b {
  font-size: 15px;
  font-family: ui-monospace, Menlo, monospace;
}
.sandbox-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(135px, 1fr));
  gap: 6px 10px;
}
.sb-field {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 11px;
  color: var(--el-text-color-regular);
}
.sb-field :deep(.el-input-number) {
  width: 100%;
}
</style>
