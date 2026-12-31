<script setup lang="ts">
// 副本与怪物/BOSS 同屏编排工作台：
// 左侧副本导航 + 一键新建副本（含初始怪物向导）；右侧同屏调整副本体力/隐秘概率、遇怪权重占比、怪物面板属性与装备/道具掉落，并附全服怪物总表。
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { showError } from '@/api/edit'
import {
  createDungeonBundle,
  deleteRecord,
  emptyDocument,
  fetchManageMeta,
  fetchRecords,
  saveDungeonMonster,
  saveRecord,
  type ManageMeta,
  type RuleDocument,
  type RuleRecord,
} from '@/api/rulesManage'
import { useRulesStore } from '@/stores/rules'
import DropFields from '@/views/rules/DropFields.vue'
import StatFields from '@/views/rules/StatFields.vue'
import RuleDialog from '@/views/rules/RuleDialog.vue'
import RuleExcelImport from '@/components/RuleExcelImport.vue'

const route = useRoute()
const router = useRouter()
const rules = useRulesStore()

const loading = ref(true)
const error = ref('')
const meta = ref<ManageMeta | null>(null)
const dungeonRecords = ref<RuleRecord[]>([])
const monsterRecords = ref<RuleRecord[]>([])

const viewMode = ref<'dungeon' | 'monsters'>(route.query.tab === 'monsters' ? 'monsters' : 'dungeon')
const dungeonSearch = ref('')
const selectedDungeonId = ref<number | null>(null)

// 当前选中副本的基础属性编辑态
const dungeonForm = reactive({
  id: 1,
  name: '',
  stamina: 5,
  hidden_id: '',
  hidden_rate: 10,
  encounters: [] as { monster_id: string; weight: number }[],
})
const dungeonDirty = ref(false)
const savingDungeon = ref(false)

// 全服怪物总表筛选态
const monsterQuery = ref('')
const monsterFilter = ref<'all' | 'boss' | 'hidden' | 'elite' | 'normal' | 'unassigned'>('all')
const monsterPage = ref(1)

// 1. 副本内一站式新建/编辑/克隆怪物弹窗
const dmOpen = ref(false)
const dmSaving = ref(false)
const dmEditingKey = ref<string | null>(null) // null 表示新建或克隆
const dmWeight = ref(20)
const dmAsHidden = ref(false)
const dmMonster = ref<RuleDocument>({})

// 2. 挂载现有怪物到当前副本弹窗
const attachOpen = ref(false)
const attachMonsterId = ref('')
const attachWeight = ref(20)
const attachAsHidden = ref(false)

// 3. 一键新建副本（含初始怪物）向导弹窗
interface StarterMonsterRow {
  id: string
  name: string
  kind: 'normal' | 'elite' | 'boss' | 'hidden'
  level: number
  hp: number
  atk: number
  defense: number
  agi: number
  coins: number
  exp: number
  weight: number
  dropItem: string
  dropChance: number
}
const bundleOpen = ref(false)
const bundleSaving = ref(false)
const bundleForm = reactive({
  id: 1,
  name: '',
  stamina: 10,
  hidden_rate: 10,
  existingEncounters: [] as { monster_id: string; weight: number }[],
  starters: [] as StarterMonsterRow[],
})

// 4. 通用规则弹窗（用于在全服总表编辑独立怪物，或在怪物弹窗内直接新建怪物技能效果）
const ruleDialogOpen = ref(false)
const ruleDialogCategory = ref<'monsters' | 'effects'>('monsters')
const ruleDialogRecord = ref<RuleRecord | null>(null)
const ruleDialogCopy = ref(false)
const ruleDialogInitial = ref<RuleDocument | null>(null)

const KIND_LABELS: Record<string, string> = { normal: '普通', elite: '精英', boss: 'BOSS', hidden: '隐秘 BOSS' }
const KIND_ORDER: Record<string, number> = { normal: 1, elite: 2, boss: 3, hidden: 4 }
const KIND_TAGS: Record<string, 'info' | 'primary' | 'danger' | 'warning'> = {
  normal: 'info',
  elite: 'primary',
  boss: 'danger',
  hidden: 'warning',
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const [m, dRes, mRes] = await Promise.all([
      fetchManageMeta(),
      fetchRecords('dungeons'),
      fetchRecords('monsters'),
    ])
    meta.value = m
    dungeonRecords.value = [...dRes.records].sort((a, b) => Number(a.data.id) - Number(b.data.id))
    monsterRecords.value = mRes.records
    if (selectedDungeonId.value == null || !dungeonRecords.value.some((d) => Number(d.data.id) === selectedDungeonId.value)) {
      selectedDungeonId.value = dungeonRecords.value.length ? Number(dungeonRecords.value[0]!.data.id) : null
    }
    syncDungeonForm()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await rules.refresh()
  await loadAll()
})

watch(() => rules.revision, loadAll)
watch(
  () => route.query.tab,
  (tab) => {
    if (tab === 'monsters') viewMode.value = 'monsters'
  },
)

function setMode(m: 'dungeon' | 'monsters') {
  viewMode.value = m
  router.replace({ path: '/dungeons', query: m === 'monsters' ? { tab: 'monsters' } : {} })
}

const monsterById = computed(() => {
  const map = new Map<string, RuleRecord>()
  for (const r of monsterRecords.value) map.set(r.key, r)
  return map
})

const monsterDungeonsMap = computed(() => {
  const map = new Map<string, { id: number; name: string; role: string }[]>()
  for (const d of dungeonRecords.value) {
    const did = Number(d.data.id)
    const dname = String(d.data.name)
    for (const e of (d.data.encounters as { monster_id: string; weight: number }[]) || []) {
      const list = map.get(e.monster_id) ?? []
      list.push({ id: did, name: dname, role: `权重 ${e.weight}` })
      map.set(e.monster_id, list)
    }
    if (d.data.hidden_id) {
      const hid = String(d.data.hidden_id)
      const list = map.get(hid) ?? []
      list.push({ id: did, name: dname, role: `隐秘 ${d.data.hidden_rate}%` })
      map.set(hid, list)
    }
  }
  return map
})

