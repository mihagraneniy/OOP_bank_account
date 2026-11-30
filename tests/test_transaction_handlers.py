# tests/test_transaction_handlers.py
"""Обработчики TransactionProcessor на настоящих банках и счетах.

Курсы конвертера: 1 USD = 82.2732 RUB, поэтому 8227.32 RUB = 100.00 USD.
Ставка комиссии внешнего перевода по умолчанию — 0.02 (2%).
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from bank.bank import Bank
from enums.enums import (
    AccountType,
    Currency,
    TransactionStatus,
    TransactionType,
)
from exceptions.exceptions import InvalidOperationError
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction
from transaction.transaction_processor import TransactionProcessor


# ---------------------------------------------------------------------
# Фикстуры и помощники
# ---------------------------------------------------------------------

@pytest.fixture(autouse=True)
def daytime():
    """Все тесты файла идут «в полдень», чтобы не мешал ночной запрет.

    autouse=True — фикстура включается сама, для каждого теста.
    """
    with patch(
        "decorators.operation_time_guard.datetime",
        **{"now.return_value": datetime(2025, 6, 15, 12, 0)},
    ):
        yield


@pytest.fixture
def processor():
    return TransactionProcessor(ProcessorConfig(), CurrencyConverter())


@pytest.fixture
def other_bank(client):
    """Второй банк, в котором у того же клиента тоже есть счета."""
    bank = Bank("Другой банк")
    bank.add_client(client)
    return bank


def open_account(
    bank,
    client,
    balance="0",
    currency=Currency.RUB,
    account_type=AccountType.DEBET,
    **kwargs,
):
    """Открывает счёт через банк и кладёт на него стартовый баланс."""
    account = bank.open_account(client, account_type, currency, **kwargs)
    if Decimal(balance) > 0:
        account.deposit(Decimal(balance))
    return account


def make_tx(transaction_type, amount, sender=None, receiver=None, **kwargs):
    """Транзакция в валюте списания (sender, а для пополнения — receiver)."""
    currency = (sender or receiver).currency
    return Transaction(
        transaction_type=transaction_type,
        amount=Decimal(amount),
        currency=currency,
        sender=sender,
        receiver=receiver,
        **kwargs,
    )


def assert_failed(transaction, text):
    assert transaction.status == TransactionStatus.FAILED
    assert text in transaction.reason


# ---------------------------------------------------------------------
# 1. Пополнение
# ---------------------------------------------------------------------

def test_deposit_increases_balance(processor, bank, registered_client):
    account = open_account(bank, registered_client)
    tx = make_tx(TransactionType.DEPOSIT, "500", receiver=account)

    processor.process(tx, receiver_bank=bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert account.balance == Decimal("500")


def test_deposit_without_bank_fails(processor, bank, registered_client):
    account = open_account(bank, registered_client)
    tx = make_tx(TransactionType.DEPOSIT, "500", receiver=account)

    processor.process(tx)

    assert_failed(tx, "receiver_bank")
    assert account.balance == Decimal("0")


def test_deposit_to_account_of_other_bank_fails(
    processor, bank, other_bank, registered_client
):
    account = open_account(bank, registered_client)
    tx = make_tx(TransactionType.DEPOSIT, "500", receiver=account)

    processor.process(tx, receiver_bank=other_bank)

    assert_failed(tx, "не принадлежит")


def test_deposit_to_frozen_account_fails(processor, bank, registered_client):
    account = open_account(bank, registered_client)
    bank.freeze_account(account.id)
    tx = make_tx(TransactionType.DEPOSIT, "500", receiver=account)

    processor.process(tx, receiver_bank=bank)

    assert_failed(tx, "AccountFrozenError")
    assert account.balance == Decimal("0")


# ---------------------------------------------------------------------
# 2. Снятие
# ---------------------------------------------------------------------

def test_withdrawal_decreases_balance(processor, bank, registered_client):
    account = open_account(bank, registered_client, "1000")
    tx = make_tx(TransactionType.WITHDRAWAL, "300", sender=account)

    processor.process(tx, sender_bank=bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert account.balance == Decimal("700")


def test_withdrawal_more_than_balance_fails(
    processor, bank, registered_client
):
    """Правило: обычный счёт в минус уйти не может."""
    account = open_account(bank, registered_client, "100")
    tx = make_tx(TransactionType.WITHDRAWAL, "300", sender=account)

    processor.process(tx, sender_bank=bank)

    assert_failed(tx, "InsufficientFundsError")
    assert account.balance == Decimal("100")


def test_premium_withdrawal_can_go_negative(
    processor, bank, registered_client
):
    """Правило: премиум-счёт может уйти в минус в пределах овердрафта."""
    account = open_account(
        bank,
        registered_client,
        "100",
        account_type=AccountType.PREMIUM,
        max_withdrawal=Decimal("10000"),
        overdraft_limit=Decimal("500"),
        fixed_fee=Decimal("0"),
    )
    tx = make_tx(TransactionType.WITHDRAWAL, "300", sender=account)

    processor.process(tx, sender_bank=bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert account.balance == Decimal("-200")


def test_withdrawal_from_frozen_account_fails(
    processor, bank, registered_client
):
    account = open_account(bank, registered_client, "1000")
    bank.freeze_account(account.id)
    tx = make_tx(TransactionType.WITHDRAWAL, "300", sender=account)

    processor.process(tx, sender_bank=bank)

    assert_failed(tx, "AccountFrozenError")
    assert account.balance == Decimal("1000")


# ---------------------------------------------------------------------
# 3. Внутренний перевод
# ---------------------------------------------------------------------

def test_internal_transfer_same_currency(processor, bank, registered_client):
    sender = open_account(bank, registered_client, "1000")
    receiver = open_account(bank, registered_client)
    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "400",
        sender=sender, receiver=receiver,
    )

    processor.process(tx, sender_bank=bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert sender.balance == Decimal("600")
    assert receiver.balance == Decimal("400")
    assert tx.fee == Decimal("0")


def test_internal_transfer_with_conversion(
    processor, bank, registered_client
):
    """8227.32 RUB -> 100.00 USD."""
    sender = open_account(bank, registered_client, "10000")
    receiver = open_account(bank, registered_client, currency=Currency.USD)
    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "8227.32",
        sender=sender, receiver=receiver,
    )

    processor.process(tx, sender_bank=bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert sender.balance == Decimal("1772.68")
    assert receiver.balance == Decimal("100.00")


def test_internal_transfer_between_different_banks_fails(
    processor, bank, other_bank, registered_client
):
    sender = open_account(bank, registered_client, "1000")
    receiver = open_account(bank, registered_client)
    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "400",
        sender=sender, receiver=receiver,
    )

    processor.process(tx, sender_bank=bank, receiver_bank=other_bank)

    assert_failed(tx, "одном банке")
    assert sender.balance == Decimal("1000")


def test_internal_transfer_to_frozen_account_keeps_money(
    processor, bank, registered_client
):
    """Получатель заморожен — деньги у отправителя даже не списываются."""
    sender = open_account(bank, registered_client, "1000")
    receiver = open_account(bank, registered_client)
    bank.freeze_account(receiver.id)
    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "400",
        sender=sender, receiver=receiver,
    )

    processor.process(tx, sender_bank=bank)

    assert_failed(tx, "AccountFrozenError")
    assert sender.balance == Decimal("1000")
    assert receiver.balance == Decimal("0")


def test_internal_transfer_insufficient_funds(
    processor, bank, registered_client
):
    sender = open_account(bank, registered_client, "100")
    receiver = open_account(bank, registered_client)
    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "400",
        sender=sender, receiver=receiver,
    )

    processor.process(tx, sender_bank=bank)

    assert_failed(tx, "InsufficientFundsError")
    assert sender.balance == Decimal("100")
    assert receiver.balance == Decimal("0")


def test_transfer_rolls_back_when_deposit_fails(
    processor, bank, registered_client, monkeypatch
):
    """Списали, а зачисление упало — деньги возвращаются отправителю."""
    sender = open_account(bank, registered_client, "1000")
    receiver = open_account(bank, registered_client)

    def broken_deposit(amount):
        raise InvalidOperationError("сбой зачисления")

    monkeypatch.setattr(receiver, "deposit", broken_deposit)

    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "400",
        sender=sender, receiver=receiver,
    )

    processor.process(tx, sender_bank=bank)

    assert_failed(tx, "сбой зачисления")
    assert sender.balance == Decimal("1000")
    assert receiver.balance == Decimal("0")


# ---------------------------------------------------------------------
# 4. Внешний перевод
# ---------------------------------------------------------------------

def make_external_tx(sender, receiver, amount, sender_bank, receiver_bank):
    return make_tx(
        TransactionType.EXTERNAL_TRANSFER, amount,
        sender=sender, receiver=receiver,
        sender_bank=sender_bank.id, receiver_bank=receiver_bank.id,
    )


def test_external_transfer_charges_fee(
    processor, bank, other_bank, registered_client
):
    """1000 RUB, комиссия 2% = 20 RUB платит отправитель."""
    sender = open_account(bank, registered_client, "2000")
    receiver = open_account(other_bank, registered_client)
    tx = make_external_tx(sender, receiver, "1000", bank, other_bank)

    processor.process(tx, sender_bank=bank, receiver_bank=other_bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert tx.fee == Decimal("20.00")
    assert sender.balance == Decimal("980.00")
    assert receiver.balance == Decimal("1000")


def test_external_transfer_with_conversion_and_fee(
    processor, bank, other_bank, registered_client
):
    """8227.32 RUB -> 100.00 USD; комиссия 2% = 164.5464 -> 164.55 RUB."""
    sender = open_account(bank, registered_client, "10000")
    receiver = open_account(other_bank, registered_client, currency=Currency.USD)
    tx = make_external_tx(sender, receiver, "8227.32", bank, other_bank)

    processor.process(tx, sender_bank=bank, receiver_bank=other_bank)

    assert tx.status == TransactionStatus.COMPLETED
    assert tx.fee == Decimal("164.55")
    assert sender.balance == Decimal("1608.13")
    assert receiver.balance == Decimal("100.00")


def test_external_transfer_fee_counts_toward_balance(
    processor, bank, other_bank, registered_client
):
    """На счёте ровно сумма перевода, а на комиссию не хватает."""
    sender = open_account(bank, registered_client, "1000")
    receiver = open_account(other_bank, registered_client)
    tx = make_external_tx(sender, receiver, "1000", bank, other_bank)

    processor.process(tx, sender_bank=bank, receiver_bank=other_bank)

    assert_failed(tx, "InsufficientFundsError")
    assert sender.balance == Decimal("1000")
    assert receiver.balance == Decimal("0")


def test_external_transfer_within_same_bank_fails(
    processor, bank, registered_client
):
    sender = open_account(bank, registered_client, "2000")
    receiver = open_account(bank, registered_client)
    tx = make_external_tx(sender, receiver, "1000", bank, bank)

    processor.process(tx, sender_bank=bank, receiver_bank=bank)

    assert_failed(tx, "разными")
    assert sender.balance == Decimal("2000")


def test_external_transfer_bank_id_mismatch_fails(
    processor, bank, other_bank, registered_client
):
    """В транзакции записаны ID банков наоборот."""
    sender = open_account(bank, registered_client, "2000")
    receiver = open_account(other_bank, registered_client)
    tx = make_external_tx(sender, receiver, "1000", other_bank, bank)

    processor.process(tx, sender_bank=bank, receiver_bank=other_bank)

    assert_failed(tx, "не совпадает")
    assert sender.balance == Decimal("2000")


# ---------------------------------------------------------------------
# 5. Поиск банков для очереди
# ---------------------------------------------------------------------

def test_resolve_banks_for_internal_transfer(
    processor, bank, other_bank, registered_client
):
    sender = open_account(bank, registered_client, "100")
    receiver = open_account(bank, registered_client)
    tx = make_tx(
        TransactionType.INTERNAL_TRANSFER, "10",
        sender=sender, receiver=receiver,
    )

    assert processor._resolve_banks(tx, [bank, other_bank]) == (bank, bank)


def test_resolve_banks_for_external_transfer(
    processor, bank, other_bank, registered_client
):
    sender = open_account(bank, registered_client, "100")
    receiver = open_account(other_bank, registered_client)
    tx = make_external_tx(sender, receiver, "10", bank, other_bank)

    assert processor._resolve_banks(tx, [bank, other_bank]) == (
        bank, other_bank
    )


def test_resolve_banks_unknown_bank_gives_none(
    processor, bank, registered_client
):
    """Банка нет в списке — None, а не ошибка."""
    account = open_account(bank, registered_client)
    tx = make_tx(TransactionType.DEPOSIT, "10", receiver=account)

    assert processor._resolve_banks(tx, []) == (None, None)
