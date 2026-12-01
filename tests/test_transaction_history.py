# tests/test_transaction_history.py
"""История транзакций: обе стороны перевода, статусы, направление."""

from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from enums.enums import (
    AccountType,
    Currency,
    HistoryDirection,
    TransactionStatus,
    TransactionType,
)
from exceptions.exceptions import InvalidOperationError
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_history import TransactionHistory
from transaction.transaction_processor import TransactionProcessor

T = TransactionType
NOON = datetime(2025, 6, 15, 12, 0)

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
def people(bank, make_client):
    """Иван (два рублёвых счёта, 10 000 на первом) и Пётр (один счёт)."""
    ivan = make_client(name="Иван Иванов")
    petr = make_client(
        name="Пётр Петров", phone="+79990002233", email="petr@example.com"
    )
    bank.add_client(ivan)
    bank.add_client(petr)

    ivan_rub = bank.open_account(ivan, AccountType.DEBET, Currency.RUB)
    ivan_rub2 = bank.open_account(ivan, AccountType.DEBET, Currency.RUB)
    petr_rub = bank.open_account(petr, AccountType.DEBET, Currency.RUB)
    ivan_rub.deposit(Decimal("10000"))

    return ivan, petr, ivan_rub, ivan_rub2, petr_rub


@pytest.fixture
def history():
    return TransactionHistory()


@pytest.fixture
def processor(history):
    return TransactionProcessor(
        ProcessorConfig(), CurrencyConverter(), history=history
    )


# ---------- через процессор ----------

def test_transfer_in_both_histories(
    processor, history, bank, people, make_transaction
):
    ivan, petr, ivan_rub, _, petr_rub = people
    tx = make_transaction(
        T.INTERNAL_TRANSFER, "1000", sender=ivan_rub, receiver=petr_rub
    )

    processor.process(tx, bank, bank)

    assert history.for_client(ivan.id) == [tx]
    assert history.for_client(petr.id) == [tx]
    assert history.direction(tx, ivan.id) == HistoryDirection.OUTGOING
    assert history.direction(tx, petr.id) == HistoryDirection.INCOMING


def test_transfer_between_own_accounts(
    processor, history, bank, people, make_transaction
):
    ivan, petr, ivan_rub, ivan_rub2, _ = people
    tx = make_transaction(
        T.INTERNAL_TRANSFER, "500", sender=ivan_rub, receiver=ivan_rub2
    )

    processor.process(tx, bank, bank)

    assert history.direction(tx, ivan.id) == HistoryDirection.INTERNAL
    assert history.for_client(petr.id) == []


def test_history_by_account(processor, history, bank, people, make_transaction):
    _, _, _, ivan_rub2, petr_rub = people
    deposit = make_transaction(T.DEPOSIT, "300", receiver=petr_rub)

    processor.process(deposit, receiver_bank=bank)

    assert history.for_account(petr_rub.id) == [deposit]
    assert history.for_account(ivan_rub2.id) == []


def test_failed_transaction_recorded(
    processor, history, bank, people, make_transaction
):
    ivan, _, ivan_rub, _, _ = people
    ok = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)
    too_much = make_transaction(T.WITHDRAWAL, "50000", sender=ivan_rub)

    processor.process(ok, bank)
    processor.process(too_much, bank)

    assert history.for_client(ivan.id) == [ok, too_much]  # порядок обработки
    assert history.for_client(
        ivan.id, status=TransactionStatus.FAILED
    ) == [too_much]
    assert history.for_client(
        ivan.id, status=TransactionStatus.COMPLETED
    ) == [ok]


def test_not_started_transaction_not_recorded(
    processor, history, bank, people, make_transaction
):
    _, _, ivan_rub, _, _ = people
    tx = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)
    processor.process(tx, bank)

    with pytest.raises(InvalidOperationError):
        processor.process(tx, bank)  # уже COMPLETED — повторно нельзя

    assert len(history) == 1


def test_processor_without_history_works(bank, people, make_transaction):
    _, _, ivan_rub, _, _ = people
    processor = TransactionProcessor(ProcessorConfig(), CurrencyConverter())
    tx = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)

    processor.process(tx, bank)

    assert tx.status == TransactionStatus.COMPLETED


# ---------- сама история ----------

def test_only_finished_transactions(history, people, make_transaction):
    _, _, ivan_rub, _, _ = people
    pending = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)

    with pytest.raises(InvalidOperationError, match="PENDING"):
        history.record(pending)


def test_cancelled_can_be_recorded_once(history, people, make_transaction):
    _, _, ivan_rub, _, _ = people
    tx = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)
    tx.cancel()

    history.record(tx)
    with pytest.raises(InvalidOperationError):
        history.record(tx)

    assert len(history) == 1


def test_record_needs_transaction(history):
    with pytest.raises(InvalidOperationError):
        history.record("не транзакция")


def test_status_filter_type_checked(history, people):
    ivan, _, _, _, _ = people

    with pytest.raises(InvalidOperationError):
        history.for_client(ivan.id, status="COMPLETED")


def test_direction_for_stranger(history, people, make_transaction):
    _, _, ivan_rub, _, _ = people
    tx = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)

    with pytest.raises(InvalidOperationError):
        history.direction(tx, uuid4())


def test_transactions_is_copy(history, people, make_transaction):
    _, _, ivan_rub, _, _ = people
    tx = make_transaction(T.WITHDRAWAL, "100", sender=ivan_rub)
    tx.cancel()
    history.record(tx)

    history.transactions.clear()

    assert len(history) == 1
