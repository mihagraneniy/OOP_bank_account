# tests/test_queue_audit.py
"""Журнал очереди: поставлена, отменена, отложена до утра."""

from contextlib import ExitStack, contextmanager
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from audit import AuditLog
from enums.enums import AuditEvent, AuditLevel, TransactionPriority, TransactionType
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_processor import TransactionProcessor
from transaction.transaction_queue import TransactionQueue

T = TransactionType
NOON = datetime(2025, 6, 15, 12, 0)
NIGHT = datetime(2025, 6, 15, 2, 0)
MORNING = datetime(2025, 6, 15, 6, 0)

# Все модули, которые сами спрашивают «который час».
CLOCK_MODULES = [
    "security.operation_time_guard",
    "transaction.transaction_processor",
    "transaction.transaction_queue",
    "transaction.transaction",
]


@contextmanager
def clock(moment):
    """Подменяет «сейчас» сразу во всех модулях из CLOCK_MODULES."""
    with ExitStack() as stack:
        for module in CLOCK_MODULES:
            stack.enter_context(
                patch(f"{module}.datetime", **{"now.return_value": moment})
            )
        yield


@pytest.fixture(autouse=True)
def daytime():
    with clock(NOON):
        yield


@pytest.fixture
def log():
    return AuditLog()


def events(log):
    return [entry.event for entry in log.entries]


def test_add_logs_queued(log, accounts, make_transaction):
    rub, _, _ = accounts
    queue = TransactionQueue(audit_log=log)
    tx = make_transaction(
        T.WITHDRAWAL, "100", sender=rub, priority=TransactionPriority.HIGH
    )

    queue.add(tx)

    [entry] = log.entries
    assert entry.event == AuditEvent.TRANSACTION_QUEUED
    assert entry.level == AuditLevel.INFO
    assert entry.transaction_id == tx.id
    assert entry.client_id == rub.owner.id
    assert entry.details["priority"] == "HIGH"
    assert entry.details["scheduled_at"] is None


def test_duplicate_not_logged_twice(log, accounts, make_transaction):
    rub, _, _ = accounts
    queue = TransactionQueue(audit_log=log)
    tx = make_transaction(T.WITHDRAWAL, "100", sender=rub)
    queue.add(tx)

    with pytest.raises(ValueError):
        queue.add(tx)

    assert len(log) == 1


def test_cancel_logged(log, accounts, make_transaction):
    rub, _, _ = accounts
    queue = TransactionQueue(audit_log=log)
    tx = make_transaction(T.WITHDRAWAL, "100", sender=rub)
    queue.add(tx)

    queue.cancel(tx.id)

    assert events(log) == [
        AuditEvent.TRANSACTION_QUEUED,
        AuditEvent.TRANSACTION_CANCELLED,
    ]


def test_cancel_unknown_not_logged(log):
    queue = TransactionQueue(audit_log=log)

    assert queue.cancel(uuid4()) is False
    assert len(log) == 0


def test_queue_without_log_works(accounts, make_transaction):
    rub, _, _ = accounts
    queue = TransactionQueue()

    queue.add(make_transaction(T.WITHDRAWAL, "100", sender=rub))

    assert len(queue) == 1


def test_night_postpone_logged_once(log, bank, accounts, make_transaction):
    """Ночью: поставлена → отложена (без второго «поставлена»), утром — выполнена."""
    rub, _, _ = accounts
    rub.deposit(Decimal("1000"))
    queue = TransactionQueue(audit_log=log)
    processor = TransactionProcessor(
        ProcessorConfig(), CurrencyConverter(), audit_log=log
    )
    queue.add(make_transaction(T.WITHDRAWAL, "300", sender=rub))

    with clock(NIGHT):
        processor.process_queue(queue, [bank])

    assert events(log) == [
        AuditEvent.TRANSACTION_QUEUED,
        AuditEvent.TRANSACTION_POSTPONED,
    ]
    assert log.entries[1].details["until"] == "2025-06-15T05:00:00"

    with clock(MORNING):
        processor.process_queue(queue, [bank])

    assert events(log)[-1] == AuditEvent.TRANSACTION_COMPLETED
    assert len(log) == 3
