# reports/report.py
"""Отчёт = заголовок + таблицы.

Один формат данных — три вида вывода: текст (to_text),
JSON (to_dict → json) и CSV (as_dicts → csv).
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from enums.enums import ReportKind
from exceptions.exceptions import InvalidOperationError
from validators import BaseValidator


def plain(value):
    """Значение ячейки → то, что понимают JSON и CSV.

    Decimal → "1500.00" (строкой, чтобы не потерять копейки),
    datetime → "2025-06-15T12:00:00", UUID → строка,
    Enum → его текст ("выполнена") или имя ("HIGH"), если значение — число.
    """
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value if isinstance(value.value, str) else value.name
    return value


@dataclass(frozen=True)
class Table:
    """Таблица отчёта.

    name  — короткое имя латиницей: из него сделаем имя CSV-файла;
    title — заголовок для людей.
    """

    name: str
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple, ...] = ()

    def __post_init__(self) -> None:
        BaseValidator.validate_non_empty_str(self.name, "name")
        BaseValidator.validate_non_empty_str(self.title, "title")
        if not self.columns:
            raise InvalidOperationError(
                "У таблицы должна быть хотя бы одна колонка"
            )
        for number, row in enumerate(self.rows, start=1):
            if len(row) != len(self.columns):
                raise InvalidOperationError(
                    f"Таблица {self.name}: в строке {number} "
                    f"{len(row)} значений, а колонок {len(self.columns)}"
                )

    def as_dicts(self) -> list[dict]:
        """Строки как словари {колонка: значение} — для JSON и CSV."""
        return [
            dict(zip(self.columns, (plain(value) for value in row)))
            for row in self.rows
        ]


@dataclass(frozen=True)
class Report:
    """Отчёт: вид, заголовок, таблицы и время создания."""

    kind: ReportKind
    title: str
    tables: tuple[Table, ...]
    created_at: datetime = field(default_factory=datetime.now)

    def __post_init__(self) -> None:
        BaseValidator.validate_type(self.kind, ReportKind, "kind")
        BaseValidator.validate_non_empty_str(self.title, "title")
        names = [table.name for table in self.tables]
        if len(names) != len(set(names)):
            raise InvalidOperationError(f"Имена таблиц повторяются: {names}")

    def table(self, name: str) -> Table:
        for table in self.tables:
            if table.name == name:
                return table
        raise InvalidOperationError(f"В отчёте нет таблицы {name!r}")

    def to_dict(self) -> dict:
        """Весь отчёт простыми типами — готов для json.dumps."""
        return {
            "kind": self.kind.name,
            "title": self.title,
            "created_at": self.created_at.isoformat(),
            "tables": {
                table.name: {
                    "title": table.title,
                    "columns": list(table.columns),
                    "rows": table.as_dicts(),
                }
                for table in self.tables
            },
        }

    def to_text(self) -> str:
        """Отчёт для чтения глазами: таблицы с выровненными колонками."""
        lines = [
            self.title,
            "=" * len(self.title),
            f"Создан: {self.created_at:%d.%m.%Y %H:%M}",
        ]
        for table in self.tables:
            lines += ["", table.title, "-" * len(table.title)]
            if not table.rows:
                lines.append("(нет данных)")
                continue

            cells = [list(table.columns)] + [
                ["" if value is None else str(plain(value)) for value in row]
                for row in table.rows
            ]
            widths = [
                max(len(row[column]) for row in cells)
                for column in range(len(table.columns))
            ]
            for row in cells:
                line = "  ".join(
                    cell.ljust(width) for cell, width in zip(row, widths)
                )
                lines.append(line.rstrip())
        return "\n".join(lines)
