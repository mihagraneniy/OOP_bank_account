# tests/test_report_export.py
"""Экспорт отчёта: JSON, CSV (для Excel), текст."""

import csv
import json
from datetime import datetime
from decimal import Decimal

import pytest

from enums.enums import ReportKind
from exceptions.exceptions import InvalidOperationError
from reports import Report, Table, export_to_csv, export_to_json, export_to_text


@pytest.fixture
def report():
    return Report(
        kind=ReportKind.CLIENT,
        title="Отчёт по клиенту: Иван",
        created_at=datetime(2025, 6, 15, 12, 0),
        tables=(
            Table(
                name="accounts",
                title="Счета",
                columns=("валюта", "баланс", "комментарий"),
                rows=(
                    ("RUB", Decimal("1500.50"), "основной; зарплатный"),
                    ("USD", Decimal("20"), None),
                ),
            ),
            Table(name="empty", title="Пусто", columns=("x",)),
        ),
    )


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file, delimiter=";"))


# ---------- JSON ----------

def test_json_round_trip(report, tmp_path):
    path = export_to_json(report, tmp_path / "client.json")

    assert json.loads(path.read_text(encoding="utf-8")) == report.to_dict()


def test_json_is_readable(report, tmp_path):
    path = export_to_json(report, tmp_path / "client.json")
    text = path.read_text(encoding="utf-8")

    assert "Иван" in text  # кириллица как есть, не И
    assert '\n  "title"' in text  # с отступами


def test_json_creates_folders(report, tmp_path):
    path = export_to_json(report, tmp_path / "a" / "b" / "client.json")

    assert path.exists()


# ---------- CSV ----------

def test_csv_file_per_table(report, tmp_path):
    paths = export_to_csv(report, tmp_path)

    assert [p.name for p in paths] == ["client_accounts.csv", "client_empty.csv"]


def test_csv_content(report, tmp_path):
    accounts, _ = export_to_csv(report, tmp_path)

    assert read_csv(accounts) == [
        {
            "валюта": "RUB",
            "баланс": "1500.50",
            "комментарий": "основной; зарплатный",  # «;» внутри — в кавычках
        },
        {"валюта": "USD", "баланс": "20", "комментарий": ""},  # None → пусто
    ]


def test_csv_for_excel(report, tmp_path):
    accounts, _ = export_to_csv(report, tmp_path)
    raw = accounts.read_bytes()

    assert raw.startswith(b"\xef\xbb\xbf")  # BOM
    assert raw.count(b"\r\n") == 3  # заголовок + 2 строки
    assert b"\r\r\n" not in raw  # без лишних \r


def test_empty_table_has_only_header(report, tmp_path):
    _, empty = export_to_csv(report, tmp_path)

    # read_bytes, а не read_text: read_text превратил бы \r\n в \n.
    assert empty.read_bytes() == b"\xef\xbb\xbfx\r\n"


# ---------- текст ----------

def test_text_export(report, tmp_path):
    path = export_to_text(report, tmp_path / "client.txt")

    assert path.read_text(encoding="utf-8") == report.to_text() + "\n"


# ---------- проверки ----------

@pytest.mark.parametrize(
    "export", [export_to_json, export_to_csv, export_to_text]
)
def test_report_type_checked(export, tmp_path):
    with pytest.raises(InvalidOperationError):
        export("не отчёт", tmp_path / "x")
