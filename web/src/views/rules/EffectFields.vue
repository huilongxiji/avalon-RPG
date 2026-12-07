<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import SmartExprInput from '@/components/SmartExprInput.vue'
import FormulaEditDialog from '@/views/formulas/FormulaEditDialog.vue'
import { fetchFormulas, type FormulaRef } from '@/api/catalog'
import type { ManageMeta, RuleDocument } from '@/api/rulesManage'
import ActionList from './ActionList.vue'

const form = defineModel<RuleDocument>({ required: true })
defineProps<{ meta: ManageMeta; creating: boolean }>()

const paramName = ref('')
const formulas = ref<FormulaRef[]>([])
const formulaDialogOpen = ref(false)

async function loadFormulas() {
  try {
    formulas.value = await fetchFormulas()
  } catch {
    formulas.value = []
  }
}

onMounted(loadFormulas)

function addParam() {
  const key = paramName.value.trim()
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(key) || Object.prototype.hasOwnProperty.call(form.value.params, key)) {
    ElMessage.warning('参数名须为字母、数字和下划线，不能以数字开头或重复')
    return
  }
  form.value.params[key] = 10
  paramName.value = ''
}

function optional(obj: RuleDocument, key: string, value: unknown) {
  if (value === '' || value == null) delete obj[key]
  else obj[key] = value
}

const EFFECT_PRESETS: { label: string; apply: () => void }[] = [
  {
    label: '普攻命中附带法术伤害',
    apply: () => {
      form.value.triggers.push({
        on: 'after_attack',
        if: 'not hit.dodged',
        cooldown: 0,
        priority: 100,
        do: [{ action: 'damage', target: 'foe', kind: 'magic', value: 'floor(self.atk * 0.5 + self.mp * 0.5)', label: form.value.name || '附加伤害' }],
      })
    },
  },
  {
    label: '暴击时回复生命/护盾',
    apply: () => {
      form.value.triggers.push({
        on: 'on_crit',
        cooldown: 0,
        priority: 100,
        do: [{ action: 'heal', target: 'self', value: 'floor(hit.damage * 0.15)' }],
      })
    },
  },
  {
    label: '战斗开始获得护盾',
    apply: () => {
      form.value.triggers.push({
        on: 'battle_start',
        once: 'battle',
        cooldown: 0,
        priority: 50,
        do: [{ action: 'shield', target: 'self', value: 'floor(self.hp_max * 0.2)' }],
      })
    },
  },
  {
    label: '穿戴静态百分比攻击加成',
    apply: () => {
      form.value.static.push({ stat: 'atk', op: 'pct', value: 15 })
    },
  },
]

async function onFormulaCreated() {
  await loadFormulas()
}
</script>