const filteredDungeons = computed(() => {
  const q = dungeonSearch.value.trim().toLowerCase()
  if (!q) return dungeonRecords.value
  return dungeonRecords.value.filter(
    (d) => String(d.data.id) === q || d.name.toLowerCase().includes(q) || d.summary.toLowerCase().includes(q),
  )
})

const currentDungeonRecord = computed(
  () => dungeonRecords.value.find((d) => Number(d.data.id) === selectedDungeonId.value) ?? null,
)

function syncDungeonForm() {
  const rec = currentDungeonRecord.value
  if (!rec) return
  dungeonForm.id = Number(rec.data.id)
  dungeonForm.name = String(rec.data.name ?? '')
  dungeonForm.stamina = Number(rec.data.stamina ?? 5)
  dungeonForm.hidden_id = String(rec.data.hidden_id ?? '')
  dungeonForm.hidden_rate = Number(rec.data.hidden_rate ?? 10)
  dungeonForm.encounters = ((rec.data.encounters as { monster_id: string; weight: number }[]) || []).map((e) => ({
    monster_id: e.monster_id,
    weight: Number(e.weight),
  }))
  dungeonDirty.value = false
}

function selectDungeon(id: number) {
  selectedDungeonId.value = id
  viewMode.value = 'dungeon'
  router.replace({ path: '/dungeons' })
  syncDungeonForm()
}

function markDungeonDirty() {
  dungeonDirty.value = true
}

const totalEncounterWeight = computed(() =>
  dungeonForm.encounters.reduce((sum, e) => sum + Math.max(0, Number(e.weight) || 0), 0),
)

interface DungeonMonsterRow {
  monsterId: string
  record: RuleRecord | null
  isHiddenSlot: boolean
  encounterIndex: number
  weight: number
  sharePct: string
  kind: string
}

const currentDungeonMonsters = computed<DungeonMonsterRow[]>(() => {
  const rows: DungeonMonsterRow[] = []
  const totalW = totalEncounterWeight.value
  dungeonForm.encounters.forEach((enc, idx) => {
    const rec = monsterById.value.get(enc.monster_id) ?? null
    const kind = String(rec?.data.kind ?? 'normal')
    const w = Math.max(0, Number(enc.weight) || 0)
    const pct = totalW > 0 ? ((w / totalW) * 100).toFixed(1) + '%' : '0.0%'
    rows.push({
      monsterId: enc.monster_id,
      record: rec,
      isHiddenSlot: false,
      encounterIndex: idx,
      weight: w,
      sharePct: pct,
      kind,
    })
  })
  if (dungeonForm.hidden_id) {
    const rec = monsterById.value.get(dungeonForm.hidden_id) ?? null
    rows.push({
      monsterId: dungeonForm.hidden_id,
      record: rec,
      isHiddenSlot: true,
      encounterIndex: -1,
      weight: 0,
      sharePct: `战后 ${dungeonForm.hidden_rate}%`,
      kind: String(rec?.data.kind ?? 'hidden'),
    })
  }
  return rows.sort((a, b) => {
    if (a.isHiddenSlot !== b.isHiddenSlot) return a.isHiddenSlot ? 1 : -1
    return (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9)
  })
})

async function saveCurrentDungeon() {
  const rec = currentDungeonRecord.value
  if (!rec) return
  if (!dungeonForm.name.trim()) {
    ElMessage.warning('请填写副本名称')
    return
  }
  savingDungeon.value = true
  try {
    await saveRecord('dungeons', rec.key, 0, rec.hash, {
      id: dungeonForm.id,
      name: dungeonForm.name.trim(),
      stamina: dungeonForm.stamina,
      hidden_id: dungeonForm.hidden_id,
      hidden_rate: dungeonForm.hidden_rate,
      encounters: dungeonForm.encounters,
    })
    ElMessage.success(`副本「${dungeonForm.name}」配置与权重已保存并生效`)
    dungeonDirty.value = false
    await rules.changed()
  } catch (e) {
    await showError(e, '保存副本配置失败')
  } finally {
    savingDungeon.value = false
  }
}

