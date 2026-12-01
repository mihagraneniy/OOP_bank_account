# tests/test_day5_scenario.py
"""Сценарий дня 5: обычные и подозрительные транзакции через банк
с охранником (SecurityManager) и журналом аудита в файле.

Всё происходит в полдень. Порог крупной суммы — 100 000 RUB,
лимит частоты — 10 операций за 10 минут.

 #     операция                                 риск             итог
 1     Иван снимает 1 000                       LOW              COMPLETED
 2     Иван снимает 150 000                     MEDIUM (сумма)   COMPLETED + WARNING
 3     Иван → Пётр 5 000                        MEDIUM (новый)   COMPLETED + WARNING
 4     Иван → свой 2-й счёт 200 000             HIGH (2 + 1)     FAILED, заблокирована
 5     Пётр снимает 50 000 (у него 6 000)       LOW              FAILED, нет денег
 6     Пётр снимает 100 с замороженного         LOW              FAILED, счёт заморожен
 7–13  Иван снимает по 100, семь раз            LOW              COMPLETED
 14    Иван → свой USD-счёт 822.73              HIGH (11-я + новый) FAILED, заблокирована
"""

from collections import Counter
from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from audit import AuditLog, AuditReport
from enums.enums import (
    AccountType,
    AuditEvent,
    Currency,
    RiskLevel,
    TransactionStatus,
    TransactionType,
)
from risk import RiskAnalyzer
from security.security_manager import SecurityManager
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_processor import TransactionProcessor
from transaction.transaction_queue import TransactionQueue

T = TransactionType
NOON = datetime(2025, 6, 15, 12, 0)

CLOCK_MODULES = [
    "security.operation_time_guard",
    "security.security_manager",
    "transaction.transaction_processor",
    "transaction.transaction_queue",
    "transaction.transaction",
]

COMPLETED = [1, 2, 3, 7, 8, 9, 10, 11, 12, 13]
FAILED = [4, 5, 6, 14]


@pytest.fixture(autouse=True)
def noon():
    """Весь сценарий — в полдень, во всех модулях с часами."""
    with ExitStack() as stack:
        for module in CLOCK_MODULES:
            stack.enter_context(
                patch(f"{module}.datetime", **{"now.return_value": NOON})
            )
        yield


@pytest.fixture
def world(bank, make_client, tmp_path):
    """Банк, два клиента, пять счетов, процессор с охранником и журналом."""
    ivan = make_client(name="Иван Иванов")
    petr = make_client(
        name="Пётр Петров", phone="+79990002233", email="petr@example.com"
    )
    bank.add_client(ivan)
    bank.add_client(petr)

    ivan_rub = bank.open_account(ivan, AccountType.DEBET, Currency.RUB)
    ivan_rub2 = bank.open_account(ivan, AccountType.DEBET, Currency.RUB)
    ivan_usd = bank.open_account(ivan, AccountType.DEBET, Currency.USD)
    petr_rub = bank.open_account(petr, AccountType.DEBET, Currency.RUB)
    petr_frozen = bank.open_account(petr, AccountType.DEBET, Currency.RUB)

    ivan_rub.deposit(Decimal("500000"))
    petr_rub.deposit(Decimal("1000"))
    petr_frozen.deposit(Decimal("500"))     # сначала деньги,
    bank.freeze_account(petr_frozen.id)     # потом заморозка

    log_path = tmp_path / "audit.jsonl"
    log = AuditLog(log_path)
    converter = CurrencyConverter()
    security = SecurityManager(
        RiskAnalyzer.default(bank.security_config, converter), log
    )
    processor = TransactionProcessor(
        ProcessorConfig(), converter, security=security, audit_log=log
    )

    return {
        "bank": bank, "ivan": ivan, "petr": petr,
        "ivan_rub": ivan_rub, "ivan_rub2": ivan_rub2, "ivan_usd": ivan_usd,
        "petr_rub": petr_rub, "petr_frozen": petr_frozen,
        "log": log, "log_path": log_path, "processor": processor,
    }


@pytest.fixture
def scenario(world, make_transaction):
    """14 транзакций в очереди, один запуск. Возвращает (world, t, report)."""
    w = world
    tx = make_transaction

    t = {
        1: tx(T.WITHDRAWAL, "1000", sender=w["ivan_rub"]),
        2: tx(T.WITHDRAWAL, "150000", sender=w["ivan_rub"]),
        3: tx(T.INTERNAL_TRANSFER, "5000",
              sender=w["ivan_rub"], receiver=w["petr_rub"]),
        4: tx(T.INTERNAL_TRANSFER, "200000",
              sender=w["ivan_rub"], receiver=w["ivan_rub2"]),
        5: tx(T.WITHDRAWAL, "50000", sender=w["petr_rub"]),
        6: tx(T.WITHDRAWAL, "100", sender=w["petr_frozen"]),
    }
    for number in range(7, 14):
        t[number] = tx(T.WITHDRAWAL, "100", sender=w["ivan_rub"])
    t[14] = tx(T.INTERNAL_TRANSFER, "822.73",
               sender=w["ivan_rub"], receiver=w["ivan_usd"])

    queue = TransactionQueue()
    for number in range(1, 15):
        queue.add(t[number])

    report = w["processor"].process_queue(queue, [w["bank"]])
    return w, t, report


