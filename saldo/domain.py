import calendar
import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

FIELD_NAMES = ("date", "type", "category", "amount", "comment")
TYPE_NAMES = {"income": "Доход", "expense": "Расход"}
MONTHS = (
    "янв.", "февр.", "мар.", "апр.", "май", "июнь",
    "июль", "авг.", "сент.", "окт.", "нояб.", "дек.",
)
MOSCOW = ZoneInfo("Europe/Moscow")


@dataclass(frozen=True)
class Operation:
    date: str
    type: str
    category: str
    amount_cents: int
    comment: str


def iso_date(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Укажите дату в формате ГГГГ-ММ-ДД.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Такой даты не существует.") from None


def validate_operation(fields):
    errors = {}
    raw_date = fields.get("date", "").strip()
    try:
        iso_date(raw_date)
    except ValueError as exc:
        errors["date"] = str(exc)
    kind = fields.get("type", "").strip()
    if kind not in TYPE_NAMES:
        errors["type"] = "Выберите доход или расход."
    category = " ".join(fields.get("category", "").split())
    if not category or len(category) > 80:
        errors["category"] = "Введите название категории длиной от 1 до 80 символов."
    amount = fields.get("amount", "").strip()
    cents = 0
    if re.fullmatch(r"[0-9]{1,10}(?:[.,][0-9]{1,2})?", amount):
        cents = int(Decimal(amount.replace(",", ".")) * 100)
    if cents <= 0:
        errors["amount"] = "Укажите положительную сумму до 9 999 999 999,99 ₽, с точностью до копеек."
    comment = fields.get("comment", "").strip()
    if not comment:
        errors["comment"] = "Укажите комментарий."
    elif len(comment) > 500:
        errors["comment"] = "Комментарий должен содержать не более 500 символов."
    if errors:
        return None, errors
    return Operation(raw_date, kind, category, cents, comment), {}


def parse_csv(content):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], ["Сохраните файл в кодировке UTF-8."]
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    records, errors = [], []
    labels = {"date": "Дата", "type": "Тип", "category": "Категория",
              "amount": "Сумма", "comment": "Комментарий"}
    line = 1
    try:
        if tuple(next(reader, [])) != FIELD_NAMES:
            return [], ["Строка 1: необходим заголовок date,type,category,amount,comment."]
        while True:
            line = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            if len(row) != len(FIELD_NAMES):
                errors.append(f"Строка {line}: ожидается 5 столбцов.")
                continue
            fields = dict(zip(FIELD_NAMES, row))
            kind = fields["type"].strip().casefold()
            fields["type"] = {"доход": "income", "расход": "expense"}.get(kind, kind)
            operation, invalid = validate_operation(fields)
            if invalid:
                errors.extend(f"Строка {line} · {labels[key]}: {message}"
                              for key, message in invalid.items())
            else:
                records.append(operation)
    except csv.Error:
        errors.append(f"Строка {line}: нарушен формат CSV.")
    if not records and not errors:
        errors.append("Файл не содержит операций.")
    return records, errors


def shares(rows, kind):
    grouped = defaultdict(int)
    for row in rows:
        if row["type"] == kind:
            grouped[row["category"]] += row["amount_cents"]
    total = sum(grouped.values())
    return [
        {"name": name, "cents": cents, "share": Decimal(cents) * 100 / total}
        for name, cents in sorted(grouped.items(), key=lambda item: (-item[1], item[0].casefold()))
    ]


def totals(rows):
    result = dict.fromkeys(TYPE_NAMES, 0)
    for row in rows:
        result[row["type"]] += row["amount_cents"]
    result["balance"] = result["income"] - result["expense"]
    return result


def compare(current, base):
    current_totals, base_totals = totals(current), totals(base)
    keys = [("Итого", "Доходы", "income"), ("Итого", "Расходы", "expense"),
            ("Итого", "Сальдо", "balance")]
    values = {key: (current_totals[key], base_totals[key]) for _, _, key in keys}
    grouped = defaultdict(lambda: [0, 0])
    for index, records in enumerate((current, base)):
        for row in records:
            grouped[(row["type"], row["category"])][index] += row["amount_cents"]
    for key in sorted(grouped, key=lambda pair: (pair[0] != "income", pair[1].casefold())):
        kind, name = key
        values[key] = grouped[key]
        keys.append((TYPE_NAMES[kind], name, key))
    result = []
    for group, name, key in keys:
        now, before = values[key]
        delta = now - before
        relative = Decimal(delta) * 100 / before if before else None
        result.append(dict(group=group, name=name, current=now, base=before,
                           delta=delta, relative=relative))
    return result


def month_end(day):
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def month_start(day):
    return day.replace(day=1)


def previous_month(day):
    if day.month > 1:
        return day.replace(month=day.month - 1, day=1)
    if day.year > 1:
        return date(day.year - 1, 12, 1)
    return date.min


def today():
    return datetime.now(MOSCOW).date()


def monthly(rows, start, end):
    grouped = defaultdict(lambda: dict.fromkeys(TYPE_NAMES, 0))
    for row in rows:
        grouped[row["date"][:7]][row["type"]] += row["amount_cents"]
    first, last = iso_date(start), iso_date(end)
    result = []
    for index in range(first.year * 12 + first.month - 1, last.year * 12 + last.month):
        year, month = divmod(index, 12)
        key = f"{year:04d}-{month + 1:02d}"
        result.append(dict(label=f"{MONTHS[month]} {year}", **grouped[key]))
    return result


def money(cents, signed=False, currency=True):
    whole, units = divmod(abs(cents), 100)
    sign = "−" if cents < 0 else "+" if cents > 0 and signed else ""
    grouped = f"{whole:,}".replace(",", "\u202f")
    return f"{sign}{grouped},{units:02d}" + ("\u00a0₽" if currency else "")


def percent(value, signed=False):
    if value is None:
        return "нет базы сравнения"
    rounded = value.quantize(Decimal("0.01"))
    sign = "−" if rounded < 0 else "+" if signed and rounded > 0 else ""
    return f"{sign}{abs(rounded):.2f}".replace(".", ",") + "\u00a0%"


def safe_csv_text(value):
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value
