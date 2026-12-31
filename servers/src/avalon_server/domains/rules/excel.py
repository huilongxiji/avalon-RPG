"""管理员批量新增规则。工作簿解析在事务外执行，预检和写入均使用最新的在线规则。"""

from __future__ import annotations

import math
import re
from dataclasses import replace
from io import BytesIO
from typing import Literal
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import ValidationError

from avalon_contracts.errors import GameError
from avalon_contracts.rules.item import DAMAGE_LABELS, SLOT_LABELS, SPONSOR_ITEM_ID_START, ItemDef
from avalon_contracts.rules.monster import KIND_LABELS
from avalon_engine.data import RuleData

from .management import parse, validate
from .validation import compile_rules

Category = Literal["items", "monsters"]
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 500
MAX_COLUMNS = 64
COMMON = ["生命", "攻击", "防御", "敏捷", "法力", "法抗", "暴击率", "暴击伤害", "闪避率"]
HEADERS = {
    "items": ["名称", "部位", "编号", "价格", "伤害类型", *COMMON, "套装", "效果"],
    "monsters": [
        "代号",
        "名称",
        "种类",
        "图鉴编号",
        "等级",
        *COMMON,
        "代币",
        "经验",
        "效果",
        "装备掉落",
        "道具掉落",
        "归属装备",
    ],
}
REQUIRED = {"items": ("名称", "部位"), "monsters": ("代号", "名称", "生命")}
CHOICES = {"部位": SLOT_LABELS, "种类": KIND_LABELS, "伤害类型": DAMAGE_LABELS}
ALIASES = {
    "装备名称": "名称",
    "装备编号": "编号",
    "装备部位": "部位",
    "出售价格": "价格",
    "怪物名称": "名称",
    "怪物代号": "代号",
    "怪物种类": "种类",
    "生命值": "生命",
}
TITLES = {"items": "装备", "monsters": "怪物"}


def template(category: Category) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = TITLES[category]
    example = book.create_sheet("示例与说明")
    sample = (
        {"名称": "星河短剑", "部位": "武器", "价格": 500, "伤害类型": "物理", "攻击": 20}
        if category == "items"
        else {
            "代号": "star_wolf",
            "名称": "星河狼",
            "种类": "精英",
            "等级": 15,
            "生命": 800,
            "攻击": 35,
            "防御": 18,
            "代币": 55,
            "经验": 42,
        }
    )
    headers = HEADERS[category]
    for ws in (sheet, example):
        ws.freeze_panes = "C2"
        ws.row_dimensions[1].height = 26
        ws.append(headers)
        for cell in ws[1]:
            label = cell.value
            cell.font = Font(color="FFFFFF", bold=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.fill = PatternFill(
                "solid", fgColor="086F68" if label in REQUIRED[category] else "254566"
            )
            ws.column_dimensions[cell.column_letter].width = (
                23
                if label in ("名称", "代号", "效果", "套装", "装备掉落", "道具掉落", "归属装备")
                else 14
            )
    for col, name in enumerate(headers, 1):
        if name in CHOICES:
            validation = DataValidation(
                type="list",
                formula1='"' + ",".join(CHOICES[name].values()) + '"',
                allow_blank=name not in REQUIRED[category],
                showErrorMessage=True,
            )
            validation.error = "请使用下拉列表中的选项"
            sheet.add_data_validation(validation)
            letter = get_column_letter(col)
            validation.add(f"{letter}2:{letter}{MAX_ROWS + 1}")
    example.append([sample.get(label) for label in headers])
    notes = [
        "请填写第一张表。本页仅作示例，不会导入。绿色表头为必填列，其余列可留空。",
        f"必填列为{'、'.join(REQUIRED[category])}。仅支持新增，最多 {MAX_ROWS} 行。请使用数值或文本，不要填写公式。",
        "百分比属性填数字，例如 15 表示 15%。可添加规则中已定义的属性列，表头使用属性中文名或英文代号。",
        "多项用中文顿号分隔。效果填写已有的效果代号。",
    ]
    if category == "items":
        notes.extend(
            [
                "编号留空时自动分配，手填时须为未占用的正整数。请在定制宝石管理页创建定制宝石。",
                "套装填写已有套装名称，最多两个。仅武器可填伤害类型，默认物理。",
            ]
        )
    else:
        notes.extend(
            [
                "代号是唯一的怪物标识，如 star_wolf。图鉴编号可留空。隐秘首领请选择“隐秘”。",
                "掉落格式为 名称:百分数，多项用顿号分隔，如 生锈铁剑:15、旧皮甲:5。归属装备仅填装备名称。",
                "导入后请在副本管理中配置遇怪权重或隐秘首领。",
            ]
        )
    for row, note in enumerate(notes, 4):
        example.merge_cells(start_row=row, start_column=1, end_row=row, end_column=10)
        cell = example.cell(row, 1, note)
        cell.font = Font(color="254566", bold=row == 4)
        example.row_dimensions[row].height = 24
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _read_rows(raw: bytes) -> list[tuple[int, dict]]:
    if not raw or len(raw) > MAX_BYTES:
        raise GameError("invalid", "请选择不超过 2 MiB 的 .xlsx 文件")
    with ZipFile(BytesIO(raw)) as archive:
        files = archive.infolist()
        if len(files) > 256 or sum(entry.file_size for entry in files) > 16 * 1024 * 1024:
            raise GameError("invalid", "工作簿解压后过大，请拆分文件")
        if any(entry.filename.endswith("vbaProject.bin") for entry in files):
            raise GameError("invalid", "请移除宏后另存为 .xlsx")
    book = load_workbook(BytesIO(raw), read_only=True, keep_links=False, data_only=False)
    try:
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        result = []
        headers = []
        for line, row in enumerate(sheet.iter_rows(), 1):
            if line > MAX_ROWS + 1 or len(row) > MAX_COLUMNS:
                raise GameError(
                    "invalid", f"最多允许 {MAX_ROWS} 行数据、{MAX_COLUMNS} 列，请清除多余行列"
                )
            values = {}
            for index, cell in enumerate(row):
                value = cell.value
                if isinstance(value, str):
                    value = value.strip()
                if value is None or value == "":
                    if line == 1:
                        headers.append("")
                    continue
                if (
                    cell.data_type in ("f", "e")
                    or isinstance(value, bool)
                    or not isinstance(value, (str, float, int))
                    or len(str(value)) > 2000
                ):
                    raise GameError(
                        "invalid",
                        f"第 {line} 行 {cell.coordinate} 仅支持数值或文本，请检查公式、错误值或过长内容",
                    )
                if line == 1:
                    label = ALIASES.get(value, str(value))
                    if label in headers:
                        raise GameError("invalid", f"表头「{label}」重复")
                    headers.append(label)
                else:
                    if index >= len(headers) or not headers[index]:
                        raise GameError("invalid", f"{cell.coordinate} 所在列缺少表头")
                    if isinstance(value, (int, float)) and "%" in cell.number_format:
                        # Excel 百分比格式将 15% 存为 0.15，规则使用百分数 15。
                        value = f"{value * 100:.12g}%"
                    elif isinstance(value, float) and value.is_integer():
                        value = int(value)
                    values[headers[index]] = value
            if line == 1:
                result.append((1, dict.fromkeys(filter(None, headers))))
            elif values:
                result.append((line, values))
        if len(result) < 2:
            raise GameError("invalid", "请在第一张工作表的表头下填写数据")
        return result
    finally:
        book.close()


def read_rows(raw: bytes) -> list[tuple[int, dict]]:
    try:
        return _read_rows(raw)
    except GameError:
        raise
    except Exception as exc:
        # 压缩包、XML、文档关系和样式错误均属于工作簿格式问题。
        raise GameError("invalid", "无法读取工作簿，请使用未加密的 .xlsx 模板") from exc


def _list(value) -> list[str]:
    return [part.strip() for part in re.split(r"[、,，;；\n]", str(value)) if part.strip()]


def _choice(row: dict, label: str, default: str = "") -> str:
    value = str(row.get(label, default))
    for key, text in CHOICES[label].items():
        if value.lower() in (key, text.lower()):
            return key
    raise ValueError(f"{label}应为{'、'.join(CHOICES[label].values())}")


def _number(value, label: str) -> float:
    try:
        n = float(str(value).removesuffix("%"))
        if math.isfinite(n) and abs(n) <= 10**12:
            return n
    except (ValueError, OverflowError):
        pass
    raise ValueError(f"{label}必须是绝对值不超过 10¹² 的有限数字")


def _integer(row: dict, label: str, default: int = 0) -> int:
    value = row.get(label, default)
    if not re.fullmatch(r"[0-9]+", str(value)) or int(value) > 2_147_483_647:
        raise ValueError(f"{label}必须为 0 至 2147483647 的整数")
    return int(value)


def _drops(value) -> list[dict]:
    drops = []
    for part in _list(value):
        name, sep, chance = part.replace("：", ":").rpartition(":")
        if not sep or not name.strip():
            raise ValueError("掉落请填写 名称:百分数，多项用顿号分隔")
        percent = _number(chance.strip(), "掉率")
        if not 0 <= percent <= 100:
            raise ValueError("掉率应在 0 至 100 之间")
        drops.append({"name": name.strip(), "chance": percent})
    return drops


def _record(category, row, stats_by_label):
    for label in REQUIRED[category]:
        if label not in row and not (label == "生命" and "hp" in row):
            raise ValueError(f"缺少{label}")
    stats = {stats_by_label[k]: _number(v, k) for k, v in row.items() if k in stats_by_label}
    name = str(row["名称"])
    if len(name) > 64 or "/" in name:
        raise ValueError("名称最多 64 个字符且不能含斜杠")
    effects = _list(row.get("效果", ""))
    if category == "items":
        slot = _choice(row, "部位")
        if slot != "weapon" and "伤害类型" in row:
            raise ValueError("只有武器可以填写伤害类型")
        number = _integer(row, "编号")
        if "编号" in row and not 0 < number < SPONSOR_ITEM_ID_START:
            raise ValueError("新装备编号请填 1 至 999999999 的整数，自动分配请留空")
        sets = _list(row.get("套装", ""))
        if len(sets) > 2 or len(set(sets)) != len(sets):
            raise ValueError("最多可填写两个不同的套装")
        return ItemDef(
            id=number,
            name=name,
            slot=slot,
            price=_integer(row, "价格"),
            damage_type=_choice(row, "伤害类型", "physical") if slot == "weapon" else None,
            stats=stats,
            sets=sets,
            effects=effects,
        )
    if stats.get("hp", 0) <= 0 or _integer(row, "等级", 1) == 0:
        raise ValueError("生命和等级须大于 0")
    return parse(
        "monsters",
        {
            "id": str(row["代号"]),
            "name": name,
            "kind": _choice(row, "种类", "normal"),
            "no": _integer(row, "图鉴编号") if "图鉴编号" in row else None,
            "level": _integer(row, "等级", 1),
            "coins": _integer(row, "代币"),
            "exp": _integer(row, "经验"),
            "stats": stats,
            "effects": effects,
            "rewards": _drops(row.get("装备掉落", "")),
            "prop_rewards": _drops(row.get("道具掉落", "")),
            "info_rewards": _list(row.get("归属装备", "")),
        },
    )


def records(category: Category, rows: list[tuple[int, dict]], data: RuleData):
    raw_headers = rows[0][1]
    fields = set(HEADERS[category]) - set(COMMON)
    stat_keys = {label: s.key for s in data.stats for label in (s.key, s.name)}
    unknown = set(raw_headers) - fields - stat_keys.keys()
    if unknown:
        raise GameError("invalid", "无法识别的列：" + "、".join(sorted(unknown)))
    stat_columns = [stat_keys[key] for key in raw_headers if key in stat_keys]
    if len(set(stat_columns)) != len(stat_columns):
        raise GameError("invalid", "同一属性只能填写一列")
    existing = getattr(data, category)
    names = {record.name for record in existing}
    ids = {record.id for record in existing}
    numbers = {m.no for m in data.monsters if m.no is not None}
    result, errors = [], []
    for line, values in rows[1:]:
        try:
            record = _record(category, values, stat_keys)
            if record.name in names:
                raise ValueError(f"名称「{record.name}」已存在或在表内重复")
            if (category == "monsters" or record.id) and record.id in ids:
                raise ValueError(f"编号或代号「{record.id}」重复")
            if category == "monsters" and record.no is not None:
                if record.no in numbers:
                    raise ValueError(f"图鉴编号 {record.no} 已存在或在表内重复")
                numbers.add(record.no)
            names.add(record.name)
            ids.add(record.id)
            result.append(record)
        except (GameError, ValueError) as exc:
            message = "填写的字段类型或数值不符合要求" if isinstance(exc, ValidationError) else str(exc)
            errors.append(f"第 {line} 行：{message}")
    if errors:
        raise GameError(
            "invalid", f"有 {len(errors)} 行不符合要求，整批未导入", problems=errors[:30]
        )
    return result


async def import_rows(editor, category: Category, rows, *, actor: str, apply: bool) -> dict:
    async with editor.uow.rules_transaction():
        row, data, _ = await editor.active()
        additions = records(category, rows, data)
        values = [*getattr(data, category), *additions]
        candidate = replace(data, **{category: values})
        if category == "items":
            explicit = {i.id for i in additions if i.id}
            if explicit:
                await editor.ensure_new_item_ids(data, explicit)
            # 预检只借用临时编号，校验失败不消耗永久序列。
            used = {i.id for i in values}
            free = (n for n in range(1, SPONSOR_ITEM_ID_START) if n not in used)
            probe = [i if i.id else i.model_copy(update={"id": next(free)}) for i in additions]
            candidate = replace(data, items=[*data.items, *probe])
        validate(candidate)
        compile_rules(candidate, row.id)
        if apply:
            if category == "items":
                for number in explicit:
                    editor.item_ids.register(number)
                for i in additions:
                    if not i.id:
                        i.id = await editor.item_ids.next_item_id()
                await editor.ensure_new_item_ids(data, {i.id for i in additions})
                candidate = replace(data, items=[*data.items, *additions])
            await editor.commit_live(
                row,
                candidate,
                [category],
                actor=actor,
                action="excel_import",
                target=f"{TITLES[category]}导入 {len(additions)} 条",
                after=[obj.model_dump(mode="json") for obj in additions],
            )
        return {
            "applied": apply,
            "records": [
                {
                    "row": line,
                    "key": obj.id or None,
                    "name": obj.name,
                    "kind": SLOT_LABELS[obj.slot] if category == "items" else KIND_LABELS[obj.kind],
                    "value": obj.price if category == "items" else obj.level,
                }
                for (line, _), obj in zip(rows[1:], additions, strict=True)
            ],
        }
