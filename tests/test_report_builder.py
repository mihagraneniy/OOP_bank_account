# tests/test_report_builder.py
"""ReportBuilder: отчёты по клиенту, банку и рискам на маленьком банке.

 #  операция                          итог
 1  Иван → Пётр 5 000                 ⚠️ новый получатель, выполнена
 2  Пётр снимает 50 000               ❌ нет денег (у него 1 000)
 3  Иван снимает 150 000              ⚠️ крупная сумма, выполнена
 4  Иван → свой USD-счёт 120 000 RUB  🚫 крупная + новый получатель

Итог: у Ивана 145 000 RUB + 100 USD (= 8 227.32 RUB), у Петра 6 000 RUB.
"""

from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from audit import AuditLog
from enums.enums import AccountType, Currency, TransactionType
from exceptions.exceptions import InvalidOperationError
from reports import ReportBuilder
from risk import RiskAnalyzer
from security.security_manager import SecurityManager
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_history import TransactionHistory
from transaction.transaction_processor import TransactionProcessor

T = TransactionType
NOON = datetime(2025, 6, 15, 12, 0)

# Все модули, которые сами спрашивают «который час».
CLOCK_MODULES = [
    "security.operation_time_guard",
    "security.security_manager",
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
def world(bank, make_client, make_transaction):
    ivan = make_client(name="Иван Иванов")
    petr = make_client(
        name="Пётр Петров", phone="+79990002233", email="petr@example.com"
    )
    bank.add_client(ivan)
    bank.add_client(petr)

    ivan_rub = bank.open_account(ivan, AccountType.DEBET, Currency.RUB)
    ivan_usd = bank.open_account(ivan, AccountType.DEBET, Currency.USD)
    petr_rub = bank.open_account(petr, AccountType.DEBET, Currency.RUB)
    ivan_rub.deposit(Decimal("300000"))
    ivan_usd.deposit(Decimal("100"))
    petr_rub.deposit(Decimal("1000"))

    log = AuditLog()
    history = TransactionHistory()
    converter = CurrencyConverter()
    processor = TransactionProcessor(
        ProcessorConfig(),
        converter,
        security=SecurityManager(
            RiskAnalyzer.default(bank.security_config, converter), log
        ),
        audit_log=log,
        history=history,
    )

    processor.process(  # 1 ⚠️
        make_transaction(T.INTERNAL_TRANSFER, "5000", ivan_rub, petr_rub),
        bank,
        bank,
    )
    processor.process(  # 2 ❌
        make_transaction(T.WITHDRAWAL, "50000", sender=petr_rub), bank
    )
    processor.process(  # 3 ⚠️
        make_transaction(T.WITHDRAWAL, "150000", sender=ivan_rub), bank
    )
    processor.process(  # 4 🚫
        make_transaction(T.INTERNAL_TRANSFER, "120000", ivan_rub, ivan_usd),
        bank,
        bank,
    )

    builder = ReportBuilder(bank, history, log, converter)
    return builder, ivan, petr


def as_map(table, key, value):
    """Таблицу из двух колонок — в словарь {key: value}."""
    return {row[key]: row[value] for row in table.as_dicts()}


# ---------- по клиенту ----------

def test_client_report(world):
    builder, ivan, _ = world

    report = builder.client_report(ivan.id)

    assert report.title == "Отчёт по клиенту: Иван Иванов"

    accounts = report.table("accounts").as_dicts()
    assert [(a["валюта"], a["баланс"]) for a in accounts] == [
        ("RUB", "145000"),  # 300 000 − 5 000 − 150 000
        ("USD", "100"),
    ]
    assert accounts[0]["статус"] == "Активный"

    history = report.table("history").as_dicts()
    assert [h["направление"] for h in history] == [
        "Списание",
        "Списание",
        "Между своими счетами",
    ]
    assert [h["статус"] for h in history] == ["выполнена", "выполнена", "ошибка"]

    assert as_map(report.table("risk"), "показатель", "значение") == {
        "операций": 3,
        "выполнено": 2,
        "ошибок": 0,
        "подозрительных": 2,
        "заблокировано": 1,
        "максимальный риск": "HIGH",
    }


def test_incoming_transfer_in_petr_report(world):
    builder, _, petr = world

    history = builder.client_report(petr.id).table("history").as_dicts()

    assert [h["направление"] for h in history] == ["Зачисление", "Списание"]


def test_unknown_client(world):
    builder, _, _ = world

    with pytest.raises(InvalidOperationError):
        builder.client_report(uuid4())


# ---------- по банку ----------

def test_bank_report(world):
    builder, _, _ = world

    report = builder.bank_report()

    assert report.table("balance").as_dicts() == [
        {"валюта": "RUB", "сумма": "151000"},  # 145 000 + 6 000
        {"валюта": "USD", "сумма": "100"},
        {"валюта": "итого в RUB", "сумма": "159227.32"},
    ]
    top = report.table("top_clients").as_dicts()
    assert [(row["клиент"], row["сумма"]) for row in top] == [
        ("Иван Иванов", "153227.32"),
        ("Пётр Петров", "6000"),
    ]
    assert as_map(report.table("transactions"), "показатель", "значение") == {
        "всего": 4,
        "успешных, %": 50.0,
        "оборот, RUB": "155000",  # 5 000 + 150 000
    }
    assert as_map(report.table("by_status"), "статус", "количество") == {
        "выполнена": 2,
        "ошибка": 2,
    }


# ---------- по рискам ----------

def test_risk_report(world):
    builder, _, _ = world

    report = builder.risk_report()

    suspicious = report.table("suspicious").as_dicts()
    assert [s["уровень"] for s in suspicious] == ["WARNING", "WARNING", "CRITICAL"]
    assert {s["клиент"] for s in suspicious} == {"Иван Иванов"}

    assert as_map(report.table("errors"), "ошибка", "количество") == {
        "InsufficientFundsError": 1,
        "SuspiciousActivityError": 1,
    }
    assert report.table("risky_clients").as_dicts() == [
        {
            "клиент": "Иван Иванов",
            "предупреждений": 2,
            "заблокировано": 1,
            "макс. риск": "HIGH",
        },
    ]


# ---------- общее ----------

def test_reports_render_as_text(world):
    builder, ivan, _ = world
    reports = [
        builder.client_report(ivan.id),
        builder.bank_report(),
        builder.risk_report(),
    ]

    for report in reports:
        text = report.to_text()
        assert report.title in text
        for table in report.tables:
            assert table.title in text


def test_dependencies_validated(bank):
    with pytest.raises(InvalidOperationError):
        ReportBuilder(
            "не банк", TransactionHistory(), AuditLog(), CurrencyConverter()
        )
    with pytest.raises(InvalidOperationError):
        ReportBuilder(
            bank, TransactionHistory(), AuditLog(), CurrencyConverter(), top=0
        )
