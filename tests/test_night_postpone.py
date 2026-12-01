# tests/test_night_postpone.py
"""Ночью process_queue не проваливает транзакции,
а откладывает их до утра (до конца ночных часов SecurityConfig)."""

from contextlib import ExitStack, contextmanager
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from security.security_config import SecurityConfig
from enums.enums import AccountType, Currency, TransactionStatus, TransactionType
from exceptions.exceptions import TransactionStatusError
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction
from transaction.transaction_processor import TransactionProcessor
from transaction.transaction_queue import TransactionQueue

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
    """Подготовка (регистрация клиента, открытие счёта) — днём."""
    with clock(NOON):
        yield


@pytest.fixture
def setup(bank, registered_client):
    account = bank.open_account(
        registered_client, AccountType.DEBET, Currency.RUB
    )
    account.deposit(Decimal("1000"))

    tx = Transaction(
        transaction_type=TransactionType.WITHDRAWAL,
        amount=Decimal("300"),
        currency=Currency.RUB,
        sender=account,
    )
    queue = TransactionQueue()
    queue.add(tx)

    processor = TransactionProcessor(ProcessorConfig(), CurrencyConverter())
    return processor, queue, tx, account, bank


# ---------- process_queue ночью ----------

def test_night_transaction_is_postponed(setup):
    processor, queue, tx, account, bank = setup

    with clock(NIGHT):
        report = processor.process_queue(queue, [bank])

    assert report["postponed"] == [tx]
    assert report["completed"] == []
    assert report["failed"] == []
    assert report["remaining"] == 1

    assert tx.status == TransactionStatus.SCHEDULED
    assert tx.scheduled_at == datetime(2025, 6, 15, 5, 0)
    assert tx.attempt_count == 0               # даже не пытались
    assert account.balance == Decimal("1000")  # деньги не тронуты


def test_second_night_run_does_not_loop(setup):
    """Повторный запуск той же ночью: очередь её не отдаёт."""
    processor, queue, tx, _, bank = setup

    with clock(NIGHT):
        processor.process_queue(queue, [bank])
        report = processor.process_queue(queue, [bank])

    assert report["postponed"] == []
    assert report["remaining"] == 1


def test_postponed_transaction_runs_in_morning(setup):
    processor, queue, tx, account, bank = setup

    with clock(NIGHT):
        processor.process_queue(queue, [bank])
    with clock(MORNING):
        report = processor.process_queue(queue, [bank])

    assert report["completed"] == [tx]
    assert report["remaining"] == 0
    assert account.balance == Decimal("700")


def test_daytime_transaction_is_not_postponed(setup):
    processor, queue, tx, account, bank = setup

    report = processor.process_queue(queue, [bank])   # полдень

    assert report["postponed"] == []
    assert report["completed"] == [tx]


# ---------- расчёт утра ----------

@pytest.mark.parametrize(
    "now, expected",
    [
        (datetime(2025, 6, 15, 0, 0), datetime(2025, 6, 15, 5, 0)),
        (datetime(2025, 6, 15, 4, 59), datetime(2025, 6, 15, 5, 0)),
        # ночь через полночь: «сегодня 05:00» прошло — утро завтра
        (datetime(2025, 6, 15, 23, 30), datetime(2025, 6, 16, 5, 0)),
    ],
)
def test_next_morning(now, expected):
    assert TransactionProcessor._next_morning(SecurityConfig(), now) == expected


# ---------- Transaction.reschedule ----------

def test_reschedule_pending_transaction(setup):
    _, _, tx, _, _ = setup
    when = datetime(2025, 6, 15, 5, 0)

    tx.reschedule(when)

    assert tx.status == TransactionStatus.SCHEDULED
    assert tx.scheduled_at == when


def test_reschedule_scheduled_transaction_again(setup):
    """SCHEDULED → SCHEDULED разрешено: перенос ещё раз."""
    _, _, tx, _, _ = setup
    tx.reschedule(datetime(2025, 6, 15, 3, 0))

    tx.reschedule(datetime(2025, 6, 15, 5, 0))

    assert tx.scheduled_at == datetime(2025, 6, 15, 5, 0)


def test_cannot_reschedule_cancelled_transaction(setup):
    _, _, tx, _, _ = setup
    tx.cancel()

    with pytest.raises(TransactionStatusError):
        tx.reschedule(datetime(2025, 6, 15, 5, 0))
