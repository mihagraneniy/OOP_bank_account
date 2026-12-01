# tests/test_bank_report.py
"""Отчёты банка: топ клиентов, общий баланс, статистика транзакций.

Курсы конвертера: 1 USD = 82.2732 RUB = 0.9144 EUR.

 клиент   счета                                   итого в RUB
 Анна     50 000 RUB + 1 000 USD (= 82 273.20)    132 273.20
 Борис    120 000 RUB                             120 000
 Вера     500 EUR (= 500 × 82.2732 / 0.9144)      44 987.53
 Глеб     премиум RUB, овердрафт −300             −300
"""

from collections import Counter
from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from bank.bank_report import BankReport
from enums.enums import AccountType, Currency, TransactionType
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
def world(bank, make_client):
    """4 клиента в разных валютах, один — в овердрафте."""
    people = {}
    for number, name in enumerate(["Анна", "Борис", "Вера", "Глеб"]):
        client = make_client(
            name=f"{name} Тестова",
            phone=f"+7999000000{number}",
            email=f"user{number}@example.com",
        )
        bank.add_client(client)
        people[name] = client

    def open_(name, currency, amount=None, **kwargs):
        account_type = kwargs.pop("account_type", AccountType.DEBET)
        account = bank.open_account(people[name], account_type, currency, **kwargs)
        if amount is not None:
            account.deposit(Decimal(amount))
        return account

    accounts = {
        "anna_rub": open_("Анна", Currency.RUB, "50000"),
        "anna_usd": open_("Анна", Currency.USD, "1000"),
        "boris_rub": open_("Борис", Currency.RUB, "120000"),
        "vera_eur": open_("Вера", Currency.EUR, "500"),
        "gleb_premium": open_(
            "Глеб",
            Currency.RUB,
            account_type=AccountType.PREMIUM,
            max_withdrawal=Decimal("5000"),
            overdraft_limit=Decimal("1000"),
            fixed_fee=Decimal("0"),
        ),
    }
    accounts["gleb_premium"].withdraw(Decimal("300"))  # овердрафт: −300

    return people, accounts


@pytest.fixture
def report(bank):
    return BankReport(bank, CurrencyConverter())


# ---------- баланс ----------

def test_total_balance_by_currency(report, world):
    assert report.total_balance() == {
        Currency.RUB: Decimal("169700"),
        Currency.USD: Decimal("1000"),
        Currency.EUR: Decimal("500"),
    }


def test_total_balance_converted(report, world):
    # 169 700 + 82 273.20 + 44 987.53
    assert report.total_balance_converted() == Decimal("296960.73")


def test_empty_bank_total_is_zero(report):
    assert report.total_balance_converted() == Decimal("0")


# ---------- топ клиентов ----------

def test_top_3_clients(report, world):
    top = report.top_clients()

    assert [row.client.name for row in top] == [
        "Анна Тестова",
        "Борис Тестова",
        "Вера Тестова",
    ]
    assert [row.total for row in top] == [
        Decimal("132273.20"),
        Decimal("120000"),
        Decimal("44987.53"),
    ]
    assert top[0].accounts == 2


def test_overdraft_counts_as_negative(report, world):
    last = report.top_clients(10)[-1]

    assert last.client.name == "Глеб Тестова"
    assert last.total == Decimal("-300")


def test_closed_accounts_ignored(report, bank, world):
    people, _ = world
    extra = bank.open_account(people["Борис"], AccountType.DEBET, Currency.RUB)
    bank.close_account(extra.id)  # пустой — можно закрыть

    boris = report.top_clients(2)[1]

    assert boris.client.name == "Борис Тестова"
    assert boris.accounts == 1


def test_report_in_usd(bank, world):
    report = BankReport(bank, CurrencyConverter(), Currency.USD)

    anna = report.top_clients(1)[0]

    # 50 000 RUB → 607.73 USD, плюс 1 000 USD
    assert anna.total == Decimal("1607.73")


def test_top_n_must_be_positive(report):
    with pytest.raises(InvalidOperationError):
        report.top_clients(0)


# ---------- статистика транзакций ----------

def test_transaction_stats(bank, world, make_transaction):
    _, acc = world
    history = TransactionHistory()
    processor = TransactionProcessor(
        ProcessorConfig(), CurrencyConverter(), history=history
    )

    processor.process(  # ✅ 1 000 RUB
        make_transaction(
            T.INTERNAL_TRANSFER, "1000",
            sender=acc["boris_rub"], receiver=acc["anna_rub"],
        ),
        bank,
        bank,
    )
    processor.process(  # ✅ 100 RUB
        make_transaction(T.WITHDRAWAL, "100", sender=acc["anna_rub"]), bank
    )
    processor.process(  # ❌ денег нет
        make_transaction(T.WITHDRAWAL, "10000", sender=acc["vera_eur"]), bank
    )
    processor.process(  # ✅ 100 EUR = 8 997.51 RUB
        make_transaction(T.DEPOSIT, "100", receiver=acc["vera_eur"]),
        receiver_bank=bank,
    )
    cancelled = make_transaction(T.WITHDRAWAL, "50", sender=acc["anna_rub"])
    cancelled.cancel()
    history.record(cancelled)  # 🚫 отменена

    stats = BankReport(bank, CurrencyConverter()).transaction_stats(history)

    assert stats.total == 5
    assert stats.by_status == Counter(
        {"COMPLETED": 3, "FAILED": 1, "CANCELLED": 1}
    )
    assert stats.by_type == Counter(
        {"WITHDRAWAL": 3, "INTERNAL_TRANSFER": 1, "DEPOSIT": 1}
    )
    assert stats.completed_amount == Decimal("10097.51")  # 1 000 + 100 + 8 997.51
    assert stats.success_rate == 60.0


def test_empty_history_stats(report):
    stats = report.transaction_stats(TransactionHistory())

    assert stats.total == 0
    assert stats.success_rate == 0.0


def test_dependencies_validated(bank):
    with pytest.raises(InvalidOperationError):
        BankReport("не банк", CurrencyConverter())
    with pytest.raises(InvalidOperationError):
        BankReport(bank, "не конвертер")
    with pytest.raises(InvalidOperationError):
        BankReport(bank, CurrencyConverter(), "RUB")
