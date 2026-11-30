# tests/test_day4_scenario.py
"""Сценарий из tasks/day4.md:
создать 10 транзакций, поместить в очередь, выполнить.

Курс: 8227.32 RUB = 100.00 USD. Комиссия внешнего перевода — 2%.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

from bank.bank import Bank
from enums.enums import (
    AccountType,
    Currency,
    TransactionPriority,
    TransactionStatus,
    TransactionType,
)
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction
from transaction.transaction_processor import TransactionProcessor
from transaction.transaction_queue import TransactionQueue

# Короткие псевдонимы, чтобы таблица транзакций читалась как таблица.
T = TransactionType
P = TransactionPriority


@pytest.fixture(autouse=True)
def daytime():
    """Ночной запрет не мешает: для банков, счетов и процессора — полдень."""
    noon = {"now.return_value": datetime(2025, 6, 15, 12, 0)}
    with patch("decorators.operation_time_guard.datetime", **noon), \
         patch("transaction.transaction_processor.datetime", **noon):
        yield


@pytest.fixture
def world(client):
    """Два банка, один клиент, пять счетов."""
    alfa = Bank("Альфа")
    beta = Bank("Бета")
    alfa.add_client(client)
    beta.add_client(client)

    a_rub = alfa.open_account(client, AccountType.DEBET, Currency.RUB)
    a_rub.deposit(Decimal("10000"))

    a_usd = alfa.open_account(client, AccountType.DEBET, Currency.USD)

    a_premium = alfa.open_account(
        client, AccountType.PREMIUM, Currency.RUB,
        max_withdrawal=Decimal("5000"),
        overdraft_limit=Decimal("1000"),
        fixed_fee=Decimal("0"),
    )

    a_frozen = alfa.open_account(client, AccountType.DEBET, Currency.RUB)
    a_frozen.deposit(Decimal("500"))      # сначала деньги,
    alfa.freeze_account(a_frozen.id)      # потом заморозка

    b_rub = beta.open_account(client, AccountType.DEBET, Currency.RUB)

    processor = TransactionProcessor(ProcessorConfig(), CurrencyConverter())

    return {
        "alfa": alfa, "beta": beta, "banks": [alfa, beta],
        "processor": processor,
        "a_rub": a_rub, "a_usd": a_usd, "a_premium": a_premium,
        "a_frozen": a_frozen, "b_rub": b_rub,
    }


def tx(transaction_type, amount, sender=None, receiver=None, **kwargs):
    """Транзакция в валюте списания."""
    return Transaction(
        transaction_type=transaction_type,
        amount=Decimal(amount),
        currency=(sender or receiver).currency,
        sender=sender,
        receiver=receiver,
        **kwargs,
    )


def run(w, queue):
    """Запустить очередь со всеми банками сценария."""
    return w["processor"].process_queue(queue, w["banks"])


@pytest.fixture
def scenario(world):
    """10 транзакций в очереди. Возвращает (world, queue, транзакции)."""
    w = world
    in_one_hour = datetime.now() + timedelta(hours=1)

    t = {
        1: tx(T.DEPOSIT, "1000", receiver=w["a_rub"]),
        2: tx(T.WITHDRAWAL, "500", sender=w["a_rub"], priority=P.LOW),
        3: tx(T.INTERNAL_TRANSFER, "8227.32",
              sender=w["a_rub"], receiver=w["a_usd"], priority=P.HIGH),
        4: tx(T.EXTERNAL_TRANSFER, "1000",
              sender=w["a_rub"], receiver=w["b_rub"],
              sender_bank=w["alfa"].id, receiver_bank=w["beta"].id),
        5: tx(T.WITHDRAWAL, "800", sender=w["a_premium"]),
        6: tx(T.WITHDRAWAL, "100", sender=w["a_frozen"]),
        7: tx(T.INTERNAL_TRANSFER, "100000",
              sender=w["a_rub"], receiver=w["a_usd"]),
        8: tx(T.DEPOSIT, "300", receiver=w["a_frozen"]),
        9: tx(T.DEPOSIT, "200", receiver=w["b_rub"],
              scheduled_at=in_one_hour),
        10: tx(T.WITHDRAWAL, "100", sender=w["a_rub"]),
    }

    queue = TransactionQueue()
    for number in range(1, 11):
        queue.add(t[number])

    queue.cancel(t[10].id)

    return w, queue, t


# ---------------------------------------------------------------------
# Тесты
# ---------------------------------------------------------------------

def test_queue_has_ten_transactions(scenario):
    _, queue, _ = scenario
    assert len(queue) == 10


def test_scenario_statuses(scenario):
    w, queue, t = scenario

    run(w, queue)

    expected = {
        1: TransactionStatus.COMPLETED,
        2: TransactionStatus.COMPLETED,
        3: TransactionStatus.COMPLETED,
        4: TransactionStatus.COMPLETED,
        5: TransactionStatus.COMPLETED,
        6: TransactionStatus.FAILED,
        7: TransactionStatus.FAILED,
        8: TransactionStatus.FAILED,
        9: TransactionStatus.SCHEDULED,
        10: TransactionStatus.CANCELLED,
    }
    for number, status in expected.items():
        assert t[number].status == status, f"транзакция #{number}"


def test_scenario_report_and_priority_order(scenario):
    """HIGH первой, NORMAL по порядку добавления, LOW последней."""
    w, queue, t = scenario

    report = run(w, queue)

    assert report["completed"] == [t[3], t[1], t[4], t[5], t[2]]
    assert report["failed"] == [t[6], t[7], t[8]]
    assert report["skipped"] == []
    assert report["remaining"] == 1


def test_scenario_balances(scenario):
    w, queue, _ = scenario

    run(w, queue)

    # a_rub: 10000 - 8227.32 + 1000 - (1000 + 20) - 500 = 1252.68
    assert w["a_rub"].balance == Decimal("1252.68")
    assert w["a_usd"].balance == Decimal("100.00")
    assert w["a_premium"].balance == Decimal("-800")
    assert w["a_frozen"].balance == Decimal("500")
    assert w["b_rub"].balance == Decimal("1000")


def test_scenario_fee_and_failure_reasons(scenario):
    w, queue, t = scenario

    run(w, queue)

    assert t[4].fee == Decimal("20.00")
    assert "AccountFrozenError" in t[6].reason
    assert "InsufficientFundsError" in t[7].reason
    assert "AccountFrozenError" in t[8].reason


def test_scheduled_transaction_runs_when_time_comes(scenario):
    """Через 2 часа отложенная #9 выполняется вторым запуском.

    Время подменяем в двух модулях: очередь проверяет scheduled_at
    по своим часам, а mark_processing — ещё раз, по часам Transaction.
    """
    w, queue, t = scenario
    run(w, queue)

    later = datetime.now() + timedelta(hours=2)
    with patch(
        "transaction.transaction_queue.datetime",
        **{"now.return_value": later},
    ), patch(
        "transaction.transaction.datetime",
        **{"now.return_value": later},
    ):
        report = run(w, queue)

    assert report["completed"] == [t[9]]
    assert report["remaining"] == 0
    assert w["b_rub"].balance == Decimal("1200")