# ---------------------------------------------------------------------
# Транзакции
# ---------------------------------------------------------------------

def test_statuses(scenario):
    _, t, _ = scenario

    for number in COMPLETED:
        assert t[number].status == TransactionStatus.COMPLETED, f"#{number}"
    for number in FAILED:
        assert t[number].status == TransactionStatus.FAILED, f"#{number}"


def test_queue_report(scenario):
    _, t, report = scenario

    assert report["completed"] == [t[n] for n in COMPLETED]
    assert report["failed"] == [t[n] for n in FAILED]
    assert report["skipped"] == []
    assert report["postponed"] == []
    assert report["remaining"] == 0


def test_failure_reasons(scenario):
    _, t, _ = scenario

    assert "SuspiciousActivityError" in t[4].reason
    assert "InsufficientFundsError" in t[5].reason
    assert "AccountFrozenError" in t[6].reason
    assert "SuspiciousActivityError" in t[14].reason
    assert "11 операций" in t[14].reason


def test_blocked_never_reached_handler(scenario):
    _, t, _ = scenario

    assert t[4].attempt_count == 0
    assert t[14].attempt_count == 0


def test_balances(scenario):
    w, _, _ = scenario

    # 500 000 − 1 000 − 150 000 − 5 000 − 7 × 100
    assert w["ivan_rub"].balance == Decimal("343300")
    assert w["ivan_rub2"].balance == Decimal("0")       # #4 заблокирована
    assert w["ivan_usd"].balance == Decimal("0")        # #14 заблокирована
    assert w["petr_rub"].balance == Decimal("6000")     # 1 000 + 5 000
    assert w["petr_frozen"].balance == Decimal("500")


# ---------------------------------------------------------------------
# Журнал и отчёты
# ---------------------------------------------------------------------

def test_log_levels(scenario):
    w, _, _ = scenario

    assert AuditReport(w["log"]).level_summary() == Counter({
        "INFO": 10, "WARNING": 2, "CRITICAL": 2, "ERROR": 2,
    })


def test_suspicious_operations_report(scenario):
    w, t, _ = scenario

    found = AuditReport(w["log"]).suspicious_operations()

    assert [e.transaction_id for e in found] == [
        t[2].id, t[3].id, t[4].id, t[14].id,
    ]
    assert [e.event for e in found] == [
        AuditEvent.RISK_SUSPICIOUS,
        AuditEvent.RISK_SUSPICIOUS,
        AuditEvent.RISK_BLOCKED,
        AuditEvent.RISK_BLOCKED,
    ]
    assert found[3].details["rules"] == ["frequency", "new_recipient"]


def test_ivan_risk_profile(scenario):
    w, _, _ = scenario

    profile = AuditReport(w["log"]).client_risk_profile(w["ivan"].id)

    assert profile.operations == 12      # #1–4, #7–14
    assert profile.completed == 10
    assert profile.failed == 0
    assert profile.suspicious == 2
    assert profile.blocked == 2
    assert profile.max_risk == RiskLevel.HIGH
    assert profile.rules == Counter({
        "new_recipient": 3,              # #3, #4, #14
        "large_amount": 2,               # #2, #4
        "frequency": 1,                  # #14
    })


def test_petr_risk_profile(scenario):
    w, _, _ = scenario

    profile = AuditReport(w["log"]).client_risk_profile(w["petr"].id)

    assert profile.operations == 2       # #5, #6 (#3 — операция Ивана)
    assert profile.failed == 2
    assert profile.completed == 0
    assert profile.max_risk == RiskLevel.LOW


def test_error_statistics(scenario):
    w, _, _ = scenario

    stats = AuditReport(w["log"]).error_statistics()

    assert stats == Counter({
        "SuspiciousActivityError": 2,
        "InsufficientFundsError": 1,
        "AccountFrozenError": 1,
    })
    assert stats.most_common(1) == [("SuspiciousActivityError", 2)]


def test_journal_survives_restart(scenario):
    """Журнал в файле: после «перезапуска» отчёты те же."""
    w, _, _ = scenario

    reloaded = AuditLog(w["log_path"])

    assert len(reloaded) == 16
    assert AuditReport(reloaded).error_statistics() == (
        AuditReport(w["log"]).error_statistics()
    )
    assert AuditReport(reloaded).client_risk_profile(w["ivan"].id) == (
        AuditReport(w["log"]).client_risk_profile(w["ivan"].id)
    )