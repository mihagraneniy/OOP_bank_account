# tests/test_balance_series.py
"""Снимки баланса в истории: точки для графика движения баланса."""

from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from enums.enums import AccountType, Currency, TransactionType
from exceptions.exceptions import InvalidOperationError
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_history import BalancePoint, TransactionHistory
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
def world(bank, make_client, make_transaction):
    """Иван (10 000) и Пётр (1 000): перевод, снятие, неудачное снятие."""
    ivan = make_client(name="Иван Иванов")
    petr = make_client(
        name="Пётр Петров", phone="+79990002233", email="petr@example.com"
    )
    bank.add_client(ivan)
    bank.add_client(petr)
    ivan_rub = bank.open_account(ivan, AccountType.DEBET, Currency.RUB)
    petr_rub = bank.open_account(petr, AccountType.DEBET, Currency.RUB)
    ivan_rub.deposit(Decimal("10000"))
    petr_rub.deposit(Decimal("1000"))

    history = TransactionHistory()
    history.snapshot(ivan_rub)
    history.snapshot(petr_rub)

    processor = TransactionProcessor(
        ProcessorConfig(), CurrencyConverter(), history=history
    )
    transfer = make_transaction(T.INTERNAL_TRANSFER, "3000", ivan_rub, petr_rub)
    withdrawal = make_transaction(T.WITHDRAWAL, "500", sender=ivan_rub)
    too_much = make_transaction(T.WITHDRAWAL, "99999", sender=petr_rub)

    processor.process(transfer, bank, bank)
    processor.process(withdrawal, bank)
    processor.process(too_much, bank)  # ❌ нет денег

    return history, ivan_rub, petr_rub, (transfer, withdrawal, too_much)


def balances(points):
    return [point.balance for point in points]


def test_sender_series(world):
    history, ivan_rub, _, (transfer, withdrawal, _) = world

    points = history.balance_series(ivan_rub.id)

    assert balances(points) == [
        Decimal("10000"),
        Decimal("7000"),
        Decimal("6500"),
    ]
    assert [p.transaction_id for p in points] == [None, transfer.id, withdrawal.id]
    assert points[0].at is None  # старт
    assert points[1].at == NOON  # processed_at операции


def test_receiver_series_with_failed_operation(world):
    history, _, petr_rub, (_, _, too_much) = world

    points = history.balance_series(petr_rub.id)

    # старт → +3 000 от Ивана → неудачное снятие (баланс тот же)
    assert balances(points) == [
        Decimal("1000"),
        Decimal("4000"),
        Decimal("4000"),
    ]
    assert points[-1].transaction_id == too_much.id


def test_unknown_account_has_no_points(world):
    history, _, _, _ = world

    assert history.balance_series(uuid4()) == []


def test_series_is_copy(world):
    history, ivan_rub, _, _ = world

    history.balance_series(ivan_rub.id).clear()

    assert len(history.balance_series(ivan_rub.id)) == 3


def test_snapshot_needs_account():
    with pytest.raises(InvalidOperationError):
        TransactionHistory().snapshot("не счёт")


def test_balance_point_defaults():
    point = BalancePoint(balance=Decimal("5"))

    assert point.at is None
    assert point.transaction_id is None
