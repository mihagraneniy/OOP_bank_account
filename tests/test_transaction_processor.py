# tests/test_transaction_processor.py
"""Тесты для TransactionProcessor.process.

Логику process — статусы, повторы, фиксацию ошибок — проверяем,
подменяя обработчик в табличке _handlers своей функцией.
Сами обработчики с настоящими счетами — в test_transaction_handlers.py.
"""

from decimal import Decimal

import pytest

from bank_account.bank_account import BankAccount
from enums.enums import (
    AccountType,
    Currency,
    TransactionStatus,
    TransactionType,
)
from exceptions.exceptions import (
    InsufficientFundsError,
    InvalidOperationError,
    OperationTimeError,
    TemporaryTransactionError,
)
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction
from transaction.transaction_processor import TransactionProcessor


@pytest.fixture
def processor():
    return TransactionProcessor(ProcessorConfig(), CurrencyConverter())


@pytest.fixture
def account(client):
    return BankAccount(owner=client, currency=Currency.RUB)


@pytest.fixture
def deposit_tx(account):
    return Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )


def make_handler(*errors):
    """Поддельный обработчик: по очереди выбрасывает ошибки из errors,
    а когда они закончились — завершается успешно.

    Сколько раз его вызвали, видно в handler.calls.
    """
    queue = list(errors)

    def handler(transaction, sender_bank, receiver_bank):
        handler.calls += 1
        if queue:
            raise queue.pop(0)

    handler.calls = 0
    return handler


# ---------- 1. Создание и табличка обработчиков ----------

def test_processor_stores_dependencies():
    config = ProcessorConfig(max_attempts=5)
    converter = CurrencyConverter()

    processor = TransactionProcessor(config, converter)

    assert processor.config is config
    assert processor.currency_converter is converter


@pytest.mark.parametrize("transaction_type", list(TransactionType))
def test_every_transaction_type_has_handler(processor, transaction_type):
    """Добавили тип в enum, но забыли обработчик — тест покраснеет."""
    assert transaction_type in processor._handlers


# ---------- 2. Успешная обработка ----------

def test_process_success_marks_completed(processor, deposit_tx):
    handler = make_handler()
    processor._handlers[TransactionType.DEPOSIT] = handler

    processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.COMPLETED
    assert deposit_tx.attempt_count == 1
    assert deposit_tx.processed_at is not None
    assert handler.calls == 1


# ---------- 3. Бизнес-ошибки: без повторов, сразу FAILED ----------

@pytest.mark.parametrize(
    "error",
    [
        InsufficientFundsError("Недостаточно средств"),
        InvalidOperationError("Счёт не принадлежит банку"),
        OperationTimeError("Операция недоступна в ночное время"),
    ],
)
def test_business_error_fails_without_retry(processor, deposit_tx, error):
    handler = make_handler(error)
    processor._handlers[TransactionType.DEPOSIT] = handler

    processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.FAILED
    assert deposit_tx.reason == str(error)
    assert deposit_tx.attempt_count == 1
    assert handler.calls == 1


def test_non_project_error_is_not_swallowed(processor, deposit_tx):
    """Баг в коде (не ошибка проекта) должен вылететь наружу,
    а не тихо превратиться в «транзакция не прошла»."""
    processor._handlers[TransactionType.DEPOSIT] = make_handler(
        ValueError("баг")
    )

    with pytest.raises(ValueError):
        processor.process(deposit_tx)


# ---------- 4. Временные ошибки: повторы ----------

def test_temporary_error_then_success(processor, deposit_tx):
    """Два раза временная ошибка, на третий — успех (max_attempts=3)."""
    handler = make_handler(
        TemporaryTransactionError("нет связи"),
        TemporaryTransactionError("нет связи"),
    )
    processor._handlers[TransactionType.DEPOSIT] = handler

    processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.COMPLETED
    assert deposit_tx.attempt_count == 3
    assert handler.calls == 3


def test_temporary_error_exhausts_attempts(processor, deposit_tx):
    max_attempts = processor.config.max_attempts
    handler = make_handler(
        *[TemporaryTransactionError("нет связи")] * max_attempts
    )
    processor._handlers[TransactionType.DEPOSIT] = handler

    processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.FAILED
    assert deposit_tx.reason == (
        "code: TemporaryTransactionError, message: нет связи"
    )
    assert deposit_tx.attempt_count == max_attempts
    assert handler.calls == max_attempts


def test_temporary_then_business_error_stops_retries(processor, deposit_tx):
    handler = make_handler(
        TemporaryTransactionError("нет связи"),
        InsufficientFundsError("Недостаточно средств"),
    )
    processor._handlers[TransactionType.DEPOSIT] = handler

    processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.FAILED
    assert "InsufficientFundsError" in deposit_tx.reason
    assert handler.calls == 2


def test_error_with_empty_message_still_has_reason(processor, deposit_tx):
    """Даже с пустым текстом причина непустая: в ней есть код ошибки."""
    processor._handlers[TransactionType.DEPOSIT] = make_handler(
        InsufficientFundsError("")
    )

    processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.FAILED
    assert "InsufficientFundsError" in deposit_tx.reason


# ---------- 5. Что нельзя обрабатывать ----------

def test_cannot_process_completed_transaction(processor, deposit_tx):
    processor._handlers[TransactionType.DEPOSIT] = make_handler()
    processor.process(deposit_tx)

    with pytest.raises(InvalidOperationError):
        processor.process(deposit_tx)


def test_cannot_process_cancelled_transaction(processor, deposit_tx):
    deposit_tx.cancel()

    with pytest.raises(InvalidOperationError):
        processor.process(deposit_tx)


def test_unknown_type_leaves_transaction_pending(processor, deposit_tx):
    """Обработчика нет — ошибка до mark_processing, статус не меняется."""
    del processor._handlers[TransactionType.DEPOSIT]

    with pytest.raises(InvalidOperationError, match="Неизвестный тип"):
        processor.process(deposit_tx)

    assert deposit_tx.status == TransactionStatus.PENDING


# ---------- 6. Проверка владельца счёта ----------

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