async function deleteCurrentDungeon() {
  const rec = currentDungeonRecord.value
  if (!rec) return
  try {
    await ElMessageBox.confirm(`确定删除副本「${rec.name}」吗？副本内怪物会保留在全服怪物库中。`, '删除副本', {
      type: 'warning',
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await deleteRecord('dungeons', rec, 0)
    ElMessage.success('副本已删除')
    selectedDungeonId.value = null
    await rules.changed()
  } catch (e) {
    await showError(e, '无法删除副本')
  }
}

async function detachMonsterFromDungeon(row: DungeonMonsterRow) {
  if (!row.isHiddenSlot && dungeonForm.encounters.length <= 1) {
    ElMessage.warning('副本至少需要保留 1 只遇怪权重 > 0 的怪物')
    return
  }
  if (row.isHiddenSlot) {
    dungeonForm.hidden_id = ''
  } else {
    dungeonForm.encounters.splice(row.encounterIndex, 1)
  }
  await saveCurrentDungeon()
}

// ---- 在当前副本内新建 / 编辑 / 克隆怪物 ----
function openCreateDungeonMonster(presetKind: 'normal' | 'elite' | 'boss' | 'hidden' = 'normal') {
  if (!meta.value || selectedDungeonId.value == null) return
  const base = emptyDocument('monsters', meta.value)
  const nextIndex = currentDungeonMonsters.value.length + 1
  const maxLv = Math.max(
    1,
    ...currentDungeonMonsters.value.map((r) => Number(r.record?.data.level ?? 1)),
  )
  base.id = `d${selectedDungeonId.value}_${presetKind}_${nextIndex}_${Date.now().toString(36).slice(-3)}`
  base.kind = presetKind
  base.level = presetKind === 'boss' || presetKind === 'hidden' ? maxLv + 2 : maxLv
  base.stats =
    presetKind === 'boss' || presetKind === 'hidden'
      ? { hp: maxLv * 280, atk: maxLv * 16, defense: maxLv * 5, magic_resist: maxLv * 4, agi: maxLv * 3 }
      : presetKind === 'elite'
        ? { hp: maxLv * 150, atk: maxLv * 11, defense: maxLv * 3, agi: maxLv * 2 }
        : { hp: maxLv * 90, atk: maxLv * 8, defense: maxLv * 2, agi: maxLv * 2 }
  base.coins = presetKind === 'boss' ? maxLv * 15 : maxLv * 5
  base.exp = presetKind === 'boss' ? maxLv * 25 : maxLv * 8

  dmEditingKey.value = null
  dmAsHidden.value = presetKind === 'hidden'
  dmWeight.value = presetKind === 'boss' ? 15 : presetKind === 'elite' ? 25 : 60
  dmMonster.value = base
  dmOpen.value = true
}

function openEditDungeonMonster(row: DungeonMonsterRow, asClone = false) {
  if (!row.record) return
  const cloned = JSON.parse(JSON.stringify(row.record.data))
  if (asClone) {
    cloned.id = `${cloned.id}_copy`
    cloned.name = `${cloned.name}·改`
    cloned.no = null
    dmEditingKey.value = null
  } else {
    dmEditingKey.value = row.record.key
  }
  dmAsHidden.value = row.isHiddenSlot || cloned.kind === 'hidden'
  dmWeight.value = row.isHiddenSlot ? 15 : Math.max(1, row.weight)
  dmMonster.value = cloned
  dmOpen.value = true
}

watch(
  () => dmMonster.value.kind,
  (k) => {
    if (k === 'hidden') dmAsHidden.value = true
  },
)

async function submitDungeonMonster() {
  if (selectedDungeonId.value == null) return
  if (!String(dmMonster.value.id ?? '').trim() || !String(dmMonster.value.name ?? '').trim()) {
    ElMessage.warning('请填写怪物代号和名称')
    return
  }
  dmSaving.value = true
  try {
    await saveDungeonMonster(selectedDungeonId.value, dmEditingKey.value, {
      monster: dmMonster.value,
      weight: Math.max(1, dmWeight.value || 10),
      as_hidden: dmAsHidden.value || dmMonster.value.kind === 'hidden',
    })
    ElMessage.success(dmEditingKey.value ? '怪物属性与掉落修改已生效' : '已新建怪物并自动挂载到当前副本')
    dmOpen.value = false
    await rules.changed()
  } catch (e) {
    await showError(e, '保存副本怪物失败')
  } finally {
    dmSaving.value = false
  }
}

// 在怪物弹窗内直接新建怪物技能效果
function openCreateMonsterSkill() {
  ruleDialogCategory.value = 'effects'
  ruleDialogRecord.value = null
  ruleDialogCopy.value = false
  ruleDialogInitial.value = {
    id: `mob_skill_${Date.now().toString(36).slice(-4)}`,
    name: `${dmMonster.value.name || '怪物'}·技能`,
    desc: '',
    params: {},
    static: [],
    auras: [],
    triggers: [],
  }
  ruleDialogOpen.value = true
}

async function onSubRuleSaved(rec: RuleRecord) {
  await rules.changed()
  if (ruleDialogCategory.value === 'effects' && dmOpen.value) {
    const arr: string[] = dmMonster.value.effects ?? []
    if (!arr.includes(rec.key)) dmMonster.value.effects = [...arr, rec.key]
  }
}

// ---- 挂载已有怪物 ----
const attachableMonsters = computed(() => {
  const existing = new Set(dungeonForm.encounters.map((e) => e.monster_id))
  if (dungeonForm.hidden_id) existing.add(dungeonForm.hidden_id)
  return monsterRecords.value.filter((m) => !existing.has(m.key))
})

function openAttachExisting() {
  attachMonsterId.value = ''
  attachWeight.value = 20
  attachAsHidden.value = false
  attachOpen.value = true
}

async function confirmAttachExisting() {
  if (!attachMonsterId.value) {
    ElMessage.warning('请选择要挂载的怪物')
    return
  }
  const mRec = monsterById.value.get(attachMonsterId.value)
  if (attachAsHidden.value || mRec?.data.kind === 'hidden') {
    dungeonForm.hidden_id = attachMonsterId.value
  } else {
    dungeonForm.encounters.push({ monster_id: attachMonsterId.value, weight: Math.max(1, attachWeight.value) })
  }
  attachOpen.value = false
  await saveCurrentDungeon()
}

// ---- 一键新建副本（含初始怪物向导） ----
function makeStarterRow(
  dungeonId: number,
  idx: number,
  kind: 'normal' | 'elite' | 'boss' | 'hidden',
  baseLv: number,
): StarterMonsterRow {
  const isBoss = kind === 'boss' || kind === 'hidden'
  const lv = isBoss ? baseLv + 5 : baseLv
  return {
    id: `d${dungeonId}_${kind}_${idx}`,
    name: isBoss ? `新副本守关领主` : `新副本巡逻怪 ${idx}`,
    kind,
    level: lv,
    hp: isBoss ? lv * 300 : lv * 100,
    atk: isBoss ? lv * 18 : lv * 9,
    defense: isBoss ? lv * 6 : lv * 3,
    agi: lv * 2,
    coins: isBoss ? lv * 20 : lv * 6,
    exp: isBoss ? lv * 30 : lv * 10,
    weight: isBoss ? 25 : 75,
    dropItem: '',
    dropChance: isBoss ? 15 : 5,
  }
}

function openCreateDungeonWizard() {
  const nextId = meta.value?.next_ids.dungeons ?? dungeonRecords.value.length + 1
  const suggestedLv = Math.max(10, nextId * 10)
  bundleForm.id = nextId
  bundleForm.name = ''
  bundleForm.stamina = 10
  bundleForm.hidden_rate = 10
  bundleForm.existingEncounters = []
  bundleForm.starters = [
    makeStarterRow(nextId, 1, 'normal', suggestedLv),
    makeStarterRow(nextId, 2, 'boss', suggestedLv),
  ]
  bundleOpen.value = true
}

function addStarterRow(kind: 'normal' | 'elite' | 'boss' | 'hidden') {
  bundleForm.starters.push(
    makeStarterRow(bundleForm.id, bundleForm.starters.length + 1, kind, Math.max(10, bundleForm.id * 10)),
  )
}

async function submitCreateDungeonBundle() {
  if (!bundleForm.name.trim()) {
    ElMessage.warning('请填写新副本名称')
    return
  }
  const hasPositiveEncounter =
    bundleForm.existingEncounters.some((e) => e.monster_id && e.weight > 0) ||
    bundleForm.starters.some((s) => s.kind !== 'hidden' && s.weight > 0)
  if (!hasPositiveEncounter) {
    ElMessage.warning('新副本至少需要 1 只非隐秘初始怪物（可直接填写下方初始怪或勾选已有怪物）')
    return
  }
  bundleSaving.value = true
  try {
    const newMonsters = bundleForm.starters.map((s) => ({
      id: s.id.trim(),
      name: s.name.trim(),
      kind: s.kind,
      level: s.level,
      no: null,
      stats: { hp: s.hp, atk: s.atk, defense: s.defense, agi: s.agi },
      coins: s.coins,
      exp: s.exp,
      rewards: s.dropItem ? [{ name: s.dropItem, chance: s.dropChance }] : [],
      prop_rewards: [],
      info_rewards: s.dropItem && s.kind === 'boss' ? [s.dropItem] : [],
      effects: [],
      weight: s.weight,
    }))
    const created = await createDungeonBundle({
      dungeon: {
        id: bundleForm.id,
        name: bundleForm.name.trim(),
        stamina: bundleForm.stamina,
        hidden_id: '',
        hidden_rate: bundleForm.hidden_rate,
        encounters: bundleForm.existingEncounters.filter((e) => e.monster_id),
      },
      new_monsters: newMonsters,
    })
    const createdId = Number(created.data.id)
    bundleOpen.value = false
    selectedDungeonId.value = createdId
    viewMode.value = 'dungeon'
    ElMessage.success(`已成功创建新副本「#${createdId} ${created.name}」及 ${newMonsters.length} 只初始怪物！`)
    await rules.changed()
  } catch (e) {
    await showError(e, '创建新副本失败')
  } finally {
    bundleSaving.value = false
  }
}

// ---- 全服怪物总表逻辑 ----
const monsterCounts = computed(() => {
  const c = { all: monsterRecords.value.length, boss: 0, hidden: 0, elite: 0, normal: 0, unassigned: 0 }
  for (const r of monsterRecords.value) {
    const k = String(r.data.kind ?? 'normal') as 'boss' | 'hidden' | 'elite' | 'normal'
    if (k in c) c[k]++
    if (!monsterDungeonsMap.value.has(r.key)) c.unassigned++
  }
  return c
})

const filteredAllMonsters = computed(() => {
  const q = monsterQuery.value.trim().toLowerCase()
  return monsterRecords.value.filter((r) => {
    if (monsterFilter.value === 'unassigned') {
      if (monsterDungeonsMap.value.has(r.key)) return false
    } else if (monsterFilter.value !== 'all' && r.data.kind !== monsterFilter.value) {
      return false
    }
    if (!q) return true
    const drops = ((r.data.rewards as { name: string }[]) || []).map((x) => x.name).join(' ')
    return `${r.key} ${r.name} ${r.summary} ${drops}`.toLowerCase().includes(q)
  })
})

const pagedMonsters = computed(() =>
  filteredAllMonsters.value.slice((monsterPage.value - 1) * 20, monsterPage.value * 20),
)

function openGlobalMonsterDialog(rec: RuleRecord | null, copy = false) {
  ruleDialogCategory.value = 'monsters'
  ruleDialogRecord.value = rec
  ruleDialogCopy.value = copy
  ruleDialogInitial.value = null
  ruleDialogOpen.value = true
}

async function removeGlobalMonster(rec: RuleRecord) {
  try {
    await ElMessageBox.confirm(`确定永久删除怪物「${rec.name}」吗？`, '删除怪物', {
      type: 'warning',
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await deleteRecord('monsters', rec, 0)
    ElMessage.success('怪物已删除')
    await rules.changed()
  } catch (e) {
    await showError(e, '无法删除怪物')
  }
}

function effectName(id: string): string {
  return meta.value?.effects.find((e) => e.key === id)?.name ?? id
}
</script>

<template>
  <div class="workbench">
    <!-- 左侧副本与模式导航栏 -->
    <aside class="sidebar">
      <el-radio-group
        :model-value="viewMode"
        size="small"
        class="mode-switch"
        @update:model-value="(v: any) => setMode(v)"
      >
        <el-radio-button value="dungeon">按副本同屏编排</el-radio-button>
        <el-radio-button value="monsters">全服怪物总表 ({{ monsterCounts.all }})</el-radio-button>
      </el-radio-group>

      <el-button
        type="primary"
        class="new-dungeon-btn"
        :disabled="!rules.canEdit"
        @click="openCreateDungeonWizard"
      >
        + 新建副本（向导）
      </el-button>

      <el-input v-model="dungeonSearch" size="small" clearable placeholder="搜索副本名称或编号" />

      <div class="dungeon-list">
        <div
          v-for="d in filteredDungeons"
          :key="d.key"
          class="dungeon-item"
          :class="{ active: viewMode === 'dungeon' && Number(d.data.id) === selectedDungeonId }"
          @click="selectDungeon(Number(d.data.id))"
        >
          <div class="d-top">
            <span class="d-id">#{{ d.data.id }}</span>
            <span class="d-name">{{ d.name }}</span>
            <el-tag v-if="d.data.hidden_id" size="small" type="warning" effect="plain">含隐秘</el-tag>
          </div>
          <div class="d-sub">
            <span>体力 {{ d.data.stamina }}</span>
            <span>· 遇怪 {{ (d.data.encounters || []).length }} 种</span>
          </div>
        </div>
      </div>
    </aside>

    <!-- 右侧主工作台 -->
    <main class="main-pane">
      <el-skeleton v-if="loading" :rows="10" animated />
      <el-result v-else-if="error" icon="error" title="读取副本与怪物失败" :sub-title="error" />

      <!-- 模式 A：按副本同屏编排怪物 / BOSS / 权重 / 掉落 -->
      <template v-else-if="viewMode === 'dungeon'">
        <el-empty v-if="!currentDungeonRecord" description="请在左侧选择一个副本或点击「+ 新建副本」" />
        <template v-else>
          <!-- 1. 副本基础信息卡片 -->
          <el-card shadow="never" class="dungeon-head-card">
            <div class="dh-row">
              <div class="dh-title">
                <span class="badge">#{{ dungeonForm.id }}</span>
                <el-input
                  v-model="dungeonForm.name"
                  :disabled="!rules.canEdit"
                  style="width: 210px; font-weight: 600"
                  @input="markDungeonDirty"
                />
              </div>
              <div class="dh-field">
                <span>消耗体力</span>
                <el-input-number
                  v-model="dungeonForm.stamina"
                  :min="0"
                  :precision="0"
                  size="small"
                  :disabled="!rules.canEdit"
                  @change="markDungeonDirty"
                />
              </div>
              <div class="dh-field">
                <span>隐秘怪触发率(%)</span>
                <el-input-number
                  v-model="dungeonForm.hidden_rate"
                  :min="0"
                  :max="100"
                  :precision="0"
                  size="small"
                  :disabled="!rules.canEdit"
                  @change="markDungeonDirty"
                />
              </div>
              <span class="spacer" />
              <el-button
                type="primary"
                size="small"
                :loading="savingDungeon"
                :disabled="!rules.canEdit || !dungeonDirty"
                @click="saveCurrentDungeon"
              >
                {{ dungeonDirty ? '保存副本与权重改动' : '已实时生效' }}
              </el-button>
              <el-tooltip
                :disabled="!currentDungeonRecord.references.length"
                :content="currentDungeonRecord.references.join('；')"
              >
                <span>
                  <el-button
                    type="danger"
                    plain
                    size="small"
                    :disabled="!rules.canEdit || !!currentDungeonRecord.references.length"
                    @click="deleteCurrentDungeon"
                  >
                    删除副本
                  </el-button>
                </span>
              </el-tooltip>
            </div>
          </el-card>

          <!-- 2. 本副本怪物、BOSS、遇怪权重与掉落同屏矩阵 -->
          <div class="section-bar">
            <div>
              <h3>本副本怪物 / BOSS / 掉落编排 ({{ currentDungeonMonsters.length }})</h3>
              <span class="muted">
                可直接在表格内调整遇怪相对权重（右侧自动换算刷新概率%），或一键在本副本内新建普通怪、精英、守关 BOSS 与隐秘 BOSS。
              </span>
            </div>
            <div v-if="rules.canEdit" class="section-actions">
              <el-button size="small" type="primary" @click="openCreateDungeonMonster('normal')">
                + 新建普通/精英怪
              </el-button>
              <el-button size="small" type="danger" plain @click="openCreateDungeonMonster('boss')">
                + 新建本副本 BOSS
              </el-button>
              <el-button size="small" type="warning" plain @click="openCreateDungeonMonster('hidden')">
                + 设置/新建隐秘 BOSS
              </el-button>
              <el-button size="small" plain @click="openAttachExisting">
                挂载已有怪物
              </el-button>
            </div>
          </div>

          <el-table :data="currentDungeonMonsters" row-key="monsterId" border stripe size="small">
            <el-table-column label="定位 / 等级" width="135">
              <template #default="{ row }">
                <el-tag size="small" :type="KIND_TAGS[row.kind] ?? 'info'">
                  {{ row.isHiddenSlot ? '隐秘槽位' : (KIND_LABELS[row.kind] ?? row.kind) }}
                </el-tag>
                <span class="lv-text">Lv.{{ row.record?.data.level ?? '?' }}</span>
              </template>
            </el-table-column>

            <el-table-column label="怪物名称 / 代号" min-width="155">
              <template #default="{ row }">
                <div class="m-name">{{ row.record?.name ?? row.monsterId }}</div>
                <code class="m-id">{{ row.monsterId }}</code>
              </template>
            </el-table-column>

            <el-table-column label="核心战斗面板 & 技能" min-width="230">
              <template #default="{ row }">
                <template v-if="row.record">
                  <div class="stat-line">
                    <span>HP <b>{{ row.record.data.stats?.hp ?? 0 }}</b></span>
                    <span>攻 <b>{{ row.record.data.stats?.atk ?? 0 }}</b></span>
                    <span v-if="row.record.data.stats?.defense">防 {{ row.record.data.stats.defense }}</span>
                    <span v-if="row.record.data.stats?.magic_resist">法抗 {{ row.record.data.stats.magic_resist }}</span>
                    <span v-if="row.record.data.stats?.agi">敏 {{ row.record.data.stats.agi }}</span>
                  </div>
                  <div v-if="row.record.data.effects?.length" class="tag-wrap">
                    <el-tag v-for="ef in row.record.data.effects" :key="ef" size="small" effect="plain">
                      技：{{ effectName(ef) }}
                    </el-tag>
                  </div>
                </template>
              </template>
            </el-table-column>

            <el-table-column label="遇怪权重 & 占比" width="185">
              <template #default="{ row }">
                <template v-if="row.isHiddenSlot">
                  <el-tag type="warning" size="small" effect="plain">{{ row.sharePct }}</el-tag>
                </template>
                <div v-else class="weight-cell">
                  <el-input-number
                    v-model="dungeonForm.encounters[row.encounterIndex]!.weight"
                    size="small"
                    :min="1"
                    :max="10000"
                    :controls="false"
                    :disabled="!rules.canEdit"
                    style="width: 72px"
                    @change="markDungeonDirty"
                  />
                  <span class="pct-badge">{{ row.sharePct }}</span>
                </div>
              </template>
            </el-table-column>

            <el-table-column label="装备与道具掉落" min-width="240">
              <template #default="{ row }">
                <template v-if="row.record">
                  <div class="tag-wrap">
                    <el-tag
                      v-for="(rw, idx) in row.record.data.rewards || []"
                      :key="'eq-' + idx"
                      size="small"
                      type="success"
                      effect="plain"
                    >
                      {{ rw.name }} {{ rw.chance }}%
                    </el-tag>
                    <el-tag
                      v-for="(pr, idx) in row.record.data.prop_rewards || []"
                      :key="'pr-' + idx"
                      size="small"
                      type="info"
                      effect="plain"
                    >
                      [道具] {{ pr.name }} {{ pr.chance }}%
                    </el-tag>
                    <span
                      v-if="!(row.record.data.rewards?.length || row.record.data.prop_rewards?.length)"
                      class="muted"
                    >
                      暂无掉落（点击编辑配置）
                    </span>
                  </div>
                </template>
              </template>
            </el-table-column>

            <el-table-column label="操作" width="190" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="row.record"
                  link
                  type="primary"
                  size="small"
                  :disabled="!rules.canEdit"
                  @click="openEditDungeonMonster(row, false)"
                >
                  改数值/掉落
                </el-button>
                <el-button
                  v-if="row.record"
                  link
                  type="primary"
                  size="small"
                  :disabled="!rules.canEdit"
                  @click="openEditDungeonMonster(row, true)"
                >
                  克隆
                </el-button>
                <el-button
                  link
                  type="danger"
                  size="small"
                  :disabled="!rules.canEdit"
                  @click="detachMonsterFromDungeon(row)"
                >
                  移出
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </template>
      </template>

      <!-- 模式 B：全服怪物 / BOSS 总表（含未分配副本游离怪检查） -->
      <template v-else>
        <div class="section-bar">
          <div>
            <h3>全服怪物与 BOSS 总表</h3>
            <span class="muted">支持按种类、掉落装备名称筛选或排查未分配到任何副本的游离怪物。</span>
          </div>
          <div class="monster-actions">
            <RuleExcelImport category="monsters" size="small" :disabled="!rules.canEdit" @saved="rules.changed()" />
            <el-button type="primary" size="small" :disabled="!rules.canEdit" @click="openGlobalMonsterDialog(null)">
              + 新建独立怪物
            </el-button>
          </div>
        </div>

        <div class="monster-toolbar">
          <el-input
            v-model="monsterQuery"
            clearable
            placeholder="搜索怪物名称、代号或掉落装备名"
            style="width: 280px"
            @input="monsterPage = 1"
          />
          <el-radio-group v-model="monsterFilter" size="small" @change="monsterPage = 1">
            <el-radio-button value="all">全部 ({{ monsterCounts.all }})</el-radio-button>
            <el-radio-button value="boss">BOSS ({{ monsterCounts.boss }})</el-radio-button>
            <el-radio-button value="hidden">隐秘 ({{ monsterCounts.hidden }})</el-radio-button>
            <el-radio-button value="elite">精英 ({{ monsterCounts.elite }})</el-radio-button>
            <el-radio-button value="normal">普通 ({{ monsterCounts.normal }})</el-radio-button>
            <el-radio-button value="unassigned">未分配副本 ({{ monsterCounts.unassigned }})</el-radio-button>
          </el-radio-group>
        </div>

        <el-table :data="pagedMonsters" row-key="key" size="small" stripe border>
          <el-table-column prop="key" label="怪物代号" width="150" show-overflow-tooltip />
          <el-table-column prop="name" label="名称" width="150" show-overflow-tooltip />
          <el-table-column label="种类 / 等级" width="130">
            <template #default="{ row }">
              <el-tag size="small" :type="KIND_TAGS[String(row.data.kind)] ?? 'info'">
                {{ KIND_LABELS[String(row.data.kind)] ?? row.data.kind }}
              </el-tag>
              <span class="lv-text">Lv.{{ row.data.level }}</span>
            </template>
          </el-table-column>
          <el-table-column label="所属副本" min-width="180">
            <template #default="{ row }">
              <div v-if="monsterDungeonsMap.get(row.key)?.length" class="tag-wrap">
                <el-tag
                  v-for="d in monsterDungeonsMap.get(row.key)"
                  :key="d.id + d.role"
                  size="small"
                  effect="plain"
                  class="clickable"
                  @click="selectDungeon(d.id)"
                >
                  #{{ d.id }} {{ d.name }} ({{ d.role }})
                </el-tag>
              </div>
              <span v-else class="muted">未分配副本</span>
            </template>
          </el-table-column>
          <el-table-column prop="summary" label="面板与掉落摘要" min-width="260" show-overflow-tooltip />
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openGlobalMonsterDialog(row, false)">
                {{ rules.canEdit ? '编辑' : '查看' }}
              </el-button>
              <template v-if="rules.canEdit">
                <el-button link type="primary" size="small" @click="openGlobalMonsterDialog(row, true)">
                  克隆
                </el-button>
                <el-tooltip
                  :disabled="!row.protected_reason && !row.references.length"
                  :content="row.protected_reason || row.references.join('；')"
                >
                  <span>
                    <el-button
                      link
                      type="danger"
                      size="small"
                      :disabled="!!row.protected_reason || !!row.references.length"
                      @click="removeGlobalMonster(row)"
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
          v-model:current-page="monsterPage"
          class="pagination"
          :total="filteredAllMonsters.length"
          :page-size="20"
          layout="total, prev, pager, next"
        />
      </template>
    </main>

    <!-- 弹窗 1：本副本怪物 / BOSS 属性与掉落一站式编辑器 -->
    <el-dialog
      v-model="dmOpen"
      :title="
        dmEditingKey
          ? `编辑副本怪物：${dmMonster.name}`
          : `在「${dungeonForm.name}」中新建怪物 / BOSS`
      "
      width="min(920px, 95vw)"
      top="3vh"
      append-to-body
      destroy-on-close
    >
      <el-form v-if="meta" label-position="top" :disabled="dmSaving">
        <div class="dm-grid-4">
          <el-form-item label="怪物代号（英文/下划线）" required>
            <el-input v-model="dmMonster.id" :disabled="!!dmEditingKey" maxlength="64" />
          </el-form-item>
          <el-form-item label="怪物中文名称" required>
            <el-input v-model="dmMonster.name" maxlength="64" placeholder="如：熔火巨龙" />
          </el-form-item>
          <el-form-item label="怪物定位">
            <el-select v-model="dmMonster.kind">
              <el-option v-for="(label, k) in meta.kinds" :key="k" :value="k" :label="label" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="!dmAsHidden && dmMonster.kind !== 'hidden'" label="本副本遇怪权重">
            <el-input-number v-model="dmWeight" :min="1" :max="10000" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item v-else label="槽位说明">
            <el-tag type="warning">挂载为本副本隐秘 BOSS</el-tag>
          </el-form-item>
        </div>

        <div class="dm-grid-4">
          <el-form-item label="等级">
            <el-input-number v-model="dmMonster.level" :min="1" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item label="击败金币奖励">
            <el-input-number v-model="dmMonster.coins" :min="0" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item label="击败经验奖励">
            <el-input-number v-model="dmMonster.exp" :min="0" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item label="图鉴编号（可留空）">
            <el-input-number v-model="dmMonster.no" :min="0" :precision="0" :value-on-clear="null" style="width: 100%" />
          </el-form-item>
        </div>

        <h4>战斗面板属性</h4>
        <StatFields v-model="dmMonster.stats" :stats="meta.stats" />

        <div class="skill-head">
          <h4>怪物战斗技能 / 被动效果</h4>
          <el-button size="small" type="primary" plain @click="openCreateMonsterSkill">
            + 直接新建怪物专属技能效果
          </el-button>
        </div>
        <el-select
          v-model="dmMonster.effects"
          multiple
          filterable
          placeholder="选择怪物携带的战斗技能效果（可多选）"
          style="width: 100%; margin-bottom: 14px"
        >
          <el-option v-for="e in meta.effects" :key="e.key" :value="e.key" :label="`${e.name} (${e.key})`" />
        </el-select>

        <DropFields v-model="dmMonster" :meta="meta" />
      </el-form>
      <template #footer>
        <el-button @click="dmOpen = false">取消</el-button>
        <el-button type="primary" :loading="dmSaving" @click="submitDungeonMonster">
          保存怪物并同步更新本副本
        </el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 2：挂载已有怪物到当前副本 -->
    <el-dialog v-model="attachOpen" title="将已有怪物挂载到当前副本" width="500px" append-to-body>
      <el-form label-width="110px">
        <el-form-item label="选择已有怪物" required>
          <el-select v-model="attachMonsterId" filterable placeholder="搜索全服怪物" style="width: 100%">
            <el-option
              v-for="m in attachableMonsters"
              :key="m.key"
              :value="m.key"
              :label="`${m.name} (${KIND_LABELS[String(m.data.kind)] ?? m.data.kind} · Lv.${m.data.level})`"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="设为隐秘 BOSS">
          <el-switch v-model="attachAsHidden" />
        </el-form-item>
        <el-form-item v-if="!attachAsHidden" label="遇怪权重">
          <el-input-number v-model="attachWeight" :min="1" :max="10000" :precision="0" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="attachOpen = false">取消</el-button>
        <el-button type="primary" @click="confirmAttachExisting">挂载并立即生效</el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 3：一键新建副本（含初始怪物）向导 -->
    <el-dialog
      v-model="bundleOpen"
      title="新建副本向导（一站式创建副本与初始怪物/BOSS）"
      width="min(980px, 96vw)"
      top="4vh"
      append-to-body
      destroy-on-close
    >
      <el-form label-position="top" :disabled="bundleSaving">
        <div class="dm-grid-4">
          <el-form-item label="新副本编号" required>
            <el-input-number v-model="bundleForm.id" :min="1" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item label="新副本名称" required>
            <el-input v-model="bundleForm.name" maxlength="64" placeholder="如：星界圣殿" />
          </el-form-item>
          <el-form-item label="挑战消耗体力">
            <el-input-number v-model="bundleForm.stamina" :min="0" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item label="隐秘 BOSS 触发率(%)">
            <el-input-number v-model="bundleForm.hidden_rate" :min="0" :max="100" :precision="0" style="width: 100%" />
          </el-form-item>
        </div>

        <div class="skill-head">
          <h4>同步创建本副本初始怪物（已预填普通怪 + 守关 BOSS 模板，可直接调整数值或选掉落装备）</h4>
          <div style="display: flex; gap: 6px">
            <el-button size="small" plain @click="addStarterRow('normal')">+ 加普通怪</el-button>
            <el-button size="small" plain @click="addStarterRow('elite')">+ 加精英怪</el-button>
            <el-button size="small" type="danger" plain @click="addStarterRow('boss')">+ 加 BOSS</el-button>
            <el-button size="small" type="warning" plain @click="addStarterRow('hidden')">+ 加隐秘怪</el-button>
          </div>
        </div>

        <div v-for="(s, idx) in bundleForm.starters" :key="idx" class="starter-card">
          <div class="starter-row">
            <el-select v-model="s.kind" size="small" style="width: 110px">
              <el-option value="normal" label="普通怪" />
              <el-option value="elite" label="精英怪" />
              <el-option value="boss" label="守关 BOSS" />
              <el-option value="hidden" label="隐秘 BOSS" />
            </el-select>
            <el-input v-model="s.id" size="small" placeholder="怪物代号" style="width: 150px" />
            <el-input v-model="s.name" size="small" placeholder="怪物中文名" style="width: 150px" />
            <span class="mini-lbl">Lv</span>
            <el-input-number v-model="s.level" size="small" :min="1" :controls="false" style="width: 64px" />
            <span class="mini-lbl">HP</span>
            <el-input-number v-model="s.hp" size="small" :min="1" :controls="false" style="width: 88px" />
            <span class="mini-lbl">攻</span>
            <el-input-number v-model="s.atk" size="small" :min="1" :controls="false" style="width: 76px" />
            <template v-if="s.kind !== 'hidden'">
              <span class="mini-lbl">权重</span>
              <el-input-number v-model="s.weight" size="small" :min="1" :controls="false" style="width: 66px" />
            </template>
            <el-select
              v-if="meta"
              v-model="s.dropItem"
              size="small"
              clearable
              filterable
              placeholder="可选主掉落装备"
              style="flex: 1; min-width: 140px"
            >
              <el-option v-for="it in meta.items" :key="it.key" :value="it.key" :label="it.name" />
            </el-select>
            <template v-if="s.dropItem">
              <el-input-number v-model="s.dropChance" size="small" :min="0.01" :max="100" :controls="false" style="width: 64px" />
              <span class="mini-lbl">%</span>
            </template>
            <el-button link type="danger" size="small" @click="bundleForm.starters.splice(idx, 1)">移除</el-button>
          </div>
        </div>
        <p class="muted" style="margin-top: 8px">
          创建成功后会自动进入该副本编排面板，可随时继续补充更多装备/道具掉落、战斗技能或额外怪物。
        </p>
      </el-form>
      <template #footer>
        <el-button @click="bundleOpen = false">取消</el-button>
        <el-button type="primary" :loading="bundleSaving" @click="submitCreateDungeonBundle">
          立即创建副本与初始怪物
        </el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 4：通用规则弹窗（全服怪物编辑 / 怪物专属技能新建） -->
    <RuleDialog
      v-model="ruleDialogOpen"
      :category="ruleDialogCategory"
      :record="ruleDialogRecord"
      :copy="ruleDialogCopy"
      :readonly="!rules.canEdit"
      :initial-data="ruleDialogInitial"
      @saved-record="onSubRuleSaved"
    />
  </div>
</template>

<style scoped>
.monster-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.workbench {
  display: flex;
  gap: 18px;
  align-items: flex-start;
}
.sidebar {
  width: 270px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  position: sticky;
  top: 0;
}
.mode-switch {
  display: flex;
}
.mode-switch :deep(.el-radio-button) {
  flex: 1;
}
.mode-switch :deep(.el-radio-button__inner) {
  width: 100%;
  padding-inline: 6px;
}
.new-dungeon-btn {
  width: 100%;
}
.dungeon-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: calc(100vh - 210px);
  overflow-y: auto;
  padding-right: 2px;
}
.dungeon-item {
  padding: 9px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  cursor: pointer;
  background: var(--el-bg-color);
  transition: all 0.15s;
}
.dungeon-item:hover {
  border-color: var(--el-color-primary-light-5);
}
.dungeon-item.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
.d-top {
  display: flex;
  align-items: center;
  gap: 6px;
}
.d-id {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-family: ui-monospace, monospace;
}
.d-name {
  font-weight: 600;
  font-size: 14px;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.d-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.main-pane {
  flex: 1;
  min-width: 0;
}
.dungeon-head-card {
  margin-bottom: 16px;
}
.dh-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
}
.dh-title {
  display: flex;
  align-items: center;
  gap: 8px;
}
.badge {
  font-weight: 700;
  font-size: 16px;
  color: var(--el-color-primary);
}
.dh-field {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}
.spacer {
  flex: 1;
}
.section-bar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}
.section-bar h3 {
  margin: 0 0 4px;
  font-size: 17px;
}
.section-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.lv-text {
  margin-left: 6px;
  font-size: 12px;
  color: var(--el-text-color-regular);
}
.m-name {
  font-weight: 600;
}
.m-id {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}
.stat-line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
}
.tag-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}
.weight-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}
.pct-badge {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-color-primary);
}
.monster-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}
.pagination {
  justify-content: flex-end;
  margin-top: 14px;
}
.clickable {
  cursor: pointer;
}
.dm-grid-4 {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0 14px;
}
.skill-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin: 16px 0 8px;
}
.skill-head h4 {
  margin: 0;
}
h4 {
  margin: 14px 0 8px;
  font-size: 14px;
}
.starter-card {
  padding: 8px 10px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  margin-bottom: 8px;
}
.starter-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.mini-lbl {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
@media (max-width: 860px) {
  .workbench {
    flex-direction: column;
  }
  .sidebar {
    width: 100%;
    position: static;
  }
  .dm-grid-4 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
