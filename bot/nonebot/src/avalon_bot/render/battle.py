"""聊天战报：一回合一个标题，保留实际出手顺序，分页重复战斗上下文。"""

from __future__ import annotations

import re
from collections import defaultdict

from .markdown import code_card

KINDS = {'normal': '普通', 'elite': '精英', 'boss': 'BOSS', 'hidden': '隐秘'}


def battle_summary(battle: dict) -> str:
    outcome = ('胜利' if battle.get('won') else '平局' if battle.get('draw')
               else '超过回合上限，挑战失败' if battle.get('timeout') else '战败')
    return f'{outcome}，{battle.get("rounds", 0)} 回合；生命 {_hp(battle.get("player_hp", 0), battle.get("player_max_hp"))}'


def _hp(current, maximum) -> str:
    return str(current) if maximum is None else f'{current}/{maximum}'


def _monster_title(monster: dict) -> str:
    prefix = [KINDS.get(monster['kind'], monster['kind'])] if monster.get('kind') else []
    if 'level' in monster:
        prefix.append(f'Lv.{monster["level"]}')
    return ' '.join([*prefix, monster.get('name', '怪物')])


def _fights(data: dict):
    if 'fights' in data:
        for fight in data['fights']:
            d, m, b = fight['dungeon'], fight['monster'], fight['battle']
            tail = []
            if b.get('won'):
                tail = [f'回复生命 {fight["heal"]}']
            yield f'{d["id"]}.{d["name"]} {_monster_title(m)}', m.get('name', '怪物'), b, tail
    elif data.get('steps') is not None:
        roles = {'chain': '连战', 'double': '连战符', 'hidden': '隐秘战'}
        for step in data['steps']:
            if step.get('battle'):
                m = step.get('monster', {})
                role = roles.get(step.get('role'), '')
                yield (f'【{role}】' if role else '') + _monster_title(m), m.get('name', '怪物'), step['battle'], []
    elif data.get('battle'):
        if 'steps' in data['battle']:
            yield from _fights(data['battle'])
        else:
            yield '世界BOSS', '世界BOSS', data['battle'], []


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
    return f'{source}：{who}{stat} {_delta(event)}{rounds}'


def _detail_lines(events: list[dict], foe: str, hidden: set[str]) -> list[str]:
    """不在出手中的明细：先写治疗、护盾、属性增减，其余只生效的效果按归属方合并成一行。"""
    lines = [event_text(e, foe) for e in events if e.get('kind') != 'effect']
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
    lines.extend(event_text(e, name) for e in turn.get('events') or [])
    shown = '\n'.join([*lines, *hidden])
    lines.extend(_effect_lines(turn.get('effects') or [], turn['side'], target, shown))
    return lines


def _blocks(name: str, battle: dict, tail: list[str]) -> list[tuple[str, list[str]]]:
    """连续同回合出手放一起；不能按双方配对，否则连击/回合效果会丢失。"""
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
    opening.extend(event_text(e, name) for e in start_events)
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
    blocks[-1][1].extend([*([' '.join(summary)] if summary else []), battle_summary(battle), *tail])
    return blocks


def battle_details(data: dict) -> str:
    rows = []
    for heading, name, battle, tail in _fights(data):
        if rows:
            rows.append('')
        rows.append(heading)
        for title, lines in _blocks(name, battle, tail):
            rows.extend([*([title] if title else []), *lines])
    return code_card('爬塔详情' if 'fights' in data else '战报详情', rows or ['没有可查看的战斗记录'])


def battle_pages(data: dict, limit: int = 2400) -> list[str]:
    """优先整回合换页；超长效果备注才拆行，每页都有战斗和回合上下文。"""
    if limit < 256:
        raise ValueError('战报分页长度过小')
    title = '爬塔详情' if 'fights' in data else '战报详情'
    pages, rows = [], []

    def fits(lines):
        return len(code_card(title, lines)) <= limit

    def flush():
        if rows:
            pages.append(code_card(title, rows))
            rows.clear()

    for heading, name, battle, tail in _fights(data):
        first = True
        # 标题来自规则数据，限制极端长标题以确保每页仍可容纳正文。
        heading = heading[:limit // 3]
        for round_title, body in _blocks(name, battle, tail):
            prefix = ([''] if rows else []) + [heading] if first else []
            block = [*([round_title] if round_title else []), *body]
            if fits([*rows, *prefix, *block]):
                rows.extend([*prefix, *block])
            else:
                flush()
                context = heading if first else heading + '（续）'
                if fits([context, *block]):
                    rows.extend([context, *block])
                else:
                    # 一回合或一条效果备注本身超过一页，标注“续”且不丢字。
                    rows.extend([context, *([round_title] if round_title else [])])
                    for original in body:
                        safe = original.replace('```', '``\u200b`')
                        width = limit // 3
                        lines = [piece for line in safe.split('\n') for piece in
                                 ([line[i:i + width] for i in range(0, len(line), width)] or [''])]
                        for line in lines:
                            if not fits([*rows, line]):
                                flush()
                                rows.extend([heading + '（续）', *([round_title + '（续）'] if round_title else [])])
                            rows.append(line)
            first = False
    flush()
    return pages or [battle_details(data)]
