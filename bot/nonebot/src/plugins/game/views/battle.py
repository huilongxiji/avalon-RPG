"""聊天战报：一回合一个标题，保留实际出手顺序；整体按旧版写成一个代码块。"""

from __future__ import annotations

import math
import re
from collections import defaultdict

from tool.markdown import code_card

KINDS = {'normal': '普通', 'elite': '精英', 'boss': 'BOSS', 'hidden': '隐秘'}


def battle_outcome(battle: dict) -> str:
    return ('胜利' if battle.get('won') else '平局' if battle.get('draw')
            else '超过回合上限，挑战失败' if battle.get('timeout') else '战败')


def battle_summary(battle: dict) -> str:
    return f'{battle_outcome(battle)}，{battle.get("rounds", 0)} 回合；生命 {_hp(battle.get("player_hp", 0), battle.get("player_max_hp"))}'


def _hp(current, maximum) -> str:
    return str(current) if maximum is None else f'{current}/{maximum}'


def _monster_title(monster: dict) -> str:
    prefix = [KINDS.get(monster['kind'], monster['kind'])] if monster.get('kind') else []
    if 'level' in monster:
        prefix.append(f'Lv.{monster["level"]}')
    return ' '.join([*prefix, monster.get('name', '怪物')])


EXTRA_KINDS = {'physical': '物理', 'magic': '法术'}
_PIECES = re.compile(r'·\d+件')


def _name(name: str) -> str:
    """战报里的效果名去掉“·4件”这类件数，直接写套装名，例如 火纹焚天·4件 → 火纹焚天。"""
    return _PIECES.sub('', str(name or ''))


def _names(names) -> list[str]:
    return list(dict.fromkeys(_name(n) for n in names))


def _num(value, percent: bool = False) -> str:
    value = round(float(value or 0), 4)
    return (str(int(value)) if value.is_integer() else f'{value:g}') + ('%' if percent else '')


def _delta(event: dict) -> str:
    """属性改了多少：按改动方式写成 +10、-10%、×2 等。"""
    value, op, percent = float(event.get('amount') or 0), str(event.get('op', '')).removeprefix('panel_'), event.get('percent')
    if op == 'add':
        return ('+' if value >= 0 else '-') + _num(abs(value), percent)
    if op == 'down':
        return '-' + _num(value, percent)
    if op in ('down_pct', 'down_pct_each'):
        return f'-{_num(value)}%'
    if op in ('add_base_pct', 'mul_pct'):
        return ('+' if value >= 0 else '-') + f'{_num(abs(value))}%'
    if op == 'mul':
        return f'×{_num(value)}'
    return f'设为 {_num(value, percent)}'


def event_text(event: dict, foe: str) -> str:
    """治疗、护盾、属性增减的一行说明。属性只写增减了多少，不写当前值。"""
    who = '你' if event.get('target') == 'player' else foe
    source = _name(event.get('source', ''))
    if event.get('kind') == 'heal':
        return f'{source}：{who}恢复 {_num(event.get("amount"))} 生命'
    if event.get('kind') == 'shield':
        return f'{source}：{who}获得护盾 {_num(event.get("amount"))}（当前护盾 {_num(event.get("total"))}）'
    stat = event.get("stat_name") or event.get("stat", "")
    if event.get('kind') == 'aura':  # 持续加成：数值随层数、血量等变化，写现在一共加了/减了多少
        if not event.get('amount'):
            lowered = str(event.get('op', '')).startswith('down')
            return f'{source}：{who}{stat}{"恢复" if lowered else "加成消失"}'
        return f'{source}：{who}{stat} {_delta(event)}'
    rounds = f'（{event["rounds"]}回合）' if event.get('rounds') is not None else ''
    if str(event.get('op', '')).endswith('set') and 'baseline' in event:
        return _set_text(event, source, who, stat, rounds)
    return f'{source}：{who}{stat} {_delta(event)}{rounds}'


def _set_text(event: dict, source: str, who: str, stat: str, rounds: str) -> str:
    """直接设成某个值的属性：只写比效果生效前加成（或降低）了多少，不写设成多少。"""
    if event.get('hide'):
        return ''
    after, base = float(event.get('total') or 0), float(event['baseline'] or 0)
    if event.get('percent'):
        diff = after - base                      # 百分比属性按点数
    elif base:
        diff = (after - base) / base * 100       # 数值属性按比例
    else:
        return f'{source}：{who}{stat}加成{_num(after)}{rounds}' if after else ''
    if abs(diff) < 0.05:
        return ''
    shown = _whole_pct(base, after) if diff > 0 and not event.get('percent') else None
    if shown is None:
        shown = round(abs(diff)) or round(abs(diff), 1)
    return f'{source}：{who}{stat}{"加成" if diff > 0 else "降低"}{_num(shown)}%{rounds}'


