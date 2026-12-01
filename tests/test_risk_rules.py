# tests/test_risk_rules.py
"""Правила риска по отдельности."""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

from security.security_config import SecurityConfig
from enums.enums import AccountType, Currency, TransactionType
from exceptions.exceptions import InvalidOperationError
from risk import FrequencyRule, LargeAmountRule, NewRecipientRule, NightRule, RiskRule
from transaction.currency_converter import CurrencyConverter
from transaction.transaction import Transaction

NOON = datetime(2025, 6, 15, 12, 0)
NIGHT = datetime(2025, 6, 15, 2, 0)
CONFIG = SecurityConfig()


@pytest.fixture
def accounts(bank, registered_client):
    """Три счёта одного клиента. Открываем «днём» — ночью банк не работает."""
    with patch(
        "security.operation_time_guard.datetime",
        **{"now.return_value": NOON},
    ):
        rub = bank.open_account(registered_client, AccountType.DEBET, Currency.RUB)
        rub2 = bank.open_account(registered_client, AccountType.DEBET, Currency.RUB)
        usd = bank.open_account(registered_client, AccountType.DEBET, Currency.USD)
    return rub, rub2, usd


def withdrawal(account, amount="100"):
    return Transaction(
        transaction_type=TransactionType.WITHDRAWAL,
        amount=Decimal(amount),
        currency=account.currency,
        sender=account,
    )


def transfer(sender, receiver, amount="100"):
    return Transaction(
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        amount=Decimal(amount),
        currency=sender.currency,
        sender=sender,
        receiver=receiver,
    )


# ---------- общее ----------

def test_base_rule_is_abstract():
    with pytest.raises(TypeError):
        RiskRule(points=1)


def test_points_must_be_positive():
    with pytest.raises(InvalidOperationError):
        NightRule(CONFIG, points=0)


# ---------- крупная сумма ----------

@pytest.fixture
def large():
    return LargeAmountRule(CONFIG, CurrencyConverter())


def test_large_amount_hit(large, accounts):
    rub, _, _ = accounts

    hit = large.check(withdrawal(rub, "100000"), NOON)

    assert hit.rule == "large_amount"
    assert hit.points == 2


def test_amount_below_threshold(large, accounts):
    rub, _, _ = accounts

    assert large.check(withdrawal(rub, "99999.99"), NOON) is None


@pytest.mark.parametrize(
    "usd_amount, is_large",
    [
        ("1300", True),     # ≈ 106 955 RUB
        ("1000", False),    # ≈  82 273 RUB
    ],
)
def test_large_amount_converted_to_threshold_currency(
    large, accounts, usd_amount, is_large
):
    _, _, usd = accounts

    hit = large.check(withdrawal(usd, usd_amount), NOON)

    assert (hit is not None) == is_large


# ---------- частота ----------

def remember_many(rule, transaction, count, moment):
    for _ in range(count):
        rule.remember(transaction, moment)


def test_eleventh_operation_is_suspicious(accounts):
    rub, _, _ = accounts
    rule = FrequencyRule(CONFIG)
    tx = withdrawal(rub)
    remember_many(rule, tx, 10, NOON)

    hit = rule.check(tx, NOON + timedelta(minutes=1))

    assert hit.rule == "frequency"
    assert "11 операций" in hit.reason


def test_tenth_operation_is_fine(accounts):
    rub, _, _ = accounts
    rule = FrequencyRule(CONFIG)
    tx = withdrawal(rub)
    remember_many(rule, tx, 9, NOON)

    assert rule.check(tx, NOON) is None


def test_old_operations_leave_window(accounts):
    rub, _, _ = accounts
    rule = FrequencyRule(CONFIG)
    tx = withdrawal(rub)
    remember_many(rule, tx, 10, NOON - timedelta(minutes=11))

    assert rule.check(tx, NOON) is None


def test_frequency_counted_per_account(accounts):
    rub, rub2, _ = accounts
    rule = FrequencyRule(CONFIG)
    remember_many(rule, withdrawal(rub), 10, NOON)

    assert rule.check(withdrawal(rub2), NOON) is None


def test_frequency_check_does_not_remember(accounts):
    rub, _, _ = accounts
    rule = FrequencyRule(CONFIG)
    tx = withdrawal(rub)
    for _ in range(20):
        rule.check(tx, NOON)

    assert rule.check(tx, NOON) is None


# ---------- новый получатель ----------

def test_first_transfer_to_recipient(accounts):
    rub, rub2, _ = accounts

    hit = NewRecipientRule().check(transfer(rub, rub2), NOON)

    assert hit.rule == "new_recipient"
    assert hit.points == 1


def test_known_recipient_after_remember(accounts):
    rub, rub2, _ = accounts
    rule = NewRecipientRule()
    rule.remember(transfer(rub, rub2), NOON)

    assert rule.check(transfer(rub, rub2), NOON) is None


def test_check_alone_does_not_make_recipient_known(accounts):
    """Заблокированный перевод не должен «знакомить» со счётом."""
    rub, rub2, _ = accounts
    rule = NewRecipientRule()
    rule.check(transfer(rub, rub2), NOON)

    assert rule.check(transfer(rub, rub2), NOON) is not None


def test_direction_matters(accounts):
    rub, rub2, _ = accounts
    rule = NewRecipientRule()
    rule.remember(transfer(rub, rub2), NOON)

    assert rule.check(transfer(rub2, rub), NOON) is not None


def test_not_a_transfer_ignored(accounts):
    rub, _, _ = accounts

    assert NewRecipientRule().check(withdrawal(rub), NOON) is None


# ---------- ночь ----------

@pytest.mark.parametrize(
    "moment, is_night",
    [
        (NIGHT, True),
        (datetime(2025, 6, 15, 0, 0), True),
        (datetime(2025, 6, 15, 4, 59), True),
        (datetime(2025, 6, 15, 5, 0), False),   # граница: уже утро
        (NOON, False),
    ],
)
def test_night_rule(accounts, moment, is_night):
    rub, _, _ = accounts

    hit = NightRule(CONFIG).check(withdrawal(rub), moment)

    assert (hit is not None) == is_night