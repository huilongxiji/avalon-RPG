<script setup lang="ts">
// 装备详情「伤害计算与公式」面板：展示关联的自定义伤害公式、Mermaid 伤害结算流程图、各环节公式及效果内表达式，支持一键就地编辑与新建。
import { computed } from 'vue'
import FormulaBlock from '@/components/FormulaBlock.vue'
import MermaidView from '@/components/MermaidView.vue'
import type { DamageFlow, EffectDetail, FormulaRef } from '@/api/catalog'

const props = defineProps<{
  flows: DamageFlow[]
  formulas: FormulaRef[]
  effects: { where: string; effect: EffectDetail }[]
  canEdit: boolean
  whyNot?: string
}>()

const emit = defineEmits<{
  editFormula: [formula: FormulaRef]
  createFormula: []
  editEffect: [effectId: string]
}>()

const flowFormulaNames = computed(() => new Set(props.flows.flatMap((f) => f.formulas.map((x) => x.name))))
const extraCustomFormulas = computed(() => props.formulas.filter((f) => !flowFormulaNames.value.has(f.name)))
const titles = computed(() => Object.fromEntries(props.formulas.map((f) => [f.name, f.title || f.name])))
</script>

<template>
  <div>
    <div class="top-bar">
      <div class="top-desc">
        在装备抽屉内可直接新建或调整伤害计算公式与效果表达式，保存后立即更新下方流程图并对全服生效。
      </div>
      <el-tooltip :disabled="canEdit" :content="whyNot" placement="top">
        <span>
          <el-button size="small" type="primary" :disabled="!canEdit" @click="emit('createFormula')">
            + 新建伤害计算公式
          </el-button>
        </span>
      </el-tooltip>
    </div>

    <!-- 效果中直接调用的自定义公式 -->
    <section v-if="extraCustomFormulas.length" class="flow custom-section">
      <h3>本装备效果调用的专属/自定义公式</h3>
      <div class="desc">由本装备自带效果或套装档位效果在触发/加成表达式中直接调用。</div>
      <FormulaBlock v-for="r in extraCustomFormulas" :key="r.name" :formula="r" :titles="titles">
        <template #actions>
          <el-button v-if="canEdit" size="small" type="primary" link @click="emit('editFormula', r)">
            修改公式与试算
          </el-button>
        </template>
      </FormulaBlock>
    </section>

    <!-- 效果里的表达式 -->
    <section v-if="effects.some((e) => e.effect.expressions.length)" class="flow">
      <h3>装备与套装效果内的表达式</h3>
      <div class="desc">套装档位与装备自带效果中编写的数值、概率与条件表达式（参数已代入当前值）。</div>
      <div
        v-for="{ where, effect } in effects.filter((e) => e.effect.expressions.length)"
        :key="where + effect.id"
        class="expr-group"
      >
        <div class="expr-head">
          <span>{{ where }} · {{ effect.name }}</span>
          <el-button v-if="canEdit" size="small" type="primary" link @click="emit('editEffect', effect.id)">
            修改此效果表达式
          </el-button>
        </div>
        <div v-for="(x, i) in effect.expressions" :key="i" class="expr">
          <div class="where">{{ x.where }}</div>
          <pre class="code"><code>{{ x.source }}</code></pre>
          <div class="readable">读作：{{ x.readable }}</div>
        </div>
      </div>
    </section>

    <!-- 战斗伤害结算流程图 -->
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="战斗伤害结算顺序：蓝色方框为可编辑公式（显示中文名），圆角框为面板数值，菱形为分支判定。"
      class="hint"
    />
    <section v-for="f in flows" :key="f.title" class="flow">
      <h3>{{ f.title }}</h3>
      <div v-if="f.description" class="desc">{{ f.description }}</div>
      <el-alert
        v-if="f.missing.length"
        type="error"
        :closable="false"
        :title="`规则里缺少这些公式：${f.missing.join('、')}`"
      />
      <MermaidView :source="f.mermaid" />
      <div class="formulas-head">本流程调用的计算公式</div>
      <FormulaBlock v-for="r in f.formulas" :key="r.name" :formula="r" :titles="titles">
        <template #actions>
          <el-button v-if="canEdit" size="small" type="primary" link @click="emit('editFormula', r)">
            修改公式与试算
          </el-button>
        </template>
      </FormulaBlock>
    </section>
  </div>
</template>

<style scoped>
.top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  margin-bottom: 14px;
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}
.top-desc {
  font-size: 12px;
  color: var(--el-text-color-regular);
  line-height: 1.5;
}
.custom-section {
  padding: 12px 14px;
  border: 1px solid var(--el-color-success-light-5);
  background: var(--el-color-success-light-9);
  border-radius: 8px;
}
.hint {
  margin-bottom: 14px;
}
.flow {
  margin-bottom: 26px;
}
.flow h3 {
  margin: 0 0 4px;
  font-size: 16px;
}
.desc {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.formulas-head {
  margin-top: 12px;
  font-weight: 600;
  border-bottom: 1px solid var(--el-border-color);
  padding-bottom: 4px;
}
.expr-group {
  margin-bottom: 14px;
  padding: 10px 12px;
  background: var(--el-fill-color-lighter);
  border-radius: 6px;
}
.expr-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
  margin-bottom: 4px;
}
.expr {
  margin: 6px 0 10px 8px;
}
.where {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.code {
  margin: 4px 0 0;
  padding: 6px 10px;
  background: #1f2430;
  color: #e6e6e6;
  border-radius: 6px;
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 13px;
  white-space: pre-wrap;
  word-break: break-all;
}
.readable {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-regular);
}
</style>