def _whole_pct(base: float, after: float) -> int | None:
    """属性按「基础×(100+加成)÷100 取整」算出时，反推加成的整数百分比（例如 21→37 是加成 80%）。
    取整后能对上的加成可能不止一个，优先整十、其次整五。"""
    if base <= 0 or not float(base).is_integer() or not float(after).is_integer():
        return None
    low = math.ceil(after * 100 / base - 100 - 1e-9)
    high = math.ceil((after + 1) * 100 / base - 100 - 1e-9) - 1
    if low > high or low <= 0:
        return None
    for step in (10, 5):
        for pct in range(low, high + 1):
            if pct % step == 0:
                return pct
    return low


def _prepare(battle: dict) -> dict:
    """同一效果在同一时机对同一属性连续设值时只留最后一条，并记下这个效果第一次改动前的数值作比较。"""
    battle = {**battle, 'events': [dict(e) for e in battle.get('events') or []],
              'turns': [{**t, 'events': [dict(e) for e in t.get('events') or []]} for t in battle.get('turns', [])]}
    timeline = [((e.get('turn_index', 0), 0), e) for e in battle['events']]
    timeline += [((i, 1), e) for i, t in enumerate(battle['turns']) for e in t['events']]
    baseline: dict[tuple, float] = {}
    last: dict[tuple, dict] = {}
    for _, event in sorted(timeline, key=lambda pair: pair[0]):
        if event.get('kind') != 'stat' or not str(event.get('op', '')).endswith('set') or 'before' not in event:
            continue
        key = (event.get('target'), event.get('source'), event.get('stat'))
        baseline.setdefault(key, event['before'])
        event['baseline'] = baseline[key]
        group = (*key, event.get('round_no'), event.get('phase'))
        if group in last:
            last[group]['hide'] = True
        last[group] = event
    # 已经写了加成多少的效果，同一回合「效果名：随机选中的项」这条备注不再重复
    shown = {(e.get('round_no'), e.get('source')) for e in last.values() if _set_text(e, '', '', '', '')}
    def keep(round_no, text: str) -> bool:
        return (round_no, text.split('：', 1)[0]) not in shown
    battle['notes_timeline'] = [n for n in battle.get('notes_timeline') or [] if keep(n.get('round_no'), n.get('text', ''))]
    for turn in battle['turns']:
        turn['notes'] = [n for n in turn.get('notes') or [] if keep(turn.get('round_no'), n)]
    return battle


def _texts(events, foe: str) -> list[str]:
    return [text for text in (event_text(e, foe) for e in events) if text]


def _detail_lines(events: list[dict], foe: str, hidden: set[str]) -> list[str]:
    """不在出手中的明细：先写治疗、护盾、属性增减，其余只生效的效果按归属方合并成一行。"""
    lines = _texts([e for e in events if e.get('kind') != 'effect'], foe)
    described = {e.get('source') for e in events if e.get('kind') != 'effect'}
    names = [e for e in events if e.get('kind') == 'effect' and e.get('source') not in described
             and e.get('source') not in hidden]
    own = _names(e['source'] for e in names if e.get('side') == 'player')
    other = _names(e['source'] for e in names if e.get('side') != 'player')
    prefix = '回合开始' if events and events[0].get('phase') == 'round_start' else ''
    if own:
        lines.append(f'{prefix}生效：{"、".join(own)}')
    if other:
        lines.append(f'{prefix}{foe}生效：{"、".join(other)}')
    return lines


def _effect_lines(effects, side: str, foe: str, shown: str = '') -> list[str]:
    """这次出手里生效的效果：自己的写"生效"，对方的写"对方名生效"。
    已经用名字出现在本次战报里的（效果自带说明、追加伤害、追击）不再重复。"""
    effects = [(owner, name) for owner, name in effects if name not in shown and _name(name) not in shown]
    own = _names(name for owner, name in effects if owner == side)
    other = _names(name for owner, name in effects if owner != side)
    lines = [f'生效：{"、".join(own)}'] if own else []
    if other:
        lines.append(f'{foe}生效：{"、".join(other)}')
    return lines


