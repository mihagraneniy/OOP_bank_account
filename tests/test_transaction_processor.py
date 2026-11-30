# tests/test_transaction_processor.py
"""Тесты для TransactionProcessor (пока — создание и проверка владельца)."""

import pytest

from bank_account.bank_account import BankAccount
from enums.enums import AccountType, Currency
from exceptions.exceptions import InvalidOperationError
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction_processor import TransactionProcessor


@pytest.fixture
def processor():
    return TransactionProcessor(ProcessorConfig(), CurrencyConverter())


def test_processor_stores_dependencies():
    config = ProcessorConfig(max_attempts=5)
    converter = CurrencyConverter()

    processor = TransactionProcessor(config, converter)

    assert processor.config is config
    assert processor.currency_converter is converter


def test_validate_account_ownership_accepts_own_account(
    processor, bank, registered_client
):
    account = bank.open_account(
        registered_client, AccountType.DEBET, Currency.RUB
    )

    processor._validate_account_ownership(bank, account, "sender")


def test_validate_account_ownership_rejects_foreign_account(
    processor, bank, client
):
    """Счёт создан напрямую, а не через банк — банку он не принадлежит."""
    account = BankAccount(owner=client, currency=Currency.RUB)

    with pytest.raises(InvalidOperationError, match="sender"):
        processor._validate_account_ownership(bank, account, "sender")
