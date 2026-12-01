# tests/test_charts.py
"""Графики: строятся из данных и сохраняются в PNG."""

from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from matplotlib.figure import Figure

from audit import AuditLog
from enums.enums import AccountType, Currency, TransactionType
from exceptions.exceptions import InvalidOperationError
from reports import (
    ReportBuilder,
    balance_chart,
    bar_chart,
    pie_chart,
    save_charts,
    save_figure,
)
from reports.charts import table_values
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_history import BalancePoint, TransactionHistory
from transaction.transaction_processor import TransactionProcessor

T = TransactionType
NOON = datetime(2025, 6, 15, 12, 0)
PNG = b"\x89PNG"  # «подпись» PNG-файла

# Все модули, которые сами спрашивают «который час».
CLOCK_MODULES = [
    "security.operation_time_guard",
    "transaction.transaction_processor",
    "transaction.transaction_queue",
    "transaction.transaction",
]


@pytest.fixture(autouse=True)
def daytime():
    with ExitStack() as stack:
        for module in CLOCK_MODULES:
            stack.enter_context(
                patch(f"{module}.datetime", **{"now.return_value": NOON})
            )
        yield


@pytest.fixture
def world(bank, client, make_transaction):
    """Один клиент: 1 000 → снял 300 → не смог снять 5 000."""
    bank.add_client(client)
    rub = bank.open_account(client, AccountType.DEBET, Currency.RUB)
    rub.deposit(Decimal("1000"))

    log = AuditLog()
    history = TransactionHistory()
    converter = CurrencyConverter()
    history.snapshot(rub)

    processor = TransactionProcessor(
        ProcessorConfig(), converter, audit_log=log, history=history
    )
    processor.process(make_transaction(T.WITHDRAWAL, "300", sender=rub), bank)
    processor.process(make_transaction(T.WITHDRAWAL, "5000", sender=rub), bank)

    return ReportBuilder(bank, history, log, converter), rub


# ---------- данные ----------

def test_table_values(world):
    builder, _ = world
    table = builder.bank_report().table("by_status")

    assert table_values(table, "статус", "количество") == {
        "выполнена": 1.0,
        "ошибка": 1.0,
    }


# ---------- отдельные графики ----------

def test_pie_chart():
    figure = pie_chart("Статусы", {"выполнена": 3, "ошибка": 1})

    assert isinstance(figure, Figure)
    assert figure.axes[0].get_title() == "Статусы"


def test_empty_pie_says_no_data():
    figure = pie_chart("Пусто", {})

    texts = [text.get_text() for text in figure.axes[0].texts]
    assert "нет данных" in texts


def test_bar_chart():
    figure = bar_chart("Топ", {"Иван": 150.0, "Пётр": 60.0}, ylabel="сумма")

    bars = figure.axes[0].patches
    assert [bar.get_height() for bar in bars] == [150.0, 60.0]


def test_balance_chart_points():
    points = [
        BalancePoint(Decimal("1000")),
        BalancePoint(Decimal("700"), transaction_id=object()),
        BalancePoint(Decimal("-50"), transaction_id=object()),
    ]

    axes = balance_chart("Баланс", points, currency="RUB").axes[0]

    assert list(axes.lines[0].get_ydata()) == [1000.0, 700.0, -50.0]
    labels = [label.get_text() for label in axes.get_xticklabels()]
    assert labels == ["старт", "1", "2"]


def test_save_figure(tmp_path):
    path = save_figure(pie_chart("x", {"a": 1}), tmp_path / "sub" / "pie.png")

    assert path.read_bytes()[:4] == PNG


# ---------- save_charts ----------

def test_save_charts(world, tmp_path):
    builder, rub = world

    paths = save_charts(builder, tmp_path, accounts=[rub])

    assert sorted(p.name for p in paths) == sorted(
        [
            "pie_statuses.png",
            "pie_types.png",
            "bar_top_clients.png",
            "bar_errors.png",
            f"line_balance_{str(rub.id)[-4:]}.png",
        ]
    )
    for path in paths:
        assert path.read_bytes()[:4] == PNG, path.name


def test_balance_line_from_history(world):
    builder, rub = world

    points = builder.history.balance_series(rub.id)

    # старт → снял 300 → неудачная попытка (баланс тот же)
    assert [p.balance for p in points] == [
        Decimal("1000"),
        Decimal("700"),
        Decimal("700"),
    ]


def test_save_charts_needs_builder(tmp_path):
    with pytest.raises(InvalidOperationError):
        save_charts("не builder", tmp_path)