def _turn_lines(name: str, battle: dict, turn: dict, hidden: set[str] = frozenset()) -> list[str]:
    player = turn['side'] == 'player'
    actor, target = ('你', name) if player else (name, '你')
    remain, maximum = ('monster_hp', 'monster_max_hp') if player else ('player_hp', 'player_max_hp')
    hp = f'{target}HP {_hp(turn.get(remain, 0), battle.get(maximum))}'
    parts = turn.get('parts', [])
    damage = turn.get('damage', max(0, turn.get('total', 0) - sum(value for _, value in parts)))
    parts = [(label, value) for label, value in parts if value]  # 0 伤害不显示
    true = int(turn.get('true_damage') or 0)
    chases = turn.get('chases') or []
    chase_total = sum(sum(values) for _, values in chases)
    hits = turn.get('hits') or []
    left = turn.get('monster_shield' if player else 'player_shield', 0)
    shield = f'（护盾吸收 {turn["absorbed"]}，剩余 {left}）' if turn.get('absorbed') else ''
    # 括号里的附加说明：追加的物理/法术伤害、被闪避的段数（和旧版一样，数值已含在主伤害里）
    merged: dict[tuple[str, str], int] = {}
    for label, kind, value in turn.get('extras') or []:
        if kind in EXTRA_KINDS:          # 同一个效果的同种追加伤害合计显示（真实伤害另写在 +N真伤 里）
            merged[(label, kind)] = merged.get((label, kind), 0) + int(value)
    notes = [f'{_name(label)} +{value}{EXTRA_KINDS[kind]}' for (label, kind), value in merged.items()]
    if len(hits) > 1 and any(h <= 0 for h in hits):
        notes.append(f'闪避{sum(1 for h in hits if h <= 0)}段')
    note = f'（{"，".join(notes)}）' if notes else ''
    true_text = f' +{true}真伤' if true else ''
    lines = []
    only_effect = damage == 0 and parts and not turn.get('dodged') and not turn.get('absorbed') and not turn.get('crit')
    doer = f'{actor}发动「{_name(turn["attack_by"])}」' if turn.get('attack_by') else actor
    if turn.get('dodged') and not true:
        lines.append(f'{target} 闪避 → {hp}')
    elif not only_effect:
        kind = '暴击伤害' if turn.get('crit') else '伤害'
        if len(hits) > 1:
            shown = '+'.join(str(h) for h in hits if h > 0) or '0'
        else:
            shown = str(max(0, damage - true - chase_total))
        if shown == '0' and true:
            lines.append(f'{doer}造成 {true}真伤{note}{shield}→ {hp}')
        else:
            lines.append(f'{doer}造成 {shown} {kind}{note}{shield}{true_text}→ {hp}')
    lines.extend(f'{_name(label)}追击{len(values)}段：{"、".join(str(v) for v in values)}' for label, values in chases)
    # total 已含主攻击及效果伤害，不能再把 total 当成主攻击展示一遍。
    lines.extend(f'{_name(label)}：{value} 伤害' for label, value in parts)
    if only_effect:
        lines[-1] += f' → {hp}'
    lines.extend(turn.get('notes', []))
    lines.extend(_texts(turn.get('events') or [], name))
    shown = '\n'.join([*lines, *hidden])
    lines.extend(_effect_lines(turn.get('effects') or [], turn['side'], target, shown))
    return lines


