# tests/test_exceptions.py
"""Иерархия исключений проекта.

BaseError
├── BankAccountError  (ошибки счёта)
├── BankError         (ошибки банка)
└── TransactionError  (ошибки транзакций)
    ├── TransactionStatusError
    └── TemporaryTransactionError
"""

import pytest

from exceptions.exceptions import (
    AccountFrozenError,
    BankAccountError,
    BankError,
    BaseError,
    InsufficientFundsError,
    OperationTimeError,
    TemporaryTransactionError,
    TransactionError,
    TransactionStatusError,
)


@pytest.mark.parametrize(
    "error_class",
    [TransactionStatusError, TemporaryTransactionError],
)
def test_transaction_errors_inherit_transaction_error(error_class):
    assert issubclass(error_class, TransactionError)
    assert issubclass(error_class, BaseError)


@pytest.mark.parametrize(
    "error_class",
    [TransactionStatusError, TemporaryTransactionError],
)
def test_transaction_errors_are_not_account_or_bank_errors(error_class):
    assert not issubclass(error_class, BankAccountError)
    assert not issubclass(error_class, BankError)


@pytest.mark.parametrize(
    "error_class",
    [InsufficientFundsError, AccountFrozenError, OperationTimeError],
)
def test_account_and_bank_errors_are_not_transaction_errors(error_class):
    """Поэтому процессор ловит BaseError, а не TransactionError."""
    assert not issubclass(error_class, TransactionError)
    assert issubclass(error_class, BaseError)


def test_transaction_error_message_format():
    error = TemporaryTransactionError("нет связи")

    assert str(error) == "code: TemporaryTransactionError, message: нет связи"
    assert error.code == "TemporaryTransactionError"


def test_catch_any_transaction_error_with_base_class():
    with pytest.raises(TransactionError):
        raise TransactionStatusError("недопустимый переход")
