"""把接口返回排成与旧版官机一样的消息；所有数值直接使用 API 返回值。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from tool.markdown import AtUser, BlueLink, code_card

from ..reply import Button, Reply, card, code, facts, text
from .battle import KINDS, battle_outcome, dungeon_detail, sweep_detail, sweep_slots, tower_detail  # noqa: F401 -- 供流程层取战报

STAT_NAMES = {'hp': '生命', 'atk': '攻击', 'defense': '防御', 'agi': '敏捷', 'mp': '法力', 'crit': '暴击率',
              'dodge': '闪避率', 'crit_dmg': '爆伤', 'penetration': '固定穿透', 'pen_pct': '百分比穿透',
              'dmg_reduce': '免伤', 'hp_pct': '生命加成', 'atk_pct': '攻击加成', 'defense_pct': '防御加成'}
SLOT_LABELS = {'weapon': '武器', 'armor': '护甲', 'bracelet': '手镯', 'necklace': '项链', 'gem': '宝石'}
# 旧版「特殊属性」的写法：名称、正负号、数值、单位
SPECIAL = (('crit', '暴击率', '%'), ('dodge', '闪避率', '%'), ('crit_dmg', '爆伤', '%'), ('penetration', '物理穿透', ''),
           ('pen_pct', '无视防御', '%'), ('dmg_reduce', '免伤', '%'), ('hp_pct', '生命加成', '%'),
           ('atk_pct', '攻击加成', '%'), ('defense_pct', '防御加成', '%'), ('agi_pct', '敏捷加成', '%'),
           ('mp_pct', '法力加成', '%'), ('ignore_magic_resist', '法术穿透', ''), ('ignore_resist_pct', '无视法抗', '%'),
           ('exp_pct', '经验', '%'), ('drop_pct', '装备掉率', '%'), ('dmg_pct', '增伤', '%'))
DAMAGE_LABELS = {'magic': '法术', 'precision': '精准'}
NO_TARGET = '目标还没有角色，请先让对方签到'
ADMIN_TITLES = {'coins': '代币', 'world_coins': '世界币', 'stamina': '体力', 'exp': '经验', 'pity': '保底'}


@dataclass
class Ctx:
    """排版需要的请求信息：指令参数、前缀、调用者。"""
    body: dict = field(default_factory=dict)
    path: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)
    prefix: str = ''
    openid: str = ''


def item_name(name: str, level: int | None = 0) -> str:
    return f'{name} +{level}' if level and name else name


def _int(value) -> int:
    """旧版面板的属性都是整数。"""
    return int(value or 0)


def _num(value) -> str:
    return f'{float(value or 0):g}'


def special_text(item: dict) -> str:
    stats = item.get('stats') or {}
    parts = [f'{label}{"+" if stats[key] > 0 else ""}{_num(stats[key])}{unit}'
             for key, label, unit in SPECIAL if stats.get(key)]
    if item.get('damage_type') in DAMAGE_LABELS:
        parts.append(DAMAGE_LABELS[item['damage_type']])
    return '，'.join(parts)


def _set_lines(data: dict) -> list[str]:
    rows = []
    for entry in data.get('detail', {}).get('sets', []):
        rows.extend(['', '- 套装:' + entry['name']])
        for tier in entry.get('tiers', []):
            rows.extend(f'- [{tier["pieces"]}件套] {e.get("desc") or e["name"]}' for e in tier.get('effects', []))
    return rows


def _equipment(data: dict) -> list[str]:
    item = data['item']
    rows = [f'- {SLOT_LABELS.get(item["slot"], "物品")}：**{item_name(item["name"], data["enhance"])}**',
            f'- 基础价格：**{item["price"]}**',
            f'- 淬炼度：**+{data["temper"]}%**（上限 +{data.get("temper_cap", 10)}%，与强化乘算）',
            f'- 强化：**+{data["enhance"]}**', f'- 下一级花费：**{data.get("next_cost", 0)}**',
            f'- 累计强化：**{data.get("total_cost", 0)}**', f'- 出售返还强化：**{data.get("refund", 0)}**', '',
            '| 属性 | 基础 | 当前 | 强化 |', '| :--- | :---: | :---: | :---: |']
    for key in ('hp', 'atk', 'defense', 'agi', 'mp'):
        base = data.get('base_stats', item.get('stats', {})).get(key, 0)
        rows.append(f'| {STAT_NAMES[key]} | {base:g} | {data["stats"].get(key, 0):g} | {data.get("next_stats", {}).get(key, 0):g} |')
    if special := special_text(item):
        rows.extend(['', f'- 特殊属性：{special}'])
    if data.get('sponsor_features'):
        rows.extend(['', '- 定制功能：', *['- ' + s for s in data['sponsor_features']]])
    rows.extend(_set_lines(data))
    rows.extend('- ' + (e.get('desc') or e['name']) for e in data.get('detail', {}).get('own_effects', []))
    return rows


def _market_equipment(data: dict) -> list[str]:
    item, level = data['item'], data['enhance']
    rows = [f'强化：**+{level}**', f'下一级花费：**{data.get("next_cost", 0)}**',
            f'累计强化：**{data.get("total_cost", 0)}**', f'出售返还强化：**{data.get("refund", 0)}**']
    base_stats = data.get('base_stats', item.get('stats', {}))
    for key in ('hp', 'atk', 'defense', 'agi', 'mp'):
        rows.append(f'{STAT_NAMES[key]}：**{base_stats.get(key, 0):g}** -> **{data["stats"].get(key, 0):g}**')
    if special := special_text(item):
        rows.append(f'特殊属性：{special}')
    rows.extend(f'套装:{entry["name"]}' for entry in data.get('detail', {}).get('sets', []))
    return rows


# ---------------------------------------------------------------- 战斗卡片

def _outcome(name: str, battle: dict) -> str:
    if battle.get('timeout'):
        return '超过回合上限，挑战失败'
    return f'击败了 {name}' if battle.get('won') else f'被 {name} 击败'


def _mark(percent: int) -> str:
    return f'（{"+" if percent >= 0 else ""}{percent}%）'


def item_lines(grant: dict) -> list[str]:
    """发奖明细：掉落、背包满自动出售、未能入包的物品（副本与爬塔共用）。"""
    items = grant.get('items', [])
    dropped = [i for i in items if i.get('ok') and i.get('error') != 'sold']
    sold = [i for i in items if i.get('error') == 'sold']
    lines = ['- 掉落：**' + '、'.join(f'{i["name"]} x{i["quantity"]}' for i in dropped) + '**' if dropped else '- 掉落：无']
    if sold:
        lines.append('- 背包已满，出售：**' + '、'.join(f'{i["name"]} x{i["quantity"]}' for i in sold)
                     + f'**，获得 **{sum(i.get("payout", 0) for i in sold)}**')
    for item in items:
        if item.get('ok') or item.get('error') == 'sold':
            continue
        reason = {'kinds_full': f'背包种类已满（最多 {item.get("max_kinds", grant.get("max_kinds", "?"))} 种）',
                  'stack_full': f'数量上限 {item.get("max_stack", grant.get("max_stack", "?"))}',
                  'unknown': '没有这种道具'}.get(item.get('error'), '无法入包')
        lines.append(f'- {item["name"]} {reason}')
    return lines


def grant_lines(grant: dict | None, exp_pct: int | None = None, coin_pct: int | None = None) -> list[str]:
    if not grant:
        return ['- 奖励发放失败']
    if exp_pct is None:
        head = f'- 获得经验 **{grant["exp"]}** · 获得代币 **{grant["coins"]}**'
    else:
        head = f'- 获得经验 **{grant["exp"]}**{_mark(exp_pct)} · 获得代币 **{grant["coins"]}**{_mark(coin_pct or 0)}'
    lines = [head, f'- 经验 **{grant["current_exp"]}/{grant["exp_to_next"]}** · 代币 **{grant["coin_balance"]}**']
    if grant.get('levels_gained'):
        lines.append(f'- 升级 **+{grant["levels_gained"]}**，当前 **{grant["level"]}** 级')
    return lines + item_lines(grant)


def _step(step: dict) -> list[str]:
    kind = step.get('kind')
    if kind == 'pity_forced':
        return ['- **保底触发**，本次必遇 BOSS，击杀必掉装备']
    if kind == 'pinned':
        return ['- 指定必遇 BOSS 与隐秘']
    if kind == 'gem_boss':
        return ['- 必遇：本次遇到首领']
    if kind == 'charm':
        return [{'cross': f'- 跨界符：挑战选定怪物 {step.get("monster", "")}', 'repeat': '- 锁影符：重复遭遇上次的怪物',
                 'lure': '- 引魔符：强制遭遇该类型怪物'}.get(step.get('charm'), '')]
    if kind == 'fight':
        monster = step['monster']
        lead = {'chain': ['', '- 连战触发，状态保留继续挑战'], 'double': ['', '- 连战符：遭遇第二只怪物']}.get(step.get('role'), [])
        title = f'{KINDS.get(monster["kind"], monster["kind"])} Lv.{monster["level"]} {monster["name"]}'
        return [*lead, f'- 遭遇了 {title}', f'- **{_outcome(monster["name"], step["battle"])}**']
    if kind == 'bless':
        if step.get('active'):
            return ['- 祝福：等级差 -2' + (f'，胜利经验加成 +{step["exp_pct"]}%' if step.get('exp_pct') else '')]
        return [f'- 祝福：胜利经验加成 +{step["exp_pct"]}%']
    if kind == 'explore':
        return ['- 探寻：' + '，'.join(step['bits'])]
    if kind == 'gem_gain':
        bits = [*([f'额外保底值 +{step["pity"]}'] if step.get('pity') else []),
                *([f'体力 +{step["stamina"]}'] if step.get('stamina') else [])]
        return ['- ' + '，'.join(bits)] if bits else []
    if kind == 'boss_progress':
        return [f'- 必遇：**{step["fights"]}/{step["every"]}**']
    if kind == 'grant':
        return grant_lines(step.get('grant'), step.get('exp_pct', 0), step.get('coin_pct', 0))
    if kind == 'hidden_miss':
        return ['- 隐秘气息一闪而过，没有出现']
    if kind == 'hidden_appear':
        appear = '指定必遇' if step.get('pinned') else '隐秘判定通过'
        return ['', f'- {appear}，双方回满，**{step["monster"]["name"]}** 出现了']
    if kind == 'hidden_gem':
        return [f'- 隐秘掉落宝石：保底值 **-{step["cut"]}**']
    return []


def dungeon_card(run: dict) -> str:
    lines = [f'### {run["dungeon"]["name"]}', '', f'- 消耗体力 **{run["stamina"]}** · 剩余 **{run["remaining"]}**']
    for step in run.get('steps', []):
        lines.extend(_step(step))
    lines.append(f'- 保底 **{run["pity"]}/{run["threshold"]}**')
    return '\n'.join(lines)


def sweep_card(run: dict, prefix: str = '') -> str:
    """仅展示后端结算的合计，逐场掉落留在对应战报中。"""
    summary, slots = run['summary'], sweep_slots(run)
    hidden = f'**{summary["hidden_wins"]}/{summary["hidden_fights"]}** 胜' if summary['hidden_fights'] else '未出现'
    lines = [f'### 副本清扫 · {run["dungeon"]["name"]}', '',
             f'- 消耗体力 **{run["stamina"]}** · 剩余 **{run["remaining"]}**',
             f'- 普通 BOSS **{summary["wins"]}/{len(slots)}** 胜 · 隐秘 BOSS {hidden}']
    for slot, fights in slots.items():
        results = [f'{fight["monster"]["name"]} {battle_outcome(fight["battle"])}' for fight in fights]
        lines.append(f'- 第 {slot} 场 ' + ' → 隐秘 '.join(results))
    lines.append(f'- 获得经验 **{summary["exp"]}** · 战斗代币 **{summary["coins"]}**')
    if summary['levels_gained']:
        lines.append(f'- 升级 **+{summary["levels_gained"]}**')
    stored = '、'.join(f'{name} x{count}' for name, count in summary['stored'].items())
    lines.append(f'- 入库 {stored or "无"}')
    if summary['sold']:
        sold = '、'.join(f'{name} x{count}' for name, count in summary['sold'].items())
        lines.append(f'- 自动出售 {sold}，另得 **{summary["sold_coins"]}** 代币')
    lines.extend([f'- 装备保底 **{run["pity"]}**（不变）', '',
                  f'> 发送「{prefix}战报详情 页码」查看第 1～{len(slots)} 场，隐秘战在同一页'])
    return '\n'.join(lines)


def tower_card(data: dict, prefix: str = '') -> str:
    head = (f'- 消耗体力 **{data.get("cost", 0)}** · 剩余 **{data["stamina"]}**' if data.get('paid')
            else f'- 今日第 **{data["used"] + 1}** 次')
    outcome = {'cleared': '**通关**', 'empty': '没有可挑战的怪物'}.get(data['outcome'])
    if outcome is None:
        lost = data.get('lost_at') or {}
        outcome = f'战败于 **{lost.get("id")}.{lost.get("name")}**'
    lines = ['### 爬塔', '', head, f'- {outcome}', *grant_lines(data.get('grant'))]
    if data.get('auto_picks'):
        lines.append('- 上次没选，已自动带出：' + '、'.join(
            f'**{p["dungeon_id"]}.{p["dungeon_name"]} {p["name"]}**' for p in data['auto_picks']))
    lines.extend(pick_lines(data.get('picks') or [], prefix))
    return '\n'.join(lines)


def pick_lines(picks: list[dict], prefix: str) -> list[str]:
    """待选装备：每个副本只能带出 1 件。"""
    if not picks:
        return []
    lines = ['- 待选装备（每个副本只能带出 1 件）：']
    lines.extend(f'- {p["dungeon_id"]}.{p["dungeon_name"]}：' + '、'.join(f'{n}.{name}' for n, name in enumerate(p['items'], 1))
                 for p in picks)
    first = picks[0]
    lines.extend(['', f'> 发送「{prefix}爬塔选择 副本编号 序号」带出一件，例如「{prefix}爬塔选择 {first["dungeon_id"]} 1」；'
                      '不选的话下次爬塔前自动带出价格最高的'])
    return lines


def boss_rewards(rules: dict) -> list[str]:
    if not rules:
        return []
    tiers = [f'{"第1名" if cap == 1 else f"前{cap}名"} {coins}' for cap, coins in rules['reward_tiers']]
    if tiers:
        tiers[0] += '世界币'
    lines = [f'- 每日 **{rules["settle_hour"]}:00** 结算：{"，".join(tiers)}，其余参与者 {rules["participation_coins"]}']
    if rules.get('kill_exp_pct'):
        lines.append(f'- 击杀世界BOSS：获得当前等级经验的 **{rules["kill_exp_pct"]}%**')
    return lines


def boss_card(data: dict) -> str:
    record, rules = data['record'], data.get('rules', {})
    lines = ['### 世界BOSS', '', f'- 造成伤害 **{data["damage"]}**']
    if data.get('boss_max_hp'):
        lines.append(f'- 世界BOSS剩余生命 **{data.get("boss_hp", 0)}/{data["boss_max_hp"]}**（全服共用）')
    if data.get('killed'):
        kill = f'- 你击杀了世界BOSS！获得经验 **+{data.get("kill_exp", 0)}**'
        if data.get('levels_gained'):
            kill += f'，升级 **+{data["levels_gained"]}**'
        lines.append(kill + '；今天不再刷新，明天重生')
    lines.append(f'- 获得普通体力 **+{record["stamina_gained"]}**（当前 **{record["stamina"]}**）')
    if data.get('superuser'):
        lines.append('- 超管挑战：不计次数、无冷却、不计入排行榜，不扣世界BOSS生命')
    elif data.get('after_settle'):
        lines.append(f'- 已过 **{rules.get("settle_hour", 21)}:00** 结算时间，本次伤害不计入排行榜')
    else:
        lines.append(f'- 今日累计伤害 **{record["total_damage"]}**')
    if not data.get('superuser') and 'remaining_attempts' in data:
        lines.extend([f'- 今日剩余挑战次数 **{data["remaining_attempts"]}**', f'- 下次挑战冷却 **{data["cooldown"]}** 秒'])
    return '\n'.join([*lines, '', *boss_rewards(rules)])


def stock_label(row: dict) -> str:
    stock = row.get('stock')
    if stock is None:
        return ''
    return '（售罄）' if stock == 0 else f'（库存 {stock}）'


def world_row(row: dict) -> str:
    price = '免费' if row["price"] == 0 else f'{row["price"]}世界币'
    if row.get('kind') == 'exp':
        return (f'{row["id"]}. 永久副本经验 +{row["pct"]}% {price}{stock_label(row)}'
                f'（已买 {row["bought"]}/{row["limit"]} 次，现有 +{row["exp_pct"]}%，每 {row["levels"]} 级可多买 1 次）')
    return f'{row["id"]}. {row["name"]} {price}{stock_label(row)}'


# ---------------------------------------------------------------- 成功结果

def detail_button(openid: str) -> tuple[Button, ...]:
    return (Button('查看详情', '战报详情', 1, 0, (openid,)),)


def checkin_buttons() -> tuple[Button, ...]:
    return (Button('面板', '面板', 1), Button('背包', '背包', 1))


def render(key: str, data, ctx: Ctx) -> Reply:
    body, prefix = ctx.body, ctx.prefix
    if key == 'checkin':
        if data['already_today']:
            return text('你已经签到过了')
        bonus = data.get('bonus') or {}
        stamina = bonus.get('stamina_total') if bonus.get('stamina_total') is not None else data['stamina']
        pity = bonus.get('pity_total') if bonus.get('pity_total') is not None else data['pity']
        lines = ['### 签到成功', '']
        if data['created']:
            lines.extend(['已创建角色', ''])
        lines.extend([f'- 今日第 **{data["rank"]}** 个签到', f'- 个人签到次数 **{data["count"]}**',
                      f'- 连续签到 **{data["streak"]}** 天', f'- 获得体力 **{data["gained"]}**', f'- 当前体力 **{stamina}**'])
        if data.get('pity_gained'):
            lines.append(f'- 获得保底 **{data["pity_gained"]}**，当前 **{pity}**')
        elif bonus.get('pity_total') is not None:
            lines.append(f'- 当前保底 **{pity}**')
        lines.extend(f'- {line}' for line in bonus.get('lines', []))
        if data.get('owed', 0) > 0:
            lines.append(f'- 还缺 **{data["owed"]}** 天未补，补完后恢复连续天数')
        return card('\n'.join(lines), checkin_buttons())
    if key == 'panel':
        # 旧版排版：五项基础属性「基础（+加成）」，暴击、闪避、免伤三行，不列其他属性
        stats, base = data['stats'], data.get('base_stats', data['stats'])
        lines = [f'等级：{data["level"]}（{data["exp"]}/{data["exp_to_next"]}）']
        for k in ('hp', 'atk', 'defense', 'agi', 'mp'):
            bonus = _int(stats.get(k, 0)) - _int(base.get(k, 0))
            lines.append(f'{STAT_NAMES[k]}：{_int(base.get(k, 0))}' + (f'（{"+" if bonus > 0 else ""}{bonus}）' if bonus else ''))
        lines.extend([f'暴击：{_int(stats.get("crit", 0))}%/{_int(stats.get("crit_dmg", 0))}%',
                      f'闪避率：{_int(stats.get("dodge", 0))}%', f'免伤：{_int(stats.get("dmg_reduce", 0))}%',
                      f'伤害类型：{data["damage_label"]}', f'代币：{data["coins"]}', f'世界币：{data["world_coins"]}',
                      f'普通体力：{data["stamina"]}/{data.get("stamina_cap", "—")}',
                      f'特殊体力：{data["special_stamina"]}', f'保底值：{data["pity"]}'])
        lines.extend(f'{label}：{item_name(data[slot], data[slot + "_enhance"])}' for slot, label in SLOT_LABELS.items())
        if data.get('set_details'):
            lines.extend(['-' * 20, '套装'])
            for entry in data['set_details']:
                lines.append(f'{entry["name"]} {entry["count"]}/{entry["total"]}')
                for tier in entry['tiers']:
                    desc = '；'.join(tier['descriptions'])
                    lines.append(f'[{tier["pieces"]}件套] {desc}（{"已生效" if tier["active"] else "未激活"}）')
        return code('玩家属性', lines)
    if key == 'profile':
        registered = datetime.fromtimestamp(data['created_at']).strftime('%Y-%m-%d %H:%M')
        return code('个人信息', [f'openid：{data["openid"]}', f'user_id：{data["user_id"]}', f'name：{data["name"]}',
                               f'注册时间：{registered}'])
    if key in ('bag', 'sort'):
        lines, last = [], ''
        for row in data['items']:
            label = SLOT_LABELS.get(row.get('slot'), '其他')
            if label != last:
                lines.append(label)
                last = label
            lines.append(f'{row["index"]}：{item_name(row["name"], row["enhance"])} x{row["quantity"]}')
        if not data['items']:
            lines.append('背包是空的')
        hint = (str(BlueLink.fill(prefix + '装备详情 ', label='点击此处')) + '填写序号查询指定装备详情'
                if key == 'bag' else '已按部位分类，部位内按装备编号排序')
        return code(f'{"背包" if key == "bag" else "整理背包"}（{len(data["items"])}/{data["capacity"]}）', lines,
                    before='> ' + hint)
    if key == 'warehouse':
        return code('仓库', [f'{r["slot"]} {r["name"]} x{r["quantity"]}' for r in data]) if data else text('仓库是空的')
    if key in ('equipped', 'bag_detail'):
        title = '装备详情' if key == 'bag_detail' else '查看' + SLOT_LABELS.get(data['item']['slot'], '装备')
        return card('\n'.join([f'### {title}', '', *_equipment(data)]))
    if key == 'equip':
        lines = [f'{SLOT_LABELS[data["slot"]]}：**{item_name(data["name"], data["enhance"])}**']
        if data.get('replaced'):
            lines.append(f'**{item_name(data["replaced"], data.get("replaced_enhance"))}** 已退回背包')
        return facts('装备成功', lines)
    if key == 'unequip':
        return facts('卸下成功', [f'{SLOT_LABELS[data["slot"]]}：**{item_name(data["name"], data["enhance"])}**', '已退回背包'])
    if key == 'enhance':
        slot = SLOT_LABELS[data['slot']]
        shown = item_name(data['name'], data['new_level'])
        steps = data['new_level'] - data['old_level']
        if data.get('failed_at') is not None:
            spent = f'本次花费 **{data["cost"]}**' + (f'，保护符返还 **{data["refund"]}**' if data.get('refund') else '')
            return facts('强化失败', [f'{slot}：**{shown}**',
                                      f'从 +**{data["failed_at"]}** 到 +**{data["failed_at"] + 1}** 失败'
                                      + (f'（此前连续成功 **{steps}** 级）' if steps > 0 else ''),
                                      spent + f'，剩余 **{data["coins"]}**'])
        return facts('强化成功', [f'{slot}：**{shown}**', f'+**{data["old_level"]}** -> +**{data["new_level"]}**',
                                  (f'连续 **{steps}** 级，' if steps > 1 else '') + f'花费 **{data["cost"]}**，剩余 **{data["coins"]}**'])
    if key == 'temper':
        plan = data.get('plan') or {}
        return facts('淬炼成功', [f'{SLOT_LABELS[data["slot"]]}：**{item_name(data["name"], data["enhance"])}**',
                                  f'淬炼提升 **+{data["added"]}%** 基础属性（累计 **+{data["temper"]}%**，上限 +{data.get("temper_cap", 10)}%）',
                                  f'基准强化 +**{plan.get("baseline", 0)}**：消耗 **{plan.get("gem", "")}** x1 + **{data["cost"]}** 代币，剩余 **{data["coins"]}**'])
    if key == 'sell':
        return facts('出售成功', [f'**{item_name(data["name"], data["enhance"])}** x**{data["quantity"]}**',
                                  f'单价 基础 **{data["price"]}** + 强化返还 **{data["refund"]}** = **{data["price"] + data["refund"]}**',
                                  f'合计 **{data["payout"]}**，剩余 **{data["coins"]}**'])
    if key == 'sell_many':
        return facts('批量出售成功', [*[f'**{item_name(i["name"], i["enhance"])}** x**{i["quantity"]}** = **{i["payout"]}**'
                                        for i in data['items']], f'合计 **{data["payout"]}**', f'剩余 **{data["coins"]}**'])
    if key == 'decompose':
        lines = [f'**{item_name(data["name"], data["enhance"])}** x**{data["quantity"]}**']
        if data.get('essence'):
            lines.append(f'获得 **{data["essence"]}** x**{data["quantity"]}**')
        if data.get('pity'):
            lines.append(f'获得保底 **{data["pity"]}**，当前 **{data["pity_total"]}**')
        if data.get('refund'):
            lines.append(f'返还强化 **{data["refund"]}**，剩余代币 **{data["coins"]}**')
        return facts('分解成功', lines)
    if key == 'expand':
        return facts('背包扩容', [f'消耗 **{item_name(data["name"], data["enhance"])}** x**1**',
                                  f'消耗代币 **{data["cost"]}**，剩余 **{data["coins"]}**', f'背包上限 **{data["kinds"]}**'])
    if key == 'recipes':
        rows = [f'{r["id"]}. ' + ' + '.join(f'{v["name"]} x{v["quantity"]}' for v in r['inputs'])
                + f' -> {r["output"]} x{r["quantity"]}' for r in data]
        return code('合成配方', ['合成配方', *rows] if rows else ['无'])
    if key == 'craft':
        lines = ['消耗：**' + ' + '.join(f'{r["name"]} x{r["quantity"]}' for r in data.get('inputs', [])) + '**',
                 f'获得：**{item_name(data["output"], data["enhance"])}** x**{data["quantity"]}**']
        if data.get('refund'):
            lines.append(f'返还强化 **{data["refund"]}**，剩余 **{data["coins"]}**')
        return facts('合成成功', lines)
    if key == 'prop_recipes':
        if not data:
            return text('没有道具配方')
        return code('道具合成', [r['name'] + '：' + '+'.join(f'{v["name"]}*{v["quantity"]}' for v in r['inputs']) for r in data])
    if key == 'prop_craft':
        qty = body.get('quantity', 1)
        return text(f'合成成功，获得{data["name"]}' + (f'x{qty}' if qty > 1 else '') + f'，仓库现有{data["quantity"]}个')
    if key == 'prop_use':
        if data.get('battle'):
            return card(dungeon_card(data['battle']), detail_button(ctx.openid))
        used = f'使用了{data["name"]}' + (f'x{data["quantity"]}' if data.get('quantity', 1) > 1 else '')
        detail = data.get('detail', '')
        if detail.startswith('开出'):
            used += '，' + detail
        return card(f'{used}\n> {data.get("blurb") or detail}')
    if key == 'shop':
        if ctx.query.get('kind') == 'world':
            rows = data['world']
            lines = ['### 商城 世界币', '', f'- 世界币余额 **{data.get("world_coins", 0)}**', '',
                     *[world_row(r) for r in rows]]
            available = [str(r['id']) for r in rows if r.get('stock') != 0
                         and (r.get('kind') != 'exp' or r['bought'] < r['limit'])]
            selection = '|'.join(available) if len(available) <= 10 else '商品编号'
            usage = f'商城 世界币 <{selection}> [数量]' if available else ''
        else:
            rows = data['boxes']
            lines = ['### 商城 土罐', '']
            for r in rows:
                price = '免费' if r['price'] == 0 else f'**{r["price"]}**代币'
                lines.append(f'- 副本{r["id"]} {r.get("dungeon", "")}：{r["name"]} {price}{stock_label(r)}（需 {r["level"]} 级）')
            in_stock = any(r.get('stock') != 0 and r['price'] >= 0 for r in rows)
            usage = '商城 土罐 <副本编号> [数量]' if in_stock else ''
        if not rows:
            lines.append('- 暂无在售商品')
        elif usage:
            lines.extend(['', f'> 用法: {prefix}{usage}'])
        return card('\n'.join(lines), header=False)
    if key == 'shop_buy':
        qty = data.get('purchased_quantity') or body.get('quantity', 1)
        world = body.get('kind') == 'world'
        if data.get('kind') == 'exp':
            return text(f'购买成功，永久副本经验加成×{qty}，现在共 +{data["exp_pct"]}%（已买 {data["bought"]}/{data["limit"]} 次），'
                        f'花费{data["cost"]}世界币，剩余{data["world_coins"]}')
        return text(f'购买成功，获得{data["name"]}×{qty}，仓库现有{data["quantity"]}个，'
                    f'花费{data["cost"]}{"世界币" if world else "代币"}，剩余{data["world_coins" if world else "coins"]}')
    if key == 'redeem':
        return code('兑换成功', [f'{data["name"]} x{data["detail"]}', f'仓库现有 {data["quantity"]}'])
    if key == 'dungeons':
        if not data:
            return text('暂无可挑战的副本')
        lines = [f'- {d["id"]}. {d["name"]} · 普通挑战 {d["stamina"]} 体力' for d in data]
        return card('\n'.join(['### 副本列表', '', *lines, '', f'> 发送「{prefix}副本 编号」挑战副本',
                               f'> 发送「{prefix}清扫 编号」消耗 200 体力挑战 4 场普通 BOSS']))
    if key == 'dungeon_guide':
        rows = [f'{data["id"]}.{data["name"]}  消耗 {data["stamina"]} 体力']
        for m in data['monsters']:
            rows.append(f'  {m["name"]} {KINDS.get(m["kind"], m["kind"]).replace("隐秘", "隐藏")} Lv{m["level"]} '
                        f'权重{m["weight"]} 代币{m["coins"]} 经验{m["exp"]}')
            rows.append('    奖池: ' + '、'.join(f'{name} {chance:g}%' for name, chance in m['pool']))
        return code('副本图鉴', rows)
    if key == 'dungeon':
        return card(dungeon_card(data), detail_button(ctx.openid))
    if key == 'sweep':
        return card(sweep_card(data, prefix), detail_button(ctx.openid))
    if key == 'tower':
        return card(tower_card(data, prefix), detail_button(ctx.openid))
    if key == 'tower_pick':
        if not data.get('name'):
            if not data.get('picks'):
                return text('没有待选的装备')
            return card('\n'.join(['### 爬塔待选装备', '', *pick_lines(data['picks'], prefix)]))
        lines = ['### 爬塔选择', '', f'- 带出 **{data["name"]}**（{data["dungeon_id"]}.{data["dungeon_name"]}），这个副本的其他装备已放弃']
        lines.extend(item_lines(data['grant'])[1:] if data.get('grant') else [])
        lines.extend(pick_lines(data.get('picks') or [], prefix))
        return card('\n'.join(lines))
    if key == 'boss':
        return card(boss_card(data))
    if key == 'rank':
        rows, rules = (data, {}) if isinstance(data, list) else (data['items'], data['rules'])
        lines = ['### 世界排行榜', '']
        lines.extend(f'- 第**{n}**名 {AtUser.of(r["openid"])} 伤害 **{r["damage"]}**' for n, r in enumerate(rows, 1))
        if not rows:
            lines.append('- 今日还没有人挑战')
        return card('\n'.join([*lines, '', *boss_rewards(rules)]))
    if key == 'market':
        rows, rules = (data, {}) if isinstance(data, list) else (data['items'], data['rules'])
        hint = str(BlueLink.fill(prefix + '详情 ', label='点击这里')) + '填写序号来查看指定商品的详情'
        fee = f'- 玩家上架收 **{rules["fee_percent"]}%** 手续费 · 每周最多上架 **{rules["list_limit"]}** 次\n\n' if rules else ''
        listing = []
        for r in rows:
            seller = '系统' if r.get('source') == 'system' else '玩家'
            price = '免费' if r['unit_price'] == 0 else f'单价 {r["unit_price"]}'
            listing.append(f'{r["id"]}：[{seller}] {item_name(r["name"], r["enhance"])} x{r["quantity"]} {price}')
        return card(code_card('市场', listing or ['市场是空的'], before=fee + '> ' + hint),
                    (Button('上架', prefix + '上架 '), Button('下架', prefix + '下架 ')), (Button('购买', prefix + '购买 '),))
    if key == 'market_detail':
        seller = '系统' if data.get('source') == 'system' else '玩家'
        lines = [f'编号 **{data["id"]}**', f'卖家 **{seller}**',
                 f'**{item_name(data["name"], data["enhance"])}** x**{data["quantity"]}**',
                 '免费' if data["unit_price"] == 0 else f'单价 **{data["unit_price"]}**']
        if data.get('equipment') and data['equipment']['item']['slot'] in SLOT_LABELS:
            lines.extend(_market_equipment(data['equipment']))
        return facts('商品详情', lines)
    if key == 'listing':
        return facts('上架成功', [f'编号 **{data["listing_id"]}**', f'**{item_name(data["name"], data["enhance"])}** x**{data["quantity"]}**',
                                  f'单价 **{data["unit_price"]}**', f'上架手续费 **{data["fee"]}**，剩余代币 **{data["coins"]}**',
                                  f'本周上架 **{data.get("week_used", 0)}/{data.get("list_limit", 0)}**'])
    if key == 'buy':
        lines = [f'**{data["name"]}** x**{data["quantity"]}**', '免费' if data["paid"] == 0 else f'支付 **{data["paid"]}**']
        lines.append('卖家 **系统**' if data.get('source') == 'system' else f'卖家到账 **{data["seller_gain"]}**')
        if data.get('fee'):
            lines.append(f'售价超限加收手续费 **{data["fee"]}**')
        return facts('购买成功', lines)
    if key == 'cancel':
        return facts('已下架', [f'编号 **{data["listing_id"]}**', f'**{data["name"]}** x**{data["quantity"]}** 已退回背包'])
    if key == 'admin_users':
        if not data:
            return text('没有已注册角色')
        return code('用户列表', [f'{n} {r["openid"]} 等级{r["level"]} 代币{r["coins"]} 体力{r["stamina"]}/{r.get("stamina_cap", "—")} 特殊{r["special_stamina"]}'
                                 for n, r in enumerate(data, 1)])
    if key == 'admin_action':
        return admin(data, body)
    return text('操作成功')


# ---------------------------------------------------------------- 超管指令

def admin_title(body: dict) -> str:
    action = body.get('action')
    if action in ADMIN_TITLES:
        removing = body.get('remove_all') or (body.get('quantity') or 0) < 0
        return ('删除' if removing else '发放') + ADMIN_TITLES[action]
    return {'tower': '发放爬塔次数', 'item': '发放物品', 'items': '批量发放物品', 'prop': '发放道具',
            'remove_item': '删除物品', 'remove_prop': '删除道具', 'destroy_equipped': '删除装备', 'makeup': '补签',
            'gem': '定制宝石', 'force': '必遇', 'festival': '节日福利', 'redeem_code': '生成兑换码',
            'remove_gem': '删除定制宝石', 'gem_grant': '发放定制宝石'}.get(action) or {'week': '发放周卡', 'month': '发放月卡', 'year': '发放年卡'}.get(
        body.get('kind'), '操作')


def admin_error(body: dict, error: dict, *, single: bool) -> str:
    """单个目标失败时回复的原因；多个目标时汇总的失败原因。"""
    action, code_, detail = body.get('action'), error.get('code'), error.get('detail') or {}
    name = body.get('name') or ''
    if code_ == 'no_user':
        return '未找到用户' if action == 'tower' and not single else NO_TARGET
    if action in ADMIN_TITLES or action == 'card':
        removing = body.get('remove_all') or (body.get('quantity') or 0) < 0
        return '删除失败' if removing else '发放失败'
    if action in ('item', 'items', 'gem') and code_ == 'kinds_full':
        return f'背包种类已满（最多 {detail.get("max_kinds", "?")} 种）'
    if action in ('item', 'items'):
        if code_ == 'personal':
            return '定制宝石请使用「发放定制宝石 <@/openid> <宝石名>」单独发给指定玩家'
        if code_ == 'stack_full':
            current = f'，当前 {detail["current"]}' if single and detail.get('current') else ''
            return f'{detail.get("name") or name} 数量上限 {detail.get("max_stack", "?")} 个{current}' if single or action == 'items' \
                else f'数量上限 {detail.get("max_stack", "?")} 个'
        return {'bad_qty': '数量必须是正整数', 'bad_name': '物品名不能为空', 'no_item': '没有这件物品',
                'unknown': '没有这件物品', 'not_found': error.get('message') or '没有这件物品'}.get(code_, '发放失败')
    if action == 'prop':
        return {'bad_qty': '数量必须是正整数', 'unknown': '没有这种道具'}.get(code_, '发放失败')
    if action == 'remove_item':
        if code_ == 'not_enough' and single:
            return f'{item_name(name, body.get("enhance_level"))} 数量不足，当前 {detail.get("current") or 0}'
        return {'bad_qty': '数量必须是正整数或全部', 'bad_name': '物品名不能为空', 'no_item': f'没有物品 {name}',
                'not_enough': '数量不足'}.get(code_, '删除失败')
    if action == 'remove_prop':
        return {'bad_qty': '数量必须是正整数', 'unknown': f'没有道具 {name}'}.get(code_, '删除失败')
    if action == 'destroy_equipped':
        return {'empty': f'没有穿戴{SLOT_LABELS.get(body.get("slot"), "")}',
                'bad_slot': '部位请用 武器 / 护甲 / 手镯 / 项链 / 宝石'}.get(code_, '删除失败')
    if action == 'makeup':
        return {'bad_qty': '数量必须是正整数或全部', 'no_owed': '没有可补的签到缺口'}.get(code_, '补签失败')
    if action == 'gem_grant':
        return {'no_gem': '没有这颗定制宝石', 'owned': '这颗定制宝石已发放给其他玩家，专属宝石不能再发给别人',
                'kinds_full': f'背包种类已满（最多 {detail.get("max_kinds", "?")} 种）',
                'held': '玩家的背包或宝石栏里已经有这颗定制宝石', 'stack_full': '玩家的背包或宝石栏里已经有这颗定制宝石'}.get(code_, '发放失败')
    if action == 'gem':
        return {'dup_item': '宝石名和已有装备重复', 'exists': '已有同名定制宝石',
                'stack_full': f'背包种类已满（最多 {detail.get("max_kinds", "?")} 种）'}.get(code_, '发放失败')
    return error.get('message') or '操作失败'


def _admin_one(body: dict, data) -> list[str]:
    action = body.get('action')
    if action in ADMIN_TITLES:
        if body.get('remove_all') or (body.get('quantity') or 0) < 0:
            if action == 'exp':
                lines = [f'删除 **{data["exp"]}**', f'经验 **{data["current_exp"]}/{data["exp_to_next"]}**', f'等级 **{data["level"]}**']
                return lines + ([f'降级 **{data["levels_lost"]}**'] if data.get('levels_lost') else [])
            return [f'删除 **{data["removed"]}**', f'现有 **{data["current"]}**']
        quantity = body['quantity']
        if action == 'stamina' and 'stamina_cap' in data:
            return [f'实际发放 **{data.get("gained", quantity)}**',
                    f'当前普通体力 **{data["current"]}/{data["stamina_cap"]}**']
        if action == 'exp':
            lines = [f'发放 **{quantity}**', f'经验 **{data["current_exp"]}/{data["exp_to_next"]}**']
            if data.get('levels_gained'):
                lines.append(f'升级 **+{data["levels_gained"]}**，当前 **{data["level"]}** 级')
            return lines
        return [f'{"增加" if action == "pity" else "发放"} **{quantity}**', f'现有 **{data["current"]}**']
    if action == 'tower':
        base, bonus = data.get('free_runs', 0), data.get('bonus', 0)
        return [f'增加 **{body["quantity"]}** 次', f'今日免费共 **{base + bonus}** 次（基础 {base} + 额外 {bonus}）']
    if action == 'item':
        last = data[-1] if isinstance(data, list) else data
        return [f'**{last["name"]}** x**{body.get("quantity", 1)}**', f'现有 **{last["quantity"]}**']
    if action == 'items':
        return [f'**{entry["name"]}** x**1**' for entry in data]
    if action == 'prop':
        return [f'**{data["name"]}** x**{body.get("quantity", 1)}**', f'仓库现有 **{data["quantity"]}**']
    if action == 'remove_item':
        lines = [f'**{item_name(data["name"], body.get("enhance_level"))}** x**{data["quantity"]}**', f'剩余 **{data["remaining"]}**']
        if data.get('from_equip'):
            lines.append('销毁穿戴：**' + '、'.join(SLOT_LABELS.get(s, s) for s in data['from_equip']) + '**')
        return lines
    if action == 'remove_prop':
        return [f'道具 **{body.get("name")}**', f'删除 **{data["removed"]}**', f'剩余 **{data["current"]}**']
    if action == 'destroy_equipped':
        slot = data.get('slot') or body.get('slot')
        return [f'{SLOT_LABELS.get(slot, slot)}：**{item_name(data["name"], data.get("enhance"))}**', '已销毁，未退回背包']
    if action == 'makeup':
        lines = [f'补签 **{data["days"]}** 天', f'获得体力 **{data["gained"]}**', f'累计 **{data["count"]}**',
                 f'连续 **{data["streak"]}** 天', f'当前体力 **{data["stamina"]}**']
        if data.get('restored'):
            lines.append('已恢复连续签到')
        elif data.get('owed', 0) > 0:
            lines.append(f'还缺 **{data["owed"]}** 天未补')
        return lines
    if action == 'gem_grant':
        return [f'**{data["name"]}** 已放入背包（现有 {data.get("quantity", 1)} 颗），功能 {"、".join(data.get("labels") or [])}',
                '穿上后生效，不能上架']
    return [data.get('text', '')]


def gem_line(gem: dict) -> str:
    owner = gem.get('owner_name') or gem.get('owner') or ''
    who = f'归属 {owner}' if owner else '未发放'
    return f'**{gem["name"]}**：{"、".join(gem.get("labels") or [])}（{who}，持有 {gem.get("held", 0)} 处）'


def admin(data: dict, body: dict) -> Reply:
    action, title = body.get('action'), admin_title(body)
    results = data.get('results')
    if action == 'festival':
        if not data.get('enabled'):
            return facts('节日福利', ['已关闭'])
        cap = data.get('quantity') or body.get('quantity') or 1
        tail = '每次胜利随机掉进仓库，重启后消失' if data.get('name') == '礼盒碎片' else '全部怪物击杀必掉，重启后消失'
        return facts('节日福利', [f'**{data.get("name") or body.get("name")}** x**{"1" if cap <= 1 else f"1~{cap}"}**', tail])
    if action == 'redeem_code':
        return facts('生成兑换码', [f'**{data["name"]}** x**{body.get("quantity", 1)}**', f'兑换码 **{data["detail"]}**'])
    if action == 'remove_gem':
        return facts('删除定制宝石', [data.get('text', '')])
    if action == 'gem_list':
        gems = data.get('gems') or []
        if not gems:
            return facts('定制宝石列表', ['还没有定制宝石，用 创建定制宝石 新建'])
        return facts('定制宝石列表', [gem_line(gem) for gem in gems])
    if action in ('gem_create', 'gem_update'):
        verb = '已创建' if action == 'gem_create' else '已修改'
        tail = '用 发放定制宝石 <@/openid> <宝石名> 放进玩家背包' if action == 'gem_create' else '穿着的玩家立即生效'
        return facts('创建定制宝石' if action == 'gem_create' else '修改定制宝石',
                     [f'**{data["name"]}** {verb}，功能 {"、".join(data.get("labels") or [])}', tail])
    results = results or []
    if action == 'force':
        done = sum(1 for row in results if row['ok'])
        if body.get('enabled'):
            return facts('必遇', [f'已指定 **{done}** 人', '每次副本必遇 BOSS，打赢后必出隐秘，重启后消失'])
        return facts('必遇', [f'已取消 **{done}** 人'])
    if len(results) == 1:
        row = results[0]
        if not row['ok']:
            return text(admin_error(body, row['error'], single=True), quote=True)
        if action == 'remove_prop' and not row['data'].get('removed'):
            return text(f'仓库中没有 {body.get("name")}', quote=True)
        return facts(title, [f'目标 **{row["openid"]}**', *_admin_one(body, row['data'])])
    ok = 0
    fails: dict[str, int] = {}
    for row in results:
        if row['ok'] and not (action == 'remove_prop' and not row['data'].get('removed')):
            ok += 1
            continue
        reason = (admin_error(body, row['error'], single=False) if not row['ok'] else f'仓库中没有 {body.get("name")}')
        fails[reason] = fails.get(reason, 0) + 1
    lines = [f'目标 **{len(results)}人** {len(results)} 人', f'成功 **{ok}**', f'失败 **{len(results) - ok}**']
    if fails:
        lines.append('；'.join(f'{reason} {count}' for reason, count in fails.items()))
    return facts(title, lines, (Button('面板', '面板', 1), Button('背包', '背包', 1)))


# ---------------------------------------------------------------- 失败原因

def _slot(ctx: Ctx, detail: dict) -> str:
    return SLOT_LABELS.get(detail.get('slot') or ctx.body.get('slot') or ctx.path.get('slot'), '')


def error(key: str, code_: str, message: str, detail: dict, ctx: Ctx) -> Reply:
    """后端错误码 → 旧版的提示文字。"""
    body, d = ctx.body, detail or {}
    index = body.get('index') or ctx.path.get('index')
    name = d.get('name') or ''
    shown = item_name(name, d.get('enhance'))
    kinds = f'背包种类已满（最多 {d.get("max_kinds", "?")} 种）'
    common = {'no_user': '你还没有角色，请先签到', 'bad_qty': '数量必须是正整数',
              'cooldown': f'挑战过于频繁，请稍作调整后再试（还剩 {d.get("cooldown_left", 0)} 秒）'}
    table: dict[str, str] = {}
    if key == 'equipped':
        table = {'empty': f'{_slot(ctx, d)}没有装备', 'bad_slot': '用法: 查看武器'}
    elif key == 'bag_detail':
        table = {'no_item': '没有这个序号', 'bad_slot': '这不是装备', 'not_equip': '这不是装备'}
    elif key in ('equip', 'unequip'):
        slot = _slot(ctx, d)
        replaced = d.get('replaced') or ''
        table = {'no_item': f'背包没有第 {index} 格' if key == 'equip' else (f'背包里没有{name}' if name else '背包里没有这件物品'),
                 'not_enough': f'背包里没有{name}' if name else '背包数量不足', 'bad_name': '物品名不能为空',
                 'bad_slot': f'{name}不能装备' if key == 'equip' and name else '部位无效，可用：武器/护甲/手镯/项链/宝石',
                 'already': f'{slot}已经穿戴了{shown}', 'empty': f'{slot}没有装备',
                 'not_equip': f'{name}不能装备', 'slot_mismatch': f'{name}不是{slot}',
                 'kinds_full': f'{kinds}，无法换下{replaced or "原装备"}',
                 'stack_full': f'{replaced or name} 数量上限 {d.get("max_stack", "?")} 个，无法换下'}
    elif key == 'enhance':
        level = d.get('old_level', 0)
        target = body.get('target') or level + 1
        table = {'empty': f'{_slot(ctx, d)}没有装备', 'not_enhanceable': '宝石不可强化',
                 'no_coins': f'代币不足，强化到 +{target} 需要 {d.get("cost", 0)}，当前 {d.get("coins", 0)}',
                 'bad_qty': f'{item_name(name, level)}已是 +{level}，无需强化到 +{target}',
                 'bad_slot': ENHANCE_USAGE}
    elif key == 'temper':
        table = {'empty': f'{_slot(ctx, d)}没有装备', 'not_temperable': '宝石不可淬炼',
                 'capped': f'{shown}已淬炼至上限 +10%', 'low_dungeon': '只有5本及以上副本的装备可以淬炼',
                 'no_gem_config': '数据异常：该副本没有隐秘宝石配置，无法淬炼',
                 'no_gem': f'背包里没有 {d.get("gem") or (d.get("plan") or {}).get("gem", "")}（需要 x1）',
                 'no_coins': f'代币不足，需要 {d.get("cost", 0)}，当前 {d.get("coins", 0)}', 'bad_slot': TEMPER_USAGE}
    elif key == 'sell':
        table = {'no_item': f'背包没有第 {index} 格', 'not_enough': f'背包数量不足，第 {index} 格现有 {d.get("quantity", 0)}'}
    elif key == 'sell_many':
        table = {'no_item': f'背包没有第 {d["index"]} 格' if d.get('index') else '用法: 批量出售 <背包序号> <背包序号> ...',
                 'not_enough': '背包数量不足'}
    elif key == 'decompose':
        table = {'no_item': f'背包没有第 {index} 格', 'not_enough': f'背包数量不足，第 {index} 格现有 {d.get("quantity") or 0}',
                 'not_decomposable': f'{name or "这件物品"}不能分解', 'no_essence': '精华还没准备好，请稍后再试'}
    elif key == 'expand':
        table = {'no_item': f'背包没有第 {index} 格', 'not_enough': '背包数量不足',
                 'not_hidden': f'{name or "这件物品"}不是隐秘宝石', 'already': f'{name}已经扩过容',
                 'no_coins': f'代币不足，需要 {d.get("cost", 0)}'}
    elif key == 'craft':
        output = d.get('output') or ''
        table = {'no_recipe': '没有这个配方',
                 'not_enough': f'{d["missing"]} 数量不足，需要 {d.get("quantity", 0)}，当前 {d.get("current", 0)}'
                 if d.get('missing') else '材料不足',
                 'kinds_full': f'{kinds}，无法放入{output}', 'stack_full': f'{output} 数量上限 {d.get("max_stack", "?")}',
                 'bad_name': '配方产物无效', 'bad_qty': '配方数量无效'}
    elif key == 'prop_use':
        prop, use_key = name or '这个道具', body.get('key', '')
        table = {'unknown': '没有这种道具', 'empty': f'仓库里没有{prop}', 'short': f'仓库里的{prop}只有{d.get("quantity", 0)}个',
                 'fragment': f'无法直接使用{prop}', 'material': f'无法直接使用{prop}',
                 'no_equip': '这个副本没有可掉落的装备', 'kinds_full': kinds,
                 'stack_full': f'数量上限 {d.get("max_stack", "?")}', 'need_name': f'用法: 使用 {use_key} <装备名>',
                 'need_kind': f'用法: 使用 {use_key} <普通|精英|BOSS>', 'need_monster': f'用法: 使用 {use_key} <怪物名>',
                 'bad_monster': '没有这只怪物', 'locked': '这只怪物所在副本尚未解锁', 'bad_choice': '这不是该首领掉落的装备',
                 'stamina_full': f'体力已满（上限 {d.get("stamina_cap", "?")}），{name or "体力药"}未消耗',
                 'no_owed': '没有可补的签到缺口', 'bad_qty': '用法: 使用 <编号> [数量]',
                 'no_stamina': f'体力不足，需要 {d.get("stamina", 0)}，当前 {d.get("remaining", 0)}'}
        if code_ in ('fragment', 'material') and d.get('blurb'):
            return card(f'{table[code_]}\n> {d["blurb"]}')
    elif key == 'prop_craft':
        table = {'short': f'{name}不足，需要{d.get("detail", "")}个，当前{d.get("quantity", 0)}个', 'unknown': '没有这个道具配方'}
        return text(table.get(code_) or common.get(code_) or '合成失败')
    elif key == 'shop_buy':
        qty = body.get('quantity', 1)
        if code_ == 'conflict' and 'stock' in d:
            return text(f'{name}已售罄' if not d['stock'] else f'{name}库存不足，当前剩余 {d["stock"]} 个')
        if body.get('kind') == 'world':
            table = {'bad_index': '商品不存在或已下架，请重新查看商城', 'unknown': '商品还没准备好，请稍后再试',
                     'limit': f'购买次数已达上限：{d.get("level", 0)} 级最多买 {d.get("limit", 0)} 次，已买 {d.get("bought", 0)} 次'
                              f'（每 {d.get("levels", 5)} 级可多买 1 次）',
                     'no_world_coins': f'世界币不足，购买{name}×{qty}需要 {d.get("cost", 0)}，当前 {d.get("world_coins", 0)}',
                     'no_coins': f'世界币不足，购买{name}×{qty}需要 {d.get("cost", 0)}，当前 {d.get("world_coins", 0)}'}
        else:
            table = {'no_dungeon': '没有这个副本', 'bad_index': '没有这个副本',
                     'level': f'需要 {d.get("required", 0)} 级才能购买该副本的随机礼盒，当前 {d.get("level", 0)} 级',
                     'no_box': '这个副本没有随机礼盒', 'no_price': '这个副本的随机礼盒没有标价', 'unknown': '没有这种道具',
                     'no_coins': f'代币不足，购买{name}×{qty}需要 {d.get("cost", 0)}，当前 {d.get("coins", 0)}'}
    elif key == 'redeem':
        table = {'unknown': '兑换码无效', 'used': '这个兑换码已经兑换过'}
    elif key == 'tower_pick':
        items = '、'.join(f'{n}.{name}' for n, name in enumerate(d.get('items') or [], 1))
        table = {'no_pick': f'{d.get("dungeon_id", "")} 号副本没有待选的装备，发送「{ctx.prefix}爬塔选择」查看待选',
                 'bad_index': f'没有这个序号，{d.get("dungeon_id", "")}.{d.get("dungeon_name", "")} 可选：{items}',
                 'kinds_full': kinds}
    elif key in ('dungeon', 'dungeon_guide', 'sweep'):
        table = {'no_dungeon': '没有这个副本', 'not_found': '没有这个副本',
                 'no_stamina': f'体力不足，需要 {d.get("stamina", 0)}，当前 {d.get("remaining", 0)}'}
    elif key == 'tower':
        table = {'full': '今日爬塔次数已用完',
                 'no_stamina': f'额外进入需要 {d.get("extra_stamina", "?")} 体力，当前 {d.get("stamina", 0)}'}
    elif key == 'boss':
        table = {'full': '今日挑战次数已用完，请明日再来挑战。'}
    elif key in ('market_detail', 'listing', 'buy', 'cancel'):
        table = {'bad_name': '物品名不能为空', 'bad_price': '单价必须是正整数',
                 'low_price': f'单价不能低于 {d.get("unit_price", 0)}（50% 基础价格 + 50% 强化开销）',
                 'no_item': f'背包没有第 {index} 格' if key == 'listing' else '背包里没有这件物品',
                 'not_enough': (f'背包数量不足，第 {index} 格现有 {d.get("current") or d.get("quantity", 0)}' if key == 'listing'
                                else '数量不足' + (f'（上架/在售 {d["quantity"]}）' if d.get('quantity') else '')),
                 'no_listing': '找不到该商品', 'own_listing': '不能购买自己上架的商品', 'personal': f'{name} 不能上架',
                 'not_seller': '只能下架自己的商品', 'week_full': f'本周上架次数已达上限（每周 {d.get("list_limit", "?")} 次）',
                 'no_coins': f'代币不足，需要 {d.get("paid", 0)}', 'kinds_full': kinds,
                 'stack_full': f'{name} 数量上限 {d.get("max_stack", "?")} 个' + (f'，当前 {d["current"]}' if d.get('current') else '')}
    elif key == 'admin_action':
        action = body.get('action')
        if action == 'remove_gem':
            return text({'no_gem': '没有这颗定制宝石'}.get(code_, '删除失败，items.json 写入出错'), quote=True)
        if action in ('gem_create', 'gem_update'):
            return text({'dup_item': '宝石名和已有装备重复', 'exists': '已有同名定制宝石', 'no_gem': '没有这颗定制宝石',
                         'bad_name': '宝石名不能用'}.get(code_, message), quote=True)
        if action == 'redeem_code':
            return text('没有这种道具' if code_ == 'unknown' else '兑换码生成失败，请再试一次', quote=True)
        if action == 'festival':
            if code_ == 'personal':
                return text(message)
            return text('节日福利不能掉落小礼盒' if body.get('name') == '小礼盒' else '没有这个物品')
        return text(message, quote=action not in ('force',))
    return text(table.get(code_) or common.get(code_) or message)


ENHANCE_USAGE = '用法: 强化武器[目标等级]\n部位: 武器/护甲/手镯/项链（宝石不可强化）\n不填目标则强化 1 级'
TEMPER_USAGE = '用法: 淬炼武器\n部位: 武器/护甲/手镯/项链（宝石不可淬炼）\n仅限5本及以上副本的装备，消耗该副本隐秘宝石与34%基准强化代币'
