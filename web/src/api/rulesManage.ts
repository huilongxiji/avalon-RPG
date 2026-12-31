import { request } from './client'
import type { StatInfo } from './catalog'

export type Category =
  | 'effects'
  | 'sets'
  | 'monsters'
  | 'dungeons'
  | 'drops'
  | 'props'
  | 'recipes'
  | 'prop_recipes'
  | 'stacks'

export type RuleDocument = Record<string, any>

export interface RuleRecord {
  key: string
  name: string
  summary: string
  data: RuleDocument
  hash: string
  references: string[]
  protected_reason: string
}

export interface RuleRecords {
  version_id: number
  draft: boolean
  records: RuleRecord[]
}

export interface Choice {
  key: string
  name: string
  kind?: string
}

export interface RuleCheck {
  ok: boolean
  message: string
  data: RuleDocument
  preview?: { description: string; logic: string[] }
}

export interface ManageMeta {
  version_id: number
  draft: boolean
  stats: StatInfo[]
  effects: Choice[]
  sets: Choice[]
  monsters: Choice[]
  dungeons: Choice[]
  items: Choice[]
  props: Choice[]
  stacks: Choice[]
  triggers: Record<string, string>
  actions: Record<string, string>
  static_ops: Record<string, string>
  battle_ops: Record<string, string>
  kinds: Record<string, string>
  prop_effects: Record<string, string>
  next_ids: Record<string, number>
  schemas: Record<string, RuleDocument>
}

export interface DungeonMonsterResult {
  monster: RuleRecord
  dungeon: RuleRecord
}

export const TITLES: Record<Category, string> = {
  effects: '效果',
  sets: '套装',
  monsters: '怪物',
  dungeons: '副本',
  drops: '掉落',
  props: '道具',
  recipes: '装备配方',
  prop_recipes: '道具配方',
  stacks: '层数',
}

export const HELP: Record<Category, string> = {
  effects: '定义静态加成、持续光环和触发动作（可直接调用自定义伤害公式），再挂载到装备、套装或怪物。',
  sets: '按穿戴件数配置套装档位（如 2 件 / 4 件 / 6 件），每个档位可挂载多个效果。',
  monsters: '配置怪物/BOSS 面板属性、战斗技能效果与击败掉落奖励，保存后立即生效。',
  dungeons: '配置副本体力消耗、遇怪权重和隐秘 BOSS 概率。权重按相对比例抽取，无需凑整 100。',
  drops: '各项掉落概率独立计算，无需合计 100%。归属装备同时用于 BOSS 自选礼盒与分解归属。',
  props: '可删除没有被引用和持有的道具。将鼠标移到删除按钮或引用数量上，查看仍在使用它的记录。',
  recipes: '配置使用背包装备合成新装备的成品、产量和消耗材料。',
  prop_recipes: '配置使用道具仓库材料合成新道具的成品、产量和消耗材料。',
  stacks: '定义战斗中叠加的状态层数、上限、跨场保留及世界 BOSS 免疫规则。',
}

export const fetchRecords = (category: Category, _draft = false) =>
  request<RuleRecords>(`/api/v1/rules/manage/${category}`)

export const fetchManageMeta = (_draft = false) =>
  request<ManageMeta>('/api/v1/rules/manage/meta')

const body = (data: unknown) => ({ body: JSON.stringify(data) })

export const saveRecord = (
  category: Category,
  key: string | null,
  version_id = 0,
  before_hash: string | null = null,
  data: RuleDocument,
) =>
  request<RuleRecord>(
    `/api/v1/rules/manage/${category}${key === null ? '' : `/${encodeURIComponent(key)}`}`,
    { method: key === null ? 'POST' : 'PUT', ...body({ version_id, before_hash, data }) },
  )

export const checkRecord = (
  category: Category,
  key: string | null,
  version_id = 0,
  before_hash: string | null = null,
  data: RuleDocument,
) =>
  request<RuleCheck>(
    `/api/v1/rules/manage/${category}/check${key === null ? '' : `?key=${encodeURIComponent(key)}`}`,
    { method: 'POST', ...body({ version_id, before_hash, data }) },
  )

export const deleteRecord = (category: Category, record: RuleRecord, version_id = 0) =>
  request<null>(`/api/v1/rules/manage/${category}/${encodeURIComponent(record.key)}`, {
    method: 'DELETE',
    ...body({ version_id, before_hash: record.hash }),
  })

export const saveDungeonMonster = (
  dungeonId: number,
  monsterKey: string | null,
  payload: { monster: RuleDocument; weight: number; as_hidden: boolean },
) =>
  request<DungeonMonsterResult>(
    `/api/v1/rules/dungeons/${dungeonId}/monsters${monsterKey ? `/${encodeURIComponent(monsterKey)}` : ''}`,
    { method: monsterKey ? 'PUT' : 'POST', ...body(payload) },
  )

export const createDungeonBundle = (payload: {
  dungeon: RuleDocument
  new_monsters: RuleDocument[]
}) => request<RuleRecord>('/api/v1/rules/dungeons/bundle', { method: 'POST', ...body(payload) })

export function emptyDocument(category: Category, meta: ManageMeta): RuleDocument {
  const id = meta.next_ids[category] ?? 1
  switch (category) {
    case 'effects':
      return { id: '', name: '', desc: '', params: {}, static: [], auras: [], triggers: [] }
    case 'sets':
      return { name: '', tiers: [{ pieces: 2, effects: [] }] }
    case 'monsters':
      return {
        id: '',
        name: '',
        kind: 'normal',
        level: 1,
        no: null,
        stats: { hp: 500, atk: 50, defense: 20, agi: 15 },
        coins: 20,
        exp: 30,
        rewards: [],
        prop_rewards: [],
        info_rewards: [],
        effects: [],
      }
    case 'dungeons':
      return { id, name: '', stamina: 5, hidden_id: '', hidden_rate: 10, encounters: [] }
    case 'drops':
      return { rewards: [], prop_rewards: [], info_rewards: [] }
    case 'props':
      return { id, name: '', category: '道具', effect: 'material', amount: 0, blurb: '', dungeon: '', value: 0 }
    case 'recipes':
    case 'prop_recipes':
      return { id, output: '', quantity: 1, inputs: [] }
    case 'stacks':
      return { key: '', name: '', owner: 'foe', max: null, max_stat: null, carry: false, boss_immune: true }
  }
}