<template>
  <div class="preset-bar">
    <span class="preset-title">快速插入常用机制模板：</span>
    <el-button v-for="p in EFFECT_PRESETS" :key="p.label" size="small" plain @click="p.apply()">
      + {{ p.label }}
    </el-button>
    <span class="spacer" />
    <el-button size="small" type="success" plain @click="formulaDialogOpen = true">
      + 新建可调用的伤害公式
    </el-button>
  </div>

  <div class="grid">
    <el-form-item label="效果代号（英文、数字、下划线或连字符）" required>
      <el-input v-model="form.id" :disabled="!creating" :maxlength="64" placeholder="如 item_flame_blade" />
    </el-form-item>
    <el-form-item label="中文名称" required>
      <el-input v-model="form.name" :maxlength="64" placeholder="如 炎刃共鸣" />
    </el-form-item>
  </div>
  <el-form-item label="效果展示描述（可用 {参数名} 自动代入下方参数数值）">
    <el-input v-model="form.desc" type="textarea" :rows="2" placeholder="如：普通攻击命中后额外造成 {pct}% 攻击力的法术伤害" />
  </el-form-item>
  <el-form-item label="生效条件（可选；不满足时整个效果不启用，面板和装备说明也不显示）">
    <el-input
      :model-value="(form.when as string | undefined) ?? ''"
      :maxlength="500"
      placeholder="如 weapon.id == 138 or weapon.id == 181；只能用 weapon、pieces 和本效果参数，留空表示总是生效"
      @update:model-value="(v: string) => optional(form, 'when', v.trim())"
    />
  </el-form-item>

  <h3>数值参数 <small>配置可调常量，在描述里写 {参数名}、在表达式里直接写 参数名</small></h3>
  <div v-for="(value, key) in form.params" :key="key" class="inline">
    <code>{{ key }}</code>
    <el-input-number
      :model-value="value"
      :controls="false"
      @update:model-value="(v: any) => (form.params[key] = v)"
    />
    <el-button link type="danger" @click="delete form.params[key]">移除</el-button>
  </div>
  <div class="inline">
    <el-input
      v-model="paramName"
      placeholder="输入新参数名，如 pct 或 bonus"
      style="max-width: 260px"
      @keydown.enter.prevent="addParam"
    />
    <el-button size="small" @click="addParam">+ 添加参数</el-button>
  </div>

  <h3>1. 静态加成 <small>穿戴装备后直接计入角色面板（支持 self.base.* / weapon.* / pieces 及自定义公式）</small></h3>
  <div v-for="(mod, i) in form.static" :key="i" class="block">
    <div class="grid">
      <el-form-item label="加成属性">
        <el-select v-model="mod.stat" filterable>
          <el-option v-for="s in meta.stats" :key="s.key" :value="s.key" :label="s.name" />
        </el-select>
      </el-form-item>
      <el-form-item label="加成方式">
        <el-select v-model="mod.op">
          <el-option v-for="(label, key) in meta.static_ops" :key="key" :value="key" :label="label" />
        </el-select>
      </el-form-item>
      <el-form-item label="数值 / 表达式" class="span-full">
        <SmartExprInput
          :model-value="mod.value"
          mode="static"
          placeholder="如 15 或 floor(self.base.mp * 0.2)"
          :params="form.params"
          :stats="meta.stats"
          :formulas="formulas"
          @update:model-value="(v) => (mod.value = v)"
          @create-formula="formulaDialogOpen = true"
        />
      </el-form-item>
      <el-form-item label="生效条件（可不填）">
        <SmartExprInput
          :model-value="mod.if"
          mode="static"
          placeholder="如 weapon.magic"
          :params="form.params"
          :stats="meta.stats"
          :formulas="formulas"
          @update:model-value="(v) => optional(mod, 'if', v)"
          @create-formula="formulaDialogOpen = true"
        />
      </el-form-item>
      <el-form-item v-if="mod.op === 'max'" label="同名取高合并组（可不填）">
        <el-input v-model="mod.group" />
      </el-form-item>
    </div>
    <el-button type="danger" link @click="form.static.splice(i, 1)">删除此静态加成</el-button>
  </div>
  <el-button size="small" @click="form.static.push({ stat: 'atk', op: 'add', value: 10 })">
    + 添加静态加成
  </el-button>

  <h3>2. 持续光环 <small>战斗中随双方实时血量/层数动态计算</small></h3>
  <div v-for="(aura, i) in form.auras" :key="i" class="block">
    <div class="grid">
      <el-form-item label="作用对象">
        <el-select v-model="aura.target">
          <el-option value="self" label="自己" />
          <el-option value="foe" label="对手" />
        </el-select>
      </el-form-item>
      <el-form-item label="影响属性">
        <el-select v-model="aura.stat" filterable>
          <el-option v-for="s in meta.stats" :key="s.key" :value="s.key" :label="s.name" />
        </el-select>
      </el-form-item>
      <el-form-item label="加成方式">
        <el-select v-model="aura.op">
          <el-option v-for="(label, key) in meta.battle_ops" :key="key" :value="key" :label="label" />
        </el-select>
      </el-form-item>
      <el-form-item label="生效条件（可不填）">
        <SmartExprInput
          :model-value="aura.if"
          mode="battle"
          placeholder="如 self.hp_now < self.hp_max * 0.5"
          :params="form.params"
          :stats="meta.stats"
          :stacks="meta.stacks"
          :formulas="formulas"
          @update:model-value="(v) => optional(aura, 'if', v)"
          @create-formula="formulaDialogOpen = true"
        />
      </el-form-item>
      <el-form-item label="光环数值 / 表达式" class="span-full">
        <SmartExprInput
          :model-value="aura.value"
          mode="battle"
          :params="form.params"
          :stats="meta.stats"
          :stacks="meta.stacks"
          :formulas="formulas"
          @update:model-value="(v) => (aura.value = v)"
          @create-formula="formulaDialogOpen = true"
        />
      </el-form-item>
    </div>
    <el-button type="danger" link @click="form.auras.splice(i, 1)">删除此持续光环</el-button>
  </div>
  <el-button size="small" @click="form.auras.push({ target: 'self', stat: 'atk', op: 'add', value: 10 })">
    + 添加持续光环
  </el-button>

  <h3>3. 战斗触发动作 <small>在指定战斗时机触发伤害、追击、回血、护盾或叠层（可直接调用任意伤害公式）</small></h3>
  <div v-for="(trigger, i) in form.triggers" :key="i" class="block">
    <div class="block-title">
      <b>触发器 {{ i + 1 }}</b>
      <div>
        <el-button
          link
          :disabled="i === 0"
          @click="form.triggers.splice(i - 1, 0, form.triggers.splice(i, 1)[0])"
        >
          上移
        </el-button>
        <el-button link type="danger" @click="form.triggers.splice(i, 1)">删除此触发器</el-button>
      </div>
    </div>
    <div class="grid">
      <el-form-item label="触发时机" required>
        <el-select v-model="trigger.on" filterable>
          <el-option v-for="(label, key) in meta.triggers" :key="key" :value="key" :label="label" />
        </el-select>
      </el-form-item>
      <el-form-item label="次数限制">
        <el-select
          :model-value="trigger.once ?? ''"
          placeholder="不限制"
          @update:model-value="(v: any) => optional(trigger, 'once', v)"
        >
          <el-option value="" label="不限制" />
          <el-option value="battle" label="每场战斗一次" />
          <el-option value="run" label="整轮挑战一次" />
        </el-select>
      </el-form-item>
      <el-form-item label="触发条件（可不填）">
        <SmartExprInput
          :model-value="trigger.if"
          mode="battle"
          placeholder="如 not hit.dodged 或 round_no % 2 == 0"
          :params="form.params"
          :stats="meta.stats"
          :stacks="meta.stacks"
          :formulas="formulas"
          @update:model-value="(v) => optional(trigger, 'if', v)"
          @create-formula="formulaDialogOpen = true"
        />
      </el-form-item>
      <el-form-item label="触发概率 % / 表达式（留空为 100% 必触发）">
        <SmartExprInput
          :model-value="trigger.chance"
          mode="battle"
          placeholder="如 35 或 min(80, 20 + self.agi * 0.2)"
          :params="form.params"
          :stats="meta.stats"
          :stacks="meta.stacks"
          :formulas="formulas"
          @update:model-value="(v) => optional(trigger, 'chance', v)"
          @create-formula="formulaDialogOpen = true"
        />
      </el-form-item>
      <el-form-item label="冷却回合">
        <el-input-number v-model="trigger.cooldown" :min="0" :precision="0" />
      </el-form-item>
      <el-form-item label="执行优先级（越小越先执行）">
        <el-input-number v-model="trigger.priority" :precision="0" />
      </el-form-item>
      <el-form-item
        v-if="trigger.on === 'stack_full' || trigger.on === 'stack_gain'"
        label="仅监听指定层数（可不选）"
      >
        <el-select
          :model-value="trigger.stack"
          clearable
          @update:model-value="(v: any) => optional(trigger, 'stack', v)"
        >
          <el-option v-for="s in meta.stacks" :key="s.key" :value="s.key" :label="s.name" />
        </el-select>
      </el-form-item>
    </div>
    <ActionList
      v-model="trigger.do"
      :meta="meta"
      :params="form.params"
      :formulas="formulas"
      @create-formula="formulaDialogOpen = true"
    />
  </div>
  <el-button
    size="small"
    type="primary"
    plain
    @click="
      form.triggers.push({
        on: 'after_attack',
        if: 'not hit.dodged',
        cooldown: 0,
        priority: 100,
        do: [{ action: 'damage', target: 'foe', kind: 'magic', value: 'self.atk' }],
      })
    "
  >
    + 添加战斗触发器
  </el-button>

  <FormulaEditDialog
    v-model="formulaDialogOpen"
    :formula="null"
    :all="formulas"
    @saved="onFormulaCreated"
  />
</template>

<style scoped>
.preset-bar {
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
.preset-title {
  font-weight: 600;
  color: var(--el-color-primary);
}
.spacer {
  flex: 1;
}
.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}
.span-full {
  grid-column: 1 / -1;
}
.inline {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 8px 0;
}
.inline > code {
  min-width: 110px;
  padding: 2px 8px;
  background: var(--el-fill-color);
  border-radius: 4px;
}
.block {
  padding: 14px;
  margin: 10px 0;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}
.block-title {
  display: flex;
  justify-content: space-between;
  margin-bottom: 12px;
}
h3 {
  margin-top: 22px;
  font-size: 15px;
}
small {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-weight: normal;
}
@media (max-width: 600px) {
  .grid {
    grid-template-columns: 1fr;
  }
}
</style>
