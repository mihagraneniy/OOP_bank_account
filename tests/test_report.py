# tests/test_report.py
"""Модель отчёта: таблицы, преобразование значений, текст."""

import json
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pytest

from enums.enums import ReportKind, RiskLevel, TransactionStatus
from exceptions.exceptions import InvalidOperationError
from reports import Report, Table, plain

MOMENT = datetime(2025, 6, 15, 12, 0)


@pytest.fixture
def report():
    return Report(
        kind=ReportKind.CLIENT,
        title="Отчёт по клиенту: Иван",
        created_at=MOMENT,
        tables=(
            Table(
                name="accounts",
                title="Счета",
                columns=("валюта", "баланс"),
                rows=(("RUB", Decimal("1500.00")), ("USD", Decimal("20"))),
            ),
            Table(name="empty", title="Пусто", columns=("x",)),
        ),
    )


# ---------- plain ----------

@pytest.mark.parametrize(
    "value, expected",
    [
        (Decimal("1500.50"), "1500.50"),
        (MOMENT, "2025-06-15T12:00:00"),
        (UUID(int=1), "00000000-0000-0000-0000-000000000001"),
        (TransactionStatus.COMPLETED, "выполнена"),  # текст enum
        (RiskLevel.HIGH, "HIGH"),  # IntEnum — имя
        (5, 5),
        ("текст", "текст"),
        (None, None),
    ],
)
def test_plain(value, expected):
    assert plain(value) == expected


# ---------- Table ----------

def test_rows_as_dicts(report):
    assert report.table("accounts").as_dicts() == [
        {"валюта": "RUB", "баланс": "1500.00"},
        {"валюта": "USD", "баланс": "20"},
    ]


def test_row_length_must_match_columns():
    with pytest.raises(InvalidOperationError, match="строке 2"):
        Table("t", "Т", ("a", "b"), rows=(("1", "2"), ("только одно",)))


def test_table_needs_columns():
    with pytest.raises(InvalidOperationError):
        Table("t", "Т", columns=())


# ---------- Report ----------

def test_to_dict_is_json_ready(report):
    data = json.loads(json.dumps(report.to_dict(), ensure_ascii=False))

    assert data["kind"] == "CLIENT"
    assert data["created_at"] == "2025-06-15T12:00:00"
    assert data["tables"]["accounts"]["rows"][0]["баланс"] == "1500.00"
    assert data["tables"]["empty"]["rows"] == []


def test_to_text(report):
    text = report.to_text()

    assert text.startswith("Отчёт по клиенту: Иван\n=====")
    assert "Создан: 15.06.2025 12:00" in text
    assert "валюта  баланс" in text  # колонки выровнены
    assert "RUB     1500.00" in text
    assert "(нет данных)" in text


def test_unknown_table(report):
    with pytest.raises(InvalidOperationError, match="'nope'"):
        report.table("nope")


def test_table_names_unique():
    table = Table("same", "Т", ("x",))

    with pytest.raises(InvalidOperationError):
        Report(ReportKind.BANK, "Банк", tables=(table, table))


def test_kind_must_be_report_kind():
    with pytest.raises(InvalidOperationError):
        Report("CLIENT", "Клиент", tables=())
