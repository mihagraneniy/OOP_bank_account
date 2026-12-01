# tests/test_processor_security.py
"""TransactionProcessor с охранником и журналом аудита."""

from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from audit import AuditLog
from enums.enums import AuditEvent, AuditLevel, TransactionStatus, TransactionType
from risk import RiskAnalyzer
from security.security_manager import SecurityManager
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_processor import TransactionProcessor
from transaction.transaction_queue import TransactionQueue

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
    """Весь тест — полдень, иначе ночью CI тесты упадут."""
    with ExitStack() as stack:
        for module in CLOCK_MODULES:
            stack.enter_context(
                patch(f"{module}.datetime", **{"now.return_value": NOON})
            )
        yield


@pytest.fixture
def world(bank, accounts):
    rub, rub2, _ = accounts
    rub.deposit(Decimal("200000"))

    log = AuditLog()
    security = SecurityManager(
        RiskAnalyzer.default(bank.security_config, CurrencyConverter()), log
    )
    processor = TransactionProcessor(
        ProcessorConfig(), CurrencyConverter(), security=security, audit_log=log
    )
    return processor, log, rub, rub2


def events(log):
    return [entry.event for entry in log.entries]


def test_dangerous_transfer_blocked(world, bank, make_transaction):
    processor, log, rub, rub2 = world
    tx = make_transaction(T.INTERNAL_TRANSFER, "150000", sender=rub, receiver=rub2)

    processor.process(tx, bank, bank)

    assert tx.status == TransactionStatus.FAILED
    assert "SuspiciousActivityError" in tx.reason
    assert tx.attempt_count == 0  # до обработчика не дошли
    assert rub.balance == Decimal("200000")  # деньги не тронуты
    assert rub2.balance == Decimal("0")
    assert events(log) == [AuditEvent.RISK_BLOCKED]


def test_suspicious_but_allowed_completes(world, bank, make_transaction):
    processor, log, rub, _ = world
    tx = make_transaction(T.WITHDRAWAL, "150000", sender=rub)

    processor.process(tx, bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert events(log) == [
        AuditEvent.RISK_SUSPICIOUS,
        AuditEvent.TRANSACTION_COMPLETED,
    ]


def test_normal_operation_logged_as_info(world, bank, make_transaction):
    processor, log, rub, _ = world

    processor.process(make_transaction(T.WITHDRAWAL, "100", sender=rub), bank)

    [entry] = log.entries
    assert entry.level == AuditLevel.INFO
    assert entry.event == AuditEvent.TRANSACTION_COMPLETED


def test_business_error_logged_with_code(world, bank, make_transaction):
    processor, log, rub, _ = world
    tx = make_transaction(T.WITHDRAWAL, "300000", sender=rub)  # денег 200 000

    processor.process(tx, bank)

    assert tx.status == TransactionStatus.FAILED
    [error] = log.filter(level=AuditLevel.ERROR)
    assert error.event == AuditEvent.TRANSACTION_FAILED
    assert error.details["error"] == "InsufficientFundsError"
    assert error.message == tx.reason


def test_queue_reports_blocked_as_failed(world, bank, make_transaction):
    processor, _, rub, rub2 = world
    ok = make_transaction(T.WITHDRAWAL, "100", sender=rub)
    bad = make_transaction(T.INTERNAL_TRANSFER, "150000", sender=rub, receiver=rub2)
    queue = TransactionQueue()
    queue.add(ok)
    queue.add(bad)

    report = processor.process_queue(queue, [bank])

    assert report["completed"] == [ok]
    assert report["failed"] == [bad]


def test_processor_without_security_works_as_before(
    bank, accounts, make_transaction
):
    rub, rub2, _ = accounts
    rub.deposit(Decimal("200000"))
    processor = TransactionProcessor(ProcessorConfig(), CurrencyConverter())
    tx = make_transaction(T.INTERNAL_TRANSFER, "150000", sender=rub, receiver=rub2)

    processor.process(tx, bank, bank)

    assert tx.status == TransactionStatus.COMPLETED
