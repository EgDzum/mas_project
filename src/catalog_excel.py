"""Lossless spreadsheet adapter for the existing five catalog schemas.

No planner, API client, scenario or benchmark writer is used here.
Editor-only coordinates/statuses live in a separate editor_metadata.json sidecar.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time
import json
import math
from pathlib import Path
import re
import shutil
from uuid import uuid4

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

from .catalog import LoadedDataset, load_catalogs
from .evidence import valid_url
from .schemas import CATALOG_KINDS, ITEM_PARSERS, SchemaError, parse_catalog
from .validator import validate_plan

ABSENT = object()
SHEETS = dict(zip(CATALOG_KINDS, ("Transport", "Stays", "Places", "Food", "Transfers")))
EDITOR_STATUS = ("unknown", "evidence_recorded", "synthetic_assumption", "needs_review")
AVAILABILITY = ("unknown", "available", "unavailable")
PRICE_KIND = ("unknown", "listed", "estimated", "free", "indicative_test_value", "synthetic_assumption")
PRICE_UNIT = ("adult_ticket", "room_night", "adult_visit", "adult_meal", "person_trip", "vehicle_trip", "group_storage", "group_trip")


@dataclass(frozen=True)
class Field:
    type: str = "str"
    required: bool = True  # nonblank in the spreadsheet; JSON nullable fields may be blank
    enum: tuple = ()
    note: str = ""


def f(type="str", required=True, enum=(), note=""):
    return Field(type, required, tuple(enum), note)


def state(*choices):
    return f(enum=choices, note="absent: ключ отсутствует; null: неизвестно; list/object: связанные строки, включая пустую структуру.")


PRICE = {"amount_kopecks": f("int", False, note="Целые копейки: 10000 = 100 рублей. Пусто = null, не ноль."),
         "currency": f(), "price_unit": f(enum=PRICE_UNIT), "price_kind": f(enum=PRICE_KIND),
         "includes_mandatory_fees": f("bool", False), "group_size_adults": f("int", False, note="#ABSENT удаляет необязательный ключ; пусто = null.")}


def price_columns(prefix):
    return {prefix+"."+k: v for k, v in PRICE.items()}


COMMON = {"notes": f(required=False), "confirmation_status": f(enum=EDITOR_STATUS, note="Рабочая пометка редактора. Не заменяет verified_fields и доказательства; сохраняется в editor_metadata.json."),
          "additional_sources.state": state("list"), "verified_fields.state": state("absent", "list"),
          "features.state": state("absent", "object"), "reviews.state": state("absent", "list"),
          "original_fields.state": state("absent", "object")}
ADDRESS = {"name": f(required=False), "city": f(), "address": f(required=False)}
STATION = {side+"."+key: f(required=False, note="Сохраняется именно это значение в записи поезда. ID точки должен присутствовать в Locations, если известен.")
           for side in ("from_station", "to_station") for key in ("id", "name", "city", "address")}
MAIN = {
    "transport": {"id": f(), "name": f(required=False), "mode": f(enum=("train",)),
        "direction": f(enum=("outbound", "return")), "service_date": f("date"), **STATION,
        "departure_at": f("timestamp", False), "arrival_at": f("timestamp", False), "seat_class": f(required=False),
        "availability_status": f(enum=AVAILABILITY)},
    "stays": {"id": f(), **ADDRESS, "check_in_date": f("date"), "check_out_date": f("date"),
        "check_in_from": f("time", False), "check_out_until": f("time", False), "room_type": f(required=False),
        "room_capacity_adults": f("int", False), "requested_adults": f("int"), "requested_rooms": f("int"),
        "breakfast_included": f("bool", False), "luggage_storage_available": f("bool", False),
        "availability_status": f(enum=AVAILABILITY), "luggage_price.state": state("absent", "null", "object"),
        **price_columns("luggage_price"), "breakfast_hours.state": state("absent", "list")},
    "places": {"id": f(), **ADDRESS, "category": f(required=False, note="Свободная строка в схеме; типичные значения museum/site/park/church."),
        "recommended_duration_minutes": f("int", False), "ticket_required": f("bool", False), "booking_required": f("bool", False),
        "availability_status": f(enum=AVAILABILITY), "opening_hours.state": state("list"),
        "booking_confirmations.state": state("absent", "list")},
    "food": {"id": f(), **ADDRESS, "meal_types.state": state("null", "list"), "recommended_duration_minutes": f("int", False),
        "reservation_required": f("bool", False), "price_basis": f(required=False), "opening_hours.state": state("list"),
        "booking_confirmations.state": state("absent", "list")},
    "transfers": {"id": f(), "from_id": f(), "to_id": f(), "applicable_date": f("date"),
        "mode": f(required=False, enum=("walk", "public_transport", "taxi")), "duration_minutes": f("int", False),
        "distance_meters": f("int", False), "duration_kind": f(enum=("unknown", "estimated", "timetable", "measured")),
        "walking_minutes": f("int", False), "vehicle_capacity_adults": f("int", False),
        "departure_windows.state": state("absent", "null", "list")},
}
for columns in MAIN.values():
    columns.update(price_columns("price"))
    columns.update(COMMON)

LINK = {"catalog": f(enum=CATALOG_KINDS), "object_id": f()}
INDEX = {"index": f("int", note="Порядок внутри родительского списка: уникальное целое >= 1. После удаления допустимы пропуски.")}
INTERVAL = {"start_at": f("timestamp"), "end_at": f("timestamp")}
RELATIONS = {
    "Sources": {**LINK, "role": f(enum=("primary", "additional")), **INDEX,
                "source_url": f(required=False), "checked_at": f("timestamp", False)},
    "SourceSupports": {**LINK, "source_index": f("int"), **INDEX, "value": f()},
    "Attributes": {**LINK, "field": f(enum=("meal_types", "verified_fields")), **INDEX, "value": f()},
    "OpeningHours": {**LINK, "field": f(enum=("opening_hours", "breakfast_hours")), **INDEX,
                     "date": f("date"), "status": f(enum=("unknown", "closed", "open")), "intervals.state": state("null", "list")},
    "OpeningIntervals": {**LINK, "field": f(enum=("opening_hours", "breakfast_hours")), "hours_index": f("int"), **INDEX, **INTERVAL},
    "DepartureWindows": {**LINK, **INDEX, **INTERVAL},
    "Bookings": {**LINK, **INDEX, "id": f(), **INTERVAL, "adults": f("int"), "source_url": f(required=False),
                 "checked_at": f("timestamp", False), "assumption_id": f(required=False)},
    "Reviews": {**LINK, **INDEX, "source_url": f(), "checked_at": f("timestamp", False), "summary": f(),
                "rating": f("float", False), "scale": f("float", False)},
    "Features": {**LINK, "name": f(enum=("culture", "food", "comfort", "quiet", "location")), "value": f("int")},
    "OriginalFields": {**LINK, "part": f("int"), "json": f(note="Служебное происхождение данных. Части одного объекта склеиваются по part; JSON сохраняется без потерь.")},
}
METADATA = {"catalog": f(enum=CATALOG_KINDS), "schema_version": f(enum=("0.1.0", "0.2.0")), "snapshot_id": f(),
            "is_template": f("bool"), "timezone": f(note="IANA, например Europe/Moscow. Одинаковый пояс во всех каталогах.")}
LOCATIONS = {"id": f(), "kind": f(enum=("station", "stays", "places", "food")),
             "latitude": f("float", False, note="WGS84, от -90 до 90. Неизвестно: обе координаты пусты."),
             "longitude": f("float", False, note="WGS84, от -180 до 180. Не вычисляется из адреса или URL."),
             "coordinate_status": f(enum=("unknown", "verified", "estimated", "synthetic_assumption")),
             "source_url": f(required=False), "checked_at": f("timestamp", False), "notes": f(required=False)}
LONGTEXT = {"key": f(), "part": f("int"), "text": f()}
ALL = {**{SHEETS[k]: v for k, v in MAIN.items()}, "Locations": LOCATIONS, **RELATIONS,
       "Metadata": METADATA, "LongText": LONGTEXT}
ABSENT_FIELDS = {(SHEETS[k], "price.group_size_adults") for k in CATALOG_KINDS} | {
    ("Transfers", "walking_minutes"), ("Transfers", "vehicle_capacity_adults"), ("Bookings", "assumption_id"),
    *(("Stays", "luggage_price."+k) for k in PRICE)}
ORDER = ["Transport", "Stays", "Places", "Food", "Locations", "Transfers", "Sources", "README",
         *[k for k in RELATIONS if k != "Sources"], "Metadata", "LongText"]


class WorkbookError(ValueError):
    def __init__(self, issues):
        self.issues = issues
        super().__init__("\n".join(f"Лист {x['sheet_number']} {x['sheet']}, строка {x['row']}, столбец {x['column']} ({x['field']}): {x['message']}" for x in issues))


def strict_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Повтор JSON-ключа: "+key)
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=unique, parse_constant=lambda v: (_ for _ in ()).throw(ValueError("Nonfinite JSON: "+v)))


def read_documents(path):
    docs = {k: strict_json((Path(path) / (k+".json")).read_text(encoding="utf-8")) for k in CATALOG_KINDS}
    for k, doc in docs.items():
        parse_catalog(doc, k)
    return docs


def get_path(row, path):
    value = row
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return ABSENT
        value = value[key]
    return value


def set_path(row, path, value):
    if value is ABSENT:
        return
    keys = path.split(".")
    for key in keys[:-1]:
        row = row.setdefault(key, {})
    row[keys[-1]] = value


def container_state(value):
    return "absent" if value is ABSENT else "null" if value is None else "list" if isinstance(value, list) else "object"


def locations_for(docs):
    nodes = {}
    for kind in ("stays", "places", "food"):
        nodes.update({r["id"]: kind for r in docs[kind]["items"]})
    for row in docs["transport"]["items"]:
        for key in ("from_station", "to_station"):
            if row[key]["id"] is not None:
                nodes.setdefault(row[key]["id"], "station")
    return [{"id": key, "kind": value, "latitude": None, "longitude": None, "coordinate_status": "unknown",
             "source_url": None, "checked_at": None, "notes": None} for key, value in sorted(nodes.items())]


@contextmanager
def scratch(parent):
    # Normal mkdir avoids the unusable Windows ACLs produced by tempfile here.
    parent = Path(parent).resolve()
    target = parent / (".catalog-editor-"+uuid4().hex)
    target.mkdir()
    try:
        yield target
    finally:
        if target.exists() and target.resolve().parent == parent and not target.is_symlink():
            shutil.rmtree(target)


def export_workbook(snapshot_dir, output):
    """JSON -> XLSX. All JSON keys, missing optional values and array order survive."""
    output = Path(output)
    if output.suffix.lower() != ".xlsx":
        raise ValueError("Выберите файл с расширением .xlsx")
    if output.exists():
        raise ValueError("Файл уже существует: "+str(output))
    docs = read_documents(snapshot_dir)
    sidecar = Path(snapshot_dir) / "editor_metadata.json"
    editor = strict_json(sidecar.read_text(encoding="utf-8")) if sidecar.exists() else {}
    if not isinstance(editor, dict) or (editor and (set(editor) != {"format_version", "locations", "confirmation_statuses"} or editor["format_version"] != "1.0")):
        raise ValueError("Неизвестный формат editor_metadata.json")
    if not isinstance(editor.get("confirmation_statuses", {}), dict):
        raise ValueError("confirmation_statuses должен быть объектом")
    for kind, values in editor.get("confirmation_statuses", {}).items():
        if kind not in docs or not isinstance(values, dict) or set(values) - {r["id"] for r in docs[kind]["items"]}:
            raise ValueError("Неизвестные ссылки confirmation_statuses в editor_metadata.json")
    wb = Workbook()
    wb.remove(wb.active)
    for name in ORDER:
        ws = wb.create_sheet(name)
        ws.append(list(ALL[name]) if name in ALL else ["Тема", "Инструкция"])
    long_counter = 0

    def add(name, values):
        nonlocal long_counter
        ws = wb[name]
        for col, key in enumerate(ALL[name], 1):
            value = values.get(key, ABSENT)
            if value is ABSENT:
                value = "#ABSENT"
            elif isinstance(value, str) and (ILLEGAL_CHARACTERS_RE.search(value) or "\ufffe" in value or "\uffff" in value):
                value = "#JSON:"+json.dumps(value, ensure_ascii=True)
            elif isinstance(value, str) and value.startswith(("#ABSENT", "#NULL", "#TEXT:", "#LONG:", "#JSON:")):
                value = "#TEXT:"+value
            if isinstance(value, str) and len(value) > 30000 and name != "LongText":
                long_counter += 1
                token = f"text_{long_counter:06d}"
                for part, offset in enumerate(range(0, len(value), 30000), 1):
                    add("LongText", {"key": token, "part": part, "text": value[offset:offset+30000]})
                value = "#LONG:"+token
            field = ALL[name][key]
            if field.type == "int" and type(value) is int and abs(value) >= 10**15:
                value = str(value)  # Excel numeric cells have only 15 significant decimal digits.
            if field.type == "float" and type(value) is float and float(format(value, ".16g")) != value:
                value = repr(value)
            if value is not None and field.type == "date" and isinstance(value, str) and not value.startswith("#"):
                value = date.fromisoformat(value)
            cell = ws.cell(ws.max_row+1 if col == 1 else ws.max_row, col, value)
            if isinstance(value, str):
                cell.data_type = "s"  # literal text, including strings beginning with '='

    for kind, doc in docs.items():
        add("Metadata", {"catalog": kind, **{k:v for k,v in doc.items() if k != "items"}})
        for raw in doc["items"]:
            owner = {"catalog": kind, "object_id": raw["id"]}
            values = {}
            for key in MAIN[kind]:
                values[key] = container_state(get_path(raw, key[:-6])) if key.endswith(".state") else get_path(raw, key)
            values["confirmation_status"] = editor.get("confirmation_statuses", {}).get(kind, {}).get(raw["id"],
                "synthetic_assumption" if raw["price"]["price_kind"] == "synthetic_assumption" else "unknown")
            add(SHEETS[kind], values)
            add("Sources", {**owner, "role": "primary", "index": 1, "source_url": raw["source_url"], "checked_at": raw["checked_at"]})
            for i, source in enumerate(raw["additional_sources"], 1):
                add("Sources", {**owner, "role": "additional", "index": i, "source_url": source["source_url"], "checked_at": source["checked_at"]})
                for j, value in enumerate(source["supports"], 1):
                    add("SourceSupports", {**owner, "source_index": i, "index": j, "value": value})
            for field in ("verified_fields", "meal_types"):
                for i, value in enumerate(raw.get(field) or [], 1):
                    add("Attributes", {**owner, "field": field, "index": i, "value": value})
            for field in ("opening_hours", "breakfast_hours"):
                for i, hours in enumerate(raw.get(field, []), 1):
                    add("OpeningHours", {**owner, "field": field, "index": i, "date": hours["date"], "status": hours["status"], "intervals.state": container_state(hours["intervals"])})
                    for j, interval in enumerate(hours["intervals"] or [], 1):
                        add("OpeningIntervals", {**owner, "field": field, "hours_index": i, "index": j, **interval})
            for field, sheet in (("booking_confirmations", "Bookings"), ("reviews", "Reviews"), ("departure_windows", "DepartureWindows")):
                for i, value in enumerate(raw.get(field) or [], 1):
                    add(sheet, {**owner, "index": i, **value})
            for key, value in raw.get("features", {}).items():
                add("Features", {**owner, "name": key, "value": value})
            if "original_fields" in raw:
                text = json.dumps(raw["original_fields"], ensure_ascii=False, allow_nan=False)
                for part, offset in enumerate(range(0, len(text), 30000), 1):
                    add("OriginalFields", {**owner, "part": part, "json": text[offset:offset+30000]})
    for row in editor.get("locations", locations_for(docs)):
        if set(row) != set(LOCATIONS):
            raise ValueError("Неизвестные/отсутствующие поля Locations в editor_metadata.json")
        add("Locations", row)
    instructions = [
        ("Формат", "Редактор 1.0; пять JSON-каталогов используют существующие схемы 0.1.0/0.2.0. Название Snapshot 2.0 не является schema_version."),
        ("Начальные данные", "Это копия Snapshot 1.0. Цены, наличие, координаты и доказательства автоматически не подтверждаются."),
        ("Редактирование", "Основные поля — Transport/Stays/Places/Food/Transfers. ID сохраняйте. Добавляйте связанные строки по catalog + object_id."),
        ("Пустые значения", "Пустая ячейка = null; 0 — известный ноль. #ABSENT означает отсутствие необязательного ключа. #NULL явно задаёт null."),
        ("Состояния списков", "В *.state: list/object означает связанную таблицу (без строк = []/{}), null — неизвестно, absent — ключ отсутствует. Не оставляйте дочерние строки при null/absent."),
        ("Даты и время", "Даты YYYY-MM-DD, местное время HH:MM. Полные времена текстом ISO 8601 со смещением, например 2026-10-17T10:20:00+03:00."),
        ("Деньги", "amount_kopecks в целых копейках; 10000 = 100 рублей. price_unit определяет единицу. Не подменяйте неизвестные цены нулями."),
        ("Источники", "Sources: primary — основной источник, additional — дополнительные. SourceSupports — поддерживаемые поля дополнительных источников; Attributes/verified_fields — поля основного."),
        ("Подтверждение", "confirmation_status — только рабочая пометка. Фактические подтверждения: source_url, checked_at, verified_fields, price_kind, availability_status, бронирования."),
        ("Часы работы", "OpeningHours по catalog/object_id/field/index; OpeningIntervals с hours_index. unknown + null; closed + list без интервалов; open + непустые интервалы."),
        ("Locations", "ID объектов и известных станций. Координаты WGS84 вводятся парой. Пустые координаты допустимы. Они сохраняются в editor_metadata.json, не в несовместимых полях каталогов."),
        ("Перемещения", "Transfers содержит только известные направленные связи на applicable_date. Заполнять все пары не требуется. Ничего не вычисляется из координат."),
        ("Новые строки", "Можно копировать строку, сменить ID и заполнить значения. Связанные источники/часы/атрибуты копируйте с новым object_id. Добавьте новую точку в Locations."),
        ("Удаление", "Удаляйте связанные строки вместе с объектом; после удаления интервала индексы могут иметь пропуски, но не повторы. Сортировка строк безопасна: порядок списков задаёт index."),
        ("Происхождение", "OriginalFields хранит исходный JSON блоками <=30000 знаков. Не редактируйте служебные блоки без необходимости. LongText — большие текстовые значения, ссылки #LONG:key."),
        ("Snapshot 2.0", "Перед новым снимком измените snapshot_id согласованно в пяти строках Metadata. Новая папка экспорта обязательна; существующие папки не перезаписываются."),
        ("Проверка", "CLI сообщает номер листа, строку, столбец и поле. Каталог проверяется существующим валидатором; без сценария и плана выполнимость поездки не оценивается."),
        ("Экспорт", r".\.venv\Scripts\python.exe -B scripts/catalog_excel.py to-json --input data/editable/snapshot_v2.xlsx --output data/snapshot_v2"),
    ]
    for row in instructions:
        wb["README"].append(row)
    for name in ORDER:
        _format_sheet(wb[name], ALL.get(name))
    wb.active = ORDER.index("README")
    # Validate the generated file with the same reader before publishing it.
    output.parent.mkdir(parents=True, exist_ok=True)
    with scratch(output.parent) as tmp:
        staged = tmp / "catalog.xlsx"
        wb.save(staged)
        roundtrip, _, _ = import_workbook(staged)
        if roundtrip != docs:
            raise ValueError("Внутренняя проверка JSON -> XLSX -> JSON выявила потерю данных")
        with output.open("xb") as stream:
            stream.write(staged.read_bytes())
    return {k: len(v["items"]) for k, v in docs.items()}


def _format_sheet(ws, columns):
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws.sheet_view.showGridLines = False
    ws.row_dimensions[1].height = 44
    for cell in ws[1]:
        cell.fill = PatternFill("solid", fgColor="244763")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    if not columns:
        ws.column_dimensions["A"].width = 25
        ws.column_dimensions["B"].width = 110
        for row in ws.iter_rows(min_row=2):
            row[1].alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[row[0].row].height = 55
        return
    if ws.max_row > 1:
        table = Table(displayName="Catalog_"+ws.title, ref=ws.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(table)
    for i, (key, field) in enumerate(columns.items(), 1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = 18 if field.type in {"int", "bool", "float", "date", "time"} else 32
        if key in {"notes", "summary", "price_basis", "json", "text"}:
            ws.column_dimensions[letter].width = 60
        note = field.note or "Поле существующей JSON-схемы."
        ws.cell(1, i).comment = Comment(note+"\nТип: "+field.type+". "+("Обязательно заполнить." if field.required else "Пусто = null; #ABSENT только для необязательных JSON-полей.")+ ("\nЗначения: "+", ".join(field.enum) if field.enum else ""), "Trip catalog editor")
        enum = field.enum or (("true", "false") if field.type == "bool" else ())
        if enum:
            formula = '"'+",".join(enum)+'"'
            dv = DataValidation(type="list", formula1=formula, allow_blank=not field.required)
            dv.errorTitle, dv.error = "Недопустимое значение", "Выберите значение из списка."
            dv.showErrorMessage = True
            ws.add_data_validation(dv)
            dv.add(f"{letter}2:{letter}10000")
        elif field.type in {"int", "float"}:
            minimum, maximum = (-90, 90) if key == "latitude" else (-180, 180) if key == "longitude" else (0, 10**15)
            dv = DataValidation(type="whole" if field.type == "int" else "decimal", operator="between", formula1=minimum, formula2=maximum, allow_blank=not field.required)
            # #ABSENT is valid for optional scalar fields; the importer supplies the authoritative type check.
            dv.showErrorMessage = False
            ws.add_data_validation(dv)
            dv.add(f"{letter}2:{letter}10000")
        for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
            cell = row[0]
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if field.type == "date":
                cell.number_format = "yyyy-mm-dd"
            elif field.type == "time":
                cell.number_format = "hh:mm"
            elif "amount_kopecks" in key:
                cell.number_format = '#,##0" коп."'
            elif field.type == "int":
                cell.number_format = "0"
            elif field.type == "float":
                cell.number_format = "0.000000" if key in {"latitude", "longitude"} else "0.00"
            elif field.type == "timestamp":
                cell.number_format = "@"
            if cell.value == "#ABSENT":
                cell.font = Font(color="89939D", italic=True)
            if key == "source_url" and isinstance(cell.value, str) and valid_url(cell.value):
                cell.hyperlink = cell.value
                cell.font = Font(color="0563C1", underline="single")
        if field.required:
            last = get_column_letter(len(columns))
            rule = FormulaRule(formula=[f'AND(COUNTA($A2:${last}2)>0,LEN({letter}2)=0)'], fill=PatternFill("solid", fgColor="FFE6CC"))
            ws.conditional_formatting.add(f"{letter}2:{letter}10000", rule)
        if key == "id":
            duplicate = f'AND({letter}2<>"",COUNTIF(${letter}$2:${letter}$10000,{letter}2)>1)'
            if ws.title == "Bookings":
                duplicate = f'AND({letter}2<>"",COUNTIFS($A$2:$A$10000,$A2,$B$2:$B$10000,$B2,${letter}$2:${letter}$10000,{letter}2)>1)'
            ws.conditional_formatting.add(f"{letter}2:{letter}10000", FormulaRule(
                formula=[duplicate], fill=PatternFill("solid", fgColor="FFC7CE")))
    if ws.title == "Attributes":
        # verified_fields is free text; only meal_types has a fixed enumeration.
        for row in range(2, ws.max_row+1):
            if ws.cell(row, 3).value == "meal_types":
                dv = DataValidation(type="list", formula1='"breakfast,lunch,dinner,snack"')
                dv.showErrorMessage = True
                ws.add_data_validation(dv)
                dv.add(f"E{row}")


class Reader:
    def __init__(self, path):
        self.wb = load_workbook(path, data_only=False)
        self.issues, self.rows, self.used, self.origins = [], {}, set(), {}
        for name in ALL:
            if name not in self.wb.sheetnames:
                self.error(name, 1, "A", "Отсутствует обязательный лист")
        for name in self.wb.sheetnames:
            if name not in {*ALL, "README"}:
                self.error(name, 1, "A", "Неизвестный лист: данные не будут молча отброшены")
        self.longtexts = {}
        if not self.issues:
            self.rows["LongText"] = self.read_sheet("LongText", resolve=False)
            grouped = defaultdict(list)
            for r in self.rows["LongText"]:
                grouped[r["key"]].append(r)
            for key, parts in grouped.items():
                parts = self.sorted(parts, "part", "LongText")
                self.longtexts[key] = "".join(r["text"] or "" for r in parts)
            for name in ALL:
                if name != "LongText":
                    self.rows[name] = self.read_sheet(name)
        self.raise_errors()

    def error(self, sheet, row, field, message):
        columns = list(ALL.get(sheet, {}))
        column = get_column_letter(columns.index(field)+1) if field in columns else field if re.fullmatch("[A-Z]+", field) else "A"
        self.issues.append({"sheet_number": self.wb.sheetnames.index(sheet)+1 if sheet in self.wb.sheetnames else 0,
                            "sheet": sheet, "row": row, "column": column, "field": field, "message": message})

    def raise_errors(self):
        if self.issues:
            raise WorkbookError(self.issues)

    def decode(self, cell, field, resolve):
        value = cell.value
        if cell.data_type == "f":
            raise ValueError("Формулы не поддерживаются; вставьте значение")
        if isinstance(value, str):
            if value.startswith("#TEXT:"):
                value = value[6:]
            elif value.startswith("#LONG:") and resolve:
                key = value[6:]
                if key not in self.longtexts:
                    raise ValueError("Неизвестная ссылка LongText: "+key)
                value = self.longtexts[key]
                if value.startswith("#TEXT:"):
                    value = value[6:]
                elif value.startswith("#JSON:"):
                    value = strict_json(value[6:])
            elif value.startswith("#JSON:"):
                value = strict_json(value[6:])
            elif value == "#ABSENT":
                header = cell.parent.cell(1, cell.column).value
                if (cell.parent.title, header) not in ABSENT_FIELDS:
                    raise ValueError("Это поле не допускает отсутствующего ключа. Для *.state выберите absent без #, если это разрешено.")
                return ABSENT
            elif value == "#NULL":
                value = None
        if value is None or value == "":
            if field.required:
                raise ValueError("Не заполнено обязательное поле")
            return None
        if field.type == "str":
            if not isinstance(value, str):
                raise ValueError("Ожидалась строка")
        elif field.type == "bool":
            if type(value) is not bool:
                if isinstance(value, str) and value.lower() in {"true", "false"}:
                    value = value.lower() == "true"
                else:
                    raise ValueError("Ожидалось true/false или пусто")
        elif field.type in {"int", "float"}:
            if type(value) is bool:
                raise ValueError("Логическое значение не является числом")
            if isinstance(value, str) and re.fullmatch(r"-?\d+", value) and field.type == "int":
                value = int(value)
            elif isinstance(value, str) and field.type == "float":
                value = float(value)
            if type(value) not in {int, float} or not math.isfinite(value):
                raise ValueError("Ожидалось конечное число")
            if field.type == "int":
                if int(value) != value:
                    raise ValueError("Ожидалось целое число")
                value = int(value)
        elif field.type == "date":
            if isinstance(value, datetime):
                if value.time() != time():
                    raise ValueError("Дата должна быть без времени")
                value = value.date()
            if isinstance(value, date):
                value = value.isoformat()
            if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError("Ожидалась дата YYYY-MM-DD")
            date.fromisoformat(value)
        elif field.type == "time":
            if isinstance(value, time):
                if value.second or value.microsecond or value.tzinfo:
                    raise ValueError("Локальное время должно иметь точность до минут")
                value = value.strftime("%H:%M")
            if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                raise ValueError("Ожидалось локальное время HH:MM")
        elif field.type == "timestamp":
            if not isinstance(value, str):
                raise ValueError("Нужен текст ISO 8601 с часовым поясом; Excel datetime теряет смещение")
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("Временная отметка должна содержать часовой пояс")
        if field.enum and value not in field.enum:
            raise ValueError("Допустимы: "+", ".join(field.enum))
        return value

    def read_sheet(self, name, resolve=True):
        ws, specs = self.wb[name], ALL[name]
        header = [c.value for c in ws[1]]
        if header != list(specs):
            # Fixed header contract avoids silent loss and ambiguous field-to-cell diagnostics.
            expected = list(specs)
            first = next((i+1 for i in range(max(len(header),len(expected)))
                          if (header[i] if i < len(header) else None) != (expected[i] if i < len(expected) else None)), 1)
            self.error(name, 1, get_column_letter(first), "Заголовки изменены. Ожидалось: "+", ".join(specs))
            return []
        rows = []
        for cells in ws.iter_rows(min_row=2):
            if all(c.value is None for c in cells):
                continue
            row = {"_row": cells[0].row, "_sheet": name}
            for cell, (key, field) in zip(cells, specs.items()):
                try:
                    row[key] = self.decode(cell, field, resolve)
                except (ValueError, TypeError, OverflowError) as exc:
                    self.error(name, cell.row, key, str(exc))
                    row[key] = None
            rows.append(row)
        return rows

    def sorted(self, rows, field="index", sheet=None):
        seen = set()
        for r in rows:
            n = r[field]
            if type(n) is not int or n < 1 or n in seen:
                self.error(sheet or r["_sheet"], r["_row"], field, "Индекс должен быть уникальным целым >= 1 внутри списка")
            seen.add(n)
        return sorted(rows, key=lambda r: r[field] if type(r[field]) is int else 0)

    def take(self, name, kind, obj, **filters):
        rows = [r for r in self.rows[name] if r["catalog"] == kind and r["object_id"] == obj and all(r[k] == v for k,v in filters.items())]
        self.used.update((name, r["_row"]) for r in rows)
        return rows

    def origin(self, kind, obj, path, row, field):
        self.origins[kind, obj, path] = (row["_sheet"], row["_row"], field)

    def schema_error(self, kind, rows, exc):
        match = re.match(r"\$\.items\[(\d+)\]\.?(.*)", exc.path)
        if match:
            i, path = int(match[1]), match[2]
            obj = rows[i].get("id")
            key = (kind, obj, path)
            origin = self.origins.get(key)
            if origin is None:
                candidates = [(len(p), origin) for (k,o,p),origin in self.origins.items() if k == kind and o == obj and (path.startswith(p+".") or path.startswith(p+"["))]
                origin = max(candidates, default=(0, (SHEETS[kind], i+2, path.split(".")[0])), key=lambda pair: pair[0])[1]
            self.error(*origin, exc.message)
        else:
            meta = next(r for r in self.rows["Metadata"] if r["catalog"] == kind)
            self.error("Metadata", meta["_row"], exc.path.removeprefix("$."), exc.message)


def import_workbook(path):
    """Read, reconstruct and validate without writing any file."""
    reader = Reader(path)
    documents, statuses = {}, {}
    owners = {}
    for kind in CATALOG_KINDS:
        for r in reader.rows[SHEETS[kind]]:
            obj = r["id"]
            if obj in owners:
                reader.error(SHEETS[kind], r["_row"], "id", "Повтор ID между объектами каталогов")
            owners[obj] = kind
    for name in RELATIONS:
        for r in reader.rows[name]:
            if owners.get(r["object_id"]) != r["catalog"]:
                reader.error(name, r["_row"], "object_id", "Неизвестный объект или неверный catalog")
    reader.raise_errors()

    def clean(r, omit=()):
        return {k:v for k,v in r.items() if k not in {"catalog", "object_id", "index", "_row", "_sheet", *omit} and v is not ABSENT}

    for kind in CATALOG_KINDS:
        meta = [r for r in reader.rows["Metadata"] if r["catalog"] == kind]
        if len(meta) != 1:
            reader.error("Metadata", meta[-1]["_row"] if meta else 1, "catalog", "Нужна ровно одна строка для "+kind)
            continue
        doc = {k:v for k,v in clean(meta[0]).items()}
        doc["items"] = []
        statuses[kind] = {}
        for r in reader.rows[SHEETS[kind]]:
            obj, raw = r["id"], {}
            statuses[kind][obj] = r["confirmation_status"]
            for key in MAIN[kind]:
                if key.endswith(".state") or key == "confirmation_status" or key.startswith("luggage_price."):
                    continue
                set_path(raw, key, r[key])
                reader.origin(kind, obj, key, r, key)
            primary = reader.take("Sources", kind, obj, role="primary")
            if len(primary) > 1:
                reader.error("Sources", primary[-1]["_row"], "role", "У объекта может быть только один основной источник")
            for row in primary:
                if row["index"] != 1:
                    reader.error("Sources", row["_row"], "index", "Для основного источника index = 1")
            source = primary[0] if primary else None
            for key in ("source_url", "checked_at"):
                raw[key] = source[key] if source else None
                if source:
                    reader.origin(kind, obj, key, source, key)

            def apply(field, value, children=False):
                s = r[field+".state"]
                reader.origin(kind, obj, field, r, field+".state")
                if s in {"absent", "null"} and children:
                    reader.error(SHEETS[kind], r["_row"], field+".state", "Есть связанные значения, но состояние "+s)
                if s != "absent":
                    raw[field] = None if s == "null" else value

            additional = reader.sorted(reader.take("Sources", kind, obj, role="additional"))
            sources = []
            for i, row in enumerate(additional):
                supports = reader.sorted(reader.take("SourceSupports", kind, obj, source_index=row["index"]))
                sources.append({"source_url": row["source_url"], "checked_at": row["checked_at"], "supports": [s["value"] for s in supports]})
                for field in ("source_url", "checked_at"):
                    reader.origin(kind, obj, f"additional_sources[{i}].{field}", row, field)
                for j, support in enumerate(supports):
                    reader.origin(kind, obj, f"additional_sources[{i}].supports[{j}]", support, "value")
            apply("additional_sources", sources, bool(sources))
            for field in ("verified_fields", "meal_types"):
                if field+".state" in r:
                    values = reader.sorted(reader.take("Attributes", kind, obj, field=field))
                    apply(field, [v["value"] for v in values], bool(values))
                    for i, value in enumerate(values):
                        reader.origin(kind, obj, f"{field}[{i}]", value, "value")
            for field in ("opening_hours", "breakfast_hours"):
                if field+".state" not in r:
                    continue
                values = reader.sorted(reader.take("OpeningHours", kind, obj, field=field))
                hours = []
                for i, value in enumerate(values):
                    intervals = reader.sorted(reader.take("OpeningIntervals", kind, obj, field=field, hours_index=value["index"]))
                    if value["intervals.state"] == "null" and intervals:
                        reader.error("OpeningHours", value["_row"], "intervals.state", "При null не должно быть интервалов")
                    hours.append({"date": value["date"], "status": value["status"],
                                  "intervals": None if value["intervals.state"] == "null" else [{k:v[k] for k in INTERVAL} for v in intervals]})
                    for key in ("date", "status"):
                        reader.origin(kind, obj, f"{field}[{i}].{key}", value, key)
                    reader.origin(kind, obj, f"{field}[{i}].intervals", value, "intervals.state")
                    for j, interval in enumerate(intervals):
                        reader.origin(kind, obj, f"{field}[{i}].intervals[{j}]", interval, "start_at")
                        for key in INTERVAL:
                            reader.origin(kind, obj, f"{field}[{i}].intervals[{j}].{key}", interval, key)
                apply(field, hours, bool(hours))
            for field, sheet in (("booking_confirmations", "Bookings"), ("reviews", "Reviews"), ("departure_windows", "DepartureWindows")):
                if field+".state" not in r:
                    continue
                values = reader.sorted(reader.take(sheet, kind, obj))
                if sheet == "Bookings":
                    seen = set()
                    for value in values:
                        if value["id"] in seen:
                            reader.error("Bookings", value["_row"], "id", "Повтор ID бронирования у объекта")
                        seen.add(value["id"])
                apply(field, [clean(v) for v in values], bool(values))
                for i, value in enumerate(values):
                    reader.origin(kind, obj, f"{field}[{i}]", value, "rating" if sheet == "Reviews" else "start_at")
                    for key in clean(value):
                        reader.origin(kind, obj, f"{field}[{i}].{key}", value, key)
            features = reader.take("Features", kind, obj)
            if len({v["name"] for v in features}) != len(features):
                reader.error("Features", features[-1]["_row"], "name", "Повтор признака у объекта")
            apply("features", {v["name"]:v["value"] for v in features}, bool(features))
            for value in features:
                reader.origin(kind, obj, "features."+value["name"], value, "value")
            parts = reader.sorted(reader.take("OriginalFields", kind, obj), "part")
            try:
                original = strict_json("".join(v["json"] for v in parts)) if parts else {}
                apply("original_fields", original, bool(parts))
            except (ValueError, TypeError) as exc:
                reader.error("OriginalFields", parts[0]["_row"] if parts else 1, "json", str(exc))
            if "luggage_price.state" in r:
                price = {}
                for key in PRICE:
                    if r["luggage_price."+key] is not ABSENT:
                        price[key] = r["luggage_price."+key]
                    reader.origin(kind, obj, "luggage_price."+key, r, "luggage_price."+key)
                apply("luggage_price", price, any(v is not None and v is not ABSENT for v in price.values()))
            doc["items"].append(raw)
        documents[kind] = doc
    for name in RELATIONS:
        for row in reader.rows[name]:
            if (name, row["_row"]) not in reader.used:
                reader.error(name, row["_row"], "object_id", "Связанная строка не имеет подходящего родителя/поля/индекса")
    reader.raise_errors()
    catalogs = {}
    for kind, doc in documents.items():
        try:
            catalogs[kind] = parse_catalog(doc, kind)
        except SchemaError as exc:
            reader.schema_error(kind, doc["items"], exc)
    reader.raise_errors()
    # Reuse the actual repository validator; a catalog editor has no scenario or plan.
    report = validate_plan(LoadedDataset(Path("."), "catalog_editor", catalogs=catalogs)).to_dict()
    for problem in report["violations"]:
        obj = problem.get("object_id")
        kind = owners.get(obj)
        if kind:
            r = next(r for r in reader.rows[SHEETS[kind]] if r["id"] == obj)
            field = ("to_id" if (problem.get("path") or "").endswith(".to_id") else "from_id") if problem["code"] == "INVALID_TRANSFER_ENDPOINT" else "id"
            reader.error(SHEETS[kind], r["_row"], field, problem["message"])
        else:
            station_row = next(((r,side) for r in reader.rows["Transport"] for side in ("from_station", "to_station")
                                if r[side+".id"] == obj), None) if obj else None
            if station_row:
                reader.error("Transport", station_row[0]["_row"], station_row[1]+".id", problem["message"])
            else:
                reader.error("Metadata", 2, "snapshot_id", problem["message"])
    for kind, doc in documents.items():
        for i, row in enumerate(doc["items"]):
            def issue(field, message):
                origin = reader.origins.get((kind, row["id"], field), (SHEETS[kind], reader.rows[SHEETS[kind]][i]["_row"], field))
                reader.error(*origin, message)
            if kind == "transport" and row["departure_at"] and row["arrival_at"]:
                departure = datetime.fromisoformat(row["departure_at"].replace("Z", "+00:00"))
                arrival = datetime.fromisoformat(row["arrival_at"].replace("Z", "+00:00"))
                if arrival <= departure:
                    issue("arrival_at", "Прибытие должно быть позже отправления")
                from .evidence import local_zone
                if departure.astimezone(local_zone(doc["timezone"])).date().isoformat() != row["service_date"]:
                    issue("service_date", "Дата отправления не совпадает с service_date в часовом поясе каталога")
            if kind == "stays" and row["check_out_date"] <= row["check_in_date"]:
                issue("check_out_date", "Дата выезда должна быть позже даты заезда")
            units = {"transport":{"adult_ticket"}, "stays":{"room_night"}, "places":{"adult_visit"},
                     "food":{"adult_meal"}, "transfers":{"person_trip","vehicle_trip","group_trip"}}
            if row["price"]["price_unit"] not in units[kind]:
                issue("price.price_unit", "Единица цены не подходит для типа объекта")
            if kind == "stays" and row.get("luggage_price") is not None and row["luggage_price"]["price_unit"] != "group_storage":
                issue("luggage_price.price_unit", "Хранение багажа использует group_storage")
            if row["source_url"] is not None and not valid_url(row["source_url"]):
                issue("source_url", "Некорректный HTTP(S) URL источника")
            for field in ("additional_sources", "reviews", "booking_confirmations"):
                for j, source in enumerate(row.get(field, [])):
                    if source.get("source_url") is not None and not valid_url(source["source_url"]):
                        issue(f"{field}[{j}].source_url", "Некорректный HTTP(S) URL источника")
    expected_nodes = {r["id"]:r["kind"] for r in locations_for(documents)}
    location_ids, locations = set(), []
    for r in reader.rows["Locations"]:
        node = r["id"]
        if node in location_ids:
            reader.error("Locations", r["_row"], "id", "Повтор ID точки")
        location_ids.add(node)
        if expected_nodes.get(node) != r["kind"]:
            reader.error("Locations", r["_row"], "id", "ID/тип не соответствует объекту или станции в каталогах")
        lat, lon = r["latitude"], r["longitude"]
        if (lat is None) != (lon is None):
            reader.error("Locations", r["_row"], "latitude" if lat is None else "longitude", "Координаты заполняются парой")
        for key, value, bound in (("latitude", lat, 90), ("longitude", lon, 180)):
            if value is not None and (type(value) not in {int,float} or not math.isfinite(value) or abs(value) > bound):
                reader.error("Locations", r["_row"], key, f"Координата должна быть в диапазоне {-bound}..{bound}")
        if r["source_url"] is not None and not valid_url(r["source_url"]):
            reader.error("Locations", r["_row"], "source_url", "Некорректный URL")
        if r["coordinate_status"] == "verified" and (lat is None or not r["source_url"] or not r["checked_at"]):
            reader.error("Locations", r["_row"], "coordinate_status", "Для verified нужны координаты, источник и время проверки")
        locations.append(clean(r))
    for node in sorted(set(expected_nodes)-location_ids):
        reader.error("Locations", 1, "id", "Отсутствует строка точки: "+node)
    reader.raise_errors()
    editor = {"format_version": "1.0", "locations": locations, "confirmation_statuses": statuses}
    quality = {kind: {
        "price_amount_missing": sum(r["price"]["amount_kopecks"] is None for r in doc["items"]),
        "price_kind_unknown_or_test": sum(r["price"]["price_kind"] in {"unknown", "indicative_test_value", "synthetic_assumption"} for r in doc["items"]),
        "mandatory_fees_not_confirmed": sum(r["price"]["includes_mandatory_fees"] is not True for r in doc["items"]),
        "availability_unknown": sum(r.get("availability_status") == "unknown" for r in doc["items"]),
        "primary_source_timestamp_missing": sum(r["checked_at"] is None for r in doc["items"]),
        "verified_fields_empty": sum(not r.get("verified_fields") for r in doc["items"]),
    } for kind, doc in documents.items()}
    quality["locations"] = {"coordinates_missing": sum(r["latitude"] is None for r in locations)}
    validation = {"scope": "catalog_only", "catalogs_valid": True, "trip_feasibility_evaluated": False,
                  "counts": {k:len(d["items"]) for k,d in documents.items()}, "quality": quality, "existing_validator": report,
                  "note": "Отсутствующие сценарий и план ожидаемы: incomplete существующего валидатора не означает ошибку каталогов."}
    return documents, editor, validation


def import_to_json(workbook, output):
    """Publish all files together into a NEW directory after all checks have passed."""
    output = Path(output).resolve()
    root = Path(__file__).resolve().parents[1]
    for forbidden in (root/"data/snapshot", root/"data/benchmark", root/"data/scenarios", root/"data/reference_plans", root/"evaluation", root/"runs", root/"reports"):
        if output == forbidden or output.is_relative_to(forbidden):
            raise ValueError("Защищённая папка не может быть целью импорта: "+str(output))
    if output.exists():
        raise ValueError("Папка уже существует; выберите новую: "+str(output))
    docs, editor, validation = import_workbook(workbook)
    output.parent.mkdir(parents=True, exist_ok=True)
    with scratch(output.parent) as temp:
        staged = temp / "snapshot"
        staged.mkdir()
        for name, value in {**docs, "editor_metadata": editor, "validation_report": validation}.items():
            (staged/(name+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        load_catalogs(staged)  # use the production loader on serialized output too
        staged.rename(output)
    return validation