def _blocks(name: str, battle: dict, tail: list[str], final: bool = True) -> list[tuple[str, list[str]]]:
    """连续同回合出手放一起；不能按双方配对，否则连击/回合效果会丢失。"""
    battle = _prepare(battle)
    blocks = []
    opening = []
    start = battle.get('start_effects') or []
    events = battle.get('events') or []
    start_events = [e for e in events if not e.get('round_no') and e.get('kind') != 'effect']
    described = {e.get('source') for e in start_events}
    if start:
        own = _names(n for side, n in start if side == 'player' and n not in described)
        foe = _names(n for side, n in start if side != 'player' and n not in described)
        if own or foe:
            opening.append('开场生效：' + '；'.join(
                [*(['你 ' + '、'.join(own)] if own else []), *([f'{name} ' + '、'.join(foe)] if foe else [])]))
    opening.extend(_texts(start_events, name))
    opening.extend(battle.get('notes') or [])
    if opening:
        blocks.append(('', opening))
    turns = battle.get('turns', [])
    before, action_notes = defaultdict(list), defaultdict(list)
    for note in battle.get('notes_timeline', []):
        index = min(len(turns), max(0, note['turn_index']))
        if note['phase'] == 'round_start':
            # 原版翎羽祝福写在当回合玩家出手的备注里，不能把所有回合的祝福提到开场。
            target = next((i for i in range(index, len(turns))
                           if turns[i]['round_no'] == note['round_no'] and turns[i]['side'] == note['side']), None)
            if target is not None:
                action_notes[target].append(note['text'])
                continue
        before[index].append(note)
    # 只造成 0 伤害的效果（例如没有层数时的火痕）不显示伤害，也不再写“生效”
    zero = defaultdict(set)
    for turn in turns:
        zero[turn['round_no']].update(label for label, value in turn.get('parts', []) if not value)
    timeline = defaultdict(list)
    for event in events:
        if event.get('round_no'):
            timeline[min(len(turns), max(0, event.get('turn_index', 0)))].append(event)

    def add(number, lines):
        title = f'第{number}回合' if number else ''
        if blocks and blocks[-1][0] == title:
            blocks[-1][1].extend(lines)
        else:
            blocks.append((title, list(lines)))

    def round_details(index):
        groups = defaultdict(list)
        for event in timeline[index]:
            groups[(event['round_no'], event.get('phase', ''))].append(event)
        for (number, _), group in groups.items():
            lines = _detail_lines(group, name, zero[number])
            if lines:
                add(number, lines)

    for index, turn in enumerate(turns):
        round_details(index)
        for note in before[index]:
            add(note['round_no'], [note['text']])
        shown = {**turn, 'notes': [*action_notes[index], *turn.get('notes', [])]}
        add(turn['round_no'], _turn_lines(name, battle, shown, zero[turn['round_no']]))
    round_details(len(turns))
    for note in before[len(turns)]:
        add(note['round_no'], [note['text']])
    if not turns:
        blocks.append(('', ['无出手']))
    summary = [f'{label}{battle[key]}' for key, label in (
        ('player_crits', '暴击'), ('player_dodges', '自己闪避'), ('monster_dodges', '对方闪避')) if battle.get(key)]
    blocks[-1][1].extend([*([' '.join(summary)] if summary else []), *([battle_summary(battle)] if final else []), *tail])
    return blocks


def _rounds(name: str, battle: dict) -> list[str]:
    rows = []
    for title, lines in _blocks(name, battle, [], final=False):
        rows.extend([*([title] if title else []), *lines])
    return rows


def dungeon_detail(run: dict) -> str:
    """旧版副本战报：每场战斗先写怪物，再写逐回合过程，场次之间空一行。"""
    rows = []
    for step in run.get('steps', []):
        if step.get('battle'):
            if rows:
                rows.append('')
            rows.extend([_monster_title(step['monster']), *_rounds(step['monster']['name'], step['battle'])])
    return code_card('战报详情', rows)


def sweep_slots(run: dict) -> dict[int, list[dict]]:
    """同一序号的普通 Boss 与追加隐秘战共用一页，保留后端的作战顺序。"""
    slots = defaultdict(list)
    for fight in run['fights']:
        slots[fight['slot']].append(fight)
    return slots


def sweep_detail(run: dict) -> list[str]:
    pages = []
    for slot, fights in sweep_slots(run).items():
        rows = [f'{run["dungeon"]["name"]} · 清扫第 {slot} 场']
        for fight in fights:
            monster, battle = fight['monster'], fight['battle']
            rows.extend(['', _monster_title(monster), *_rounds(monster['name'], battle), battle_summary(battle)])
            if grant := fight.get('grant'):
                rows.append(f'经验 +{grant["exp"]} · 代币 +{grant["coins"]}')
                for item in grant.get('items', []):
                    label = f'{item["name"]} x{item["quantity"]}'
                    rows.append(f'自动出售 {label}，代币 +{item["payout"]}' if item.get('error') == 'sold' else f'入库 {label}')
        pages.append(code_card('战报详情', rows))
    return pages


def tower_detail(data: dict) -> list[str]:
    """爬塔战报按副本分页：每页一个副本，每层写「副本.名称 怪物」、逐回合过程和这一层的结果。"""
    pages: list[tuple[int, list[str]]] = []
    for fight in data.get('fights', []):
        d, m, b = fight['dungeon'], fight['monster'], fight['battle']
        head = f'{d["id"]}.{d["name"]} {_monster_title(m)}'
        life = f'生命 {b.get("player_hp", 0)}/{b.get("player_max_hp", 0)}'
        if b.get('won'):
            result = f'{head} 胜利 {life} 回复 {fight.get("heal", 0)} 掉落：{"、".join(fight.get("drops") or []) or "无"}'
        else:
            result = f'{head} {"超时" if b.get("timeout") else "战败"} {life}'
        if not pages or pages[-1][0] != d['id']:
            pages.append((d['id'], []))
        rows = pages[-1][1]
        if rows:
            rows.append('')
        rows.extend([head, _monster_title(m), *_rounds(m['name'], b), result])
    return [code_card('战报详情', rows) for _, rows in pages] or [code_card('战报详情', ['没有可挑战的怪物'])]
