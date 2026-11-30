# tests/test_operation_time_guard.py
"""Ночной запрет на операции со счетами всех типов.

Декоратор operation_time_guard висит на BankAccount._validate_operation,
через который проходят deposit/withdraw всех счетов и invest.
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from bank_account.bank_account import BankAccount
from bank_account.investment_account import InvestmentAccount
from bank_account.premium_account import PremiumAccount
from bank_account.savings_account import SavingsAccount
from enums.enums import Currency
from exceptions.exceptions import OperationTimeError


def clock_at(hour):
    """Подменяет текущее время в модуле декоратора."""
    return patch(
        "decorators.operation_time_guard.datetime",
        **{"now.return_value": datetime(2025, 6, 15, hour, 0)},
    )


@pytest.fixture
def accounts(client):
    """По счёту каждого типа, с деньгами на балансе."""
    result = [
        BankAccount(owner=client, currency=Currency.RUB),
        SavingsAccount(
            owner=client,
            currency=Currency.RUB,
            min_balance=Decimal("0"),
            monthly_interest_rate=Decimal("0"),
        ),
        PremiumAccount(
            owner=client,
            currency=Currency.RUB,
            max_withdrawal=Decimal("1000"),
            overdraft_limit=Decimal("0"),
            fixed_fee=Decimal("0"),
        ),
        InvestmentAccount(owner=client, currency=Currency.RUB),
    ]

    with clock_at(12):
        for account in result:
            account.deposit(Decimal("500"))

    return result


def test_deposit_forbidden_at_night_for_all_accounts(accounts):
    with clock_at(2):
        for account in accounts:
            with pytest.raises(OperationTimeError):
                account.deposit(Decimal("10"))


def test_withdraw_forbidden_at_night_for_all_accounts(accounts):
    """Раньше переопределённые withdraw у Savings/Premium/Investment
    обходили ночной запрет."""
    with clock_at(2):
        for account in accounts:
            with pytest.raises(OperationTimeError):
                account.withdraw(Decimal("10"))

    for account in accounts:
        assert account.balance == Decimal("500")


def test_operations_allowed_during_day(accounts):
    with clock_at(12):
        for account in accounts:
            account.withdraw(Decimal("10"))
            account.deposit(Decimal("10"))

    for account in accounts:
        assert account.balance == Decimal("500")


def test_night_error_message_is_human_readable(client):
    account = BankAccount(owner=client, currency=Currency.RUB)

    with clock_at(2):
        with pytest.raises(OperationTimeError) as exc_info:
            account.deposit(Decimal("10"))

    message = str(exc_info.value)
    assert "движение средств по счёту" in message
    assert "_validate_operation" not in message
