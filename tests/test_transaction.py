# tests/test_transaction.py

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from bank_account.bank_account import BankAccount
from enums.enums import (
    Currency,
    TransactionType,
    TransactionStatus,
    TransactionPriority,
)
from exceptions.exceptions import (
    InvalidOperationError,
    TransactionStatusError,
)
from validators import TransactionValidator
from transaction.transaction import Transaction


@pytest.fixture
def account(client):
    """Банковский счёт в рублях."""
    return BankAccount(owner=client, currency=Currency.RUB)


@pytest.fixture
def second_account(make_client):
    """Второй счёт другого клиента."""
    owner = make_client(
        name="Пётр Петров",
        email="petr@example.com",
        phone="+79990001123",
    )
    return BankAccount(owner=owner, currency=Currency.RUB)


# ---------------------------------------------------------
# 0. validate_types: проверка типов полей
# ---------------------------------------------------------

def test_validate_types_accepts_all_valid():
    """Все 4 поля с корректными типами — ошибки нет."""
    TransactionValidator.validate_types(
        transaction_type=TransactionType.DEPOSIT,
        currency=Currency.RUB,
        status=TransactionStatus.PENDING,
        priority=TransactionPriority.NORMAL,
    )


def test_validate_types_accepts_empty_kwargs():
    """Пустой набор — нечего проверять, ошибки нет."""
    TransactionValidator.validate_types()


def test_validate_types_accepts_subset():
    """Метод валидирует только переданные поля."""
    TransactionValidator.validate_types(
        transaction_type=TransactionType.DEPOSIT,
    )


def test_validate_types_rejects_unknown_field():
    """Неизвестное поле → InvalidOperationError."""
    with pytest.raises(InvalidOperationError, match="Неизвестные поля"):
        TransactionValidator.validate_types(
            transaction_type=TransactionType.DEPOSIT,
            amount=Decimal("100"),
        )


@pytest.mark.parametrize(
    "field_name, bad_value, expected_type_name",
    [
        ("transaction_type", "DEPOSIT", "TransactionType"),
        ("currency", "RUB", "Currency"),
        ("status", 1, "TransactionStatus"),
        ("priority", object(), "TransactionPriority"),
    ],
)
def test_validate_types_rejects_wrong_type(
    field_name, bad_value, expected_type_name
):
    """Неверный тип поля → InvalidOperationError с именем поля."""
    with pytest.raises(InvalidOperationError) as exc:
        TransactionValidator.validate_types(**{field_name: bad_value})

    msg = str(exc.value)
    assert field_name in msg
    assert expected_type_name in msg


def test_validate_types_rejects_none():
    """None — не валидное значение для enum-поля."""
    with pytest.raises(InvalidOperationError):
        TransactionValidator.validate_types(currency=None)


# ---------------------------------------------------------
# 1. Создание транзакций и валидация полей
# ---------------------------------------------------------

def test_create_deposit_transaction(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("1000.00"),
        currency=Currency.RUB,
        receiver=account,
    )

    assert transaction.transaction_type == TransactionType.DEPOSIT
    assert transaction.amount == Decimal("1000.00")
    assert transaction.currency == Currency.RUB
    assert transaction.receiver is account
    assert transaction.status == TransactionStatus.PENDING
    assert transaction.fee == Decimal("0")


def test_create_withdrawal_transaction(account):
    transaction = Transaction(
        transaction_type=TransactionType.WITHDRAWAL,
        amount=Decimal("500.00"),
        currency=Currency.RUB,
        sender=account,
    )

    assert transaction.sender is account
    assert transaction.receiver is None


def test_create_internal_transfer(account, second_account):
    transaction = Transaction(
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        amount=Decimal("250.00"),
        currency=Currency.RUB,
        sender=account,
        receiver=second_account,
    )

    assert transaction.sender is account
    assert transaction.receiver is second_account


def test_create_external_transfer(account, second_account):
    """Внешний перевод: оба счёта и ID обоих банков."""
    sender_bank_id = uuid4()
    receiver_bank_id = uuid4()

    transaction = Transaction(
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
        amount=Decimal("750.00"),
        currency=Currency.RUB,
        sender=account,
        receiver=second_account,
        sender_bank=sender_bank_id,
        receiver_bank=receiver_bank_id,
    )

    assert transaction.sender is account
    assert transaction.receiver is second_account
    assert transaction.sender_bank == sender_bank_id
    assert transaction.receiver_bank == receiver_bank_id


def test_external_transfer_requires_both_accounts(account):
    """Без счёта получателя внешний перевод не создаётся."""
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
            amount=Decimal("750.00"),
            currency=Currency.RUB,
            sender=account,
            sender_bank=uuid4(),
            receiver_bank=uuid4(),
        )


def test_external_transfer_requires_both_bank_ids(account, second_account):
    """Без ID банка получателя внешний перевод не создаётся."""
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
            amount=Decimal("750.00"),
            currency=Currency.RUB,
            sender=account,
            receiver=second_account,
            sender_bank=uuid4(),
        )


def test_external_transfer_rejects_bank_name_instead_of_id(
    account, second_account
):
    """Банк задаётся UUID, а не названием."""
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
            amount=Decimal("750.00"),
            currency=Currency.RUB,
            sender=account,
            receiver=second_account,
            sender_bank=uuid4(),
            receiver_bank="Другой банк",
        )


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-100")])
def test_transaction_rejects_non_positive_amount(account, amount):
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.DEPOSIT,
            amount=amount,
            currency=Currency.RUB,
            receiver=account,
        )


def test_transaction_rejects_negative_fee(account):
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.DEPOSIT,
            amount=Decimal("100"),
            currency=Currency.RUB,
            receiver=account,
            fee=Decimal("-1"),
        )


def test_transaction_rejects_missing_required_account():
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.DEPOSIT,
            amount=Decimal("100"),
            currency=Currency.RUB,
        )


def test_internal_transfer_requires_both_accounts(account):
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.INTERNAL_TRANSFER,
            amount=Decimal("100"),
            currency=Currency.RUB,
            sender=account,
        )


def test_transaction_rejects_currency_mismatch(account):
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.DEPOSIT,
            amount=Decimal("100"),
            currency=Currency.USD,
            receiver=account,
        )


# ---------- Валюта: транзакция в валюте списания ----------

@pytest.fixture
def usd_account(make_client):
    """Долларовый счёт другого клиента."""
    owner = make_client(
        name="Джон Смит",
        email="john@example.com",
        phone="+79990001124",
    )
    return BankAccount(owner=owner, currency=Currency.USD)


def test_internal_transfer_allows_receiver_in_other_currency(
    account, usd_account
):
    """RUB -> USD: транзакция в валюте отправителя, конвертирует процессор."""
    transaction = Transaction(
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        amount=Decimal("1000"),
        currency=Currency.RUB,
        sender=account,
        receiver=usd_account,
    )

    assert transaction.currency == Currency.RUB
    assert transaction.receiver.currency == Currency.USD


def test_external_transfer_allows_receiver_in_other_currency(
    account, usd_account
):
    transaction = Transaction(
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
        amount=Decimal("1000"),
        currency=Currency.RUB,
        sender=account,
        receiver=usd_account,
        sender_bank=uuid4(),
        receiver_bank=uuid4(),
    )

    assert transaction.receiver is usd_account


def test_transfer_rejects_currency_different_from_sender(
    account, usd_account
):
    """Валюта транзакции должна совпадать с валютой счёта отправителя."""
    with pytest.raises(InvalidOperationError, match="sender"):
        Transaction(
            transaction_type=TransactionType.INTERNAL_TRANSFER,
            amount=Decimal("10"),
            currency=Currency.USD,
            sender=account,
            receiver=usd_account,
        )


def test_withdrawal_rejects_currency_mismatch(account):
    with pytest.raises(InvalidOperationError, match="sender"):
        Transaction(
            transaction_type=TransactionType.WITHDRAWAL,
            amount=Decimal("100"),
            currency=Currency.USD,
            sender=account,
        )


def test_external_transfer_requires_bank_details(account):
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
            amount=Decimal("100"),
            currency=Currency.RUB,
            sender=account,
        )


def test_scheduled_transaction_requires_scheduled_at(account):
    with pytest.raises(InvalidOperationError):
        Transaction(
            transaction_type=TransactionType.DEPOSIT,
            amount=Decimal("100"),
            currency=Currency.RUB,
            receiver=account,
            status=TransactionStatus.SCHEDULED,
        )


# ---------------------------------------------------------
# 2. Успешные переходы между статусами
# ---------------------------------------------------------

def test_pending_transaction_can_be_processed(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.mark_processing()
    assert transaction.status == TransactionStatus.PROCESSING


def test_processing_transaction_can_be_completed(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.mark_processing()
    transaction.mark_completed()

    assert transaction.status == TransactionStatus.COMPLETED
    assert transaction.processed_at is not None


def test_processing_transaction_can_be_failed(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.mark_processing()
    transaction.mark_failed("Ошибка обработки")

    assert transaction.status == TransactionStatus.FAILED
    assert transaction.processed_at is not None
    assert transaction.reason == "Ошибка обработки"


def test_pending_transaction_can_be_cancelled(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.cancel()

    assert transaction.status == TransactionStatus.CANCELLED
    assert transaction.processed_at is not None


def test_scheduled_transaction_can_be_processed_after_scheduled_time(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
        status=TransactionStatus.SCHEDULED,
        scheduled_at=datetime.now() - timedelta(minutes=1),
    )
    transaction.mark_processing()
    assert transaction.status == TransactionStatus.PROCESSING


# ---------------------------------------------------------
# 3. Запрещённые переходы и некорректные данные
# ---------------------------------------------------------

def test_pending_transaction_cannot_be_completed_directly(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    with pytest.raises(TransactionStatusError):
        transaction.mark_completed()


def test_pending_transaction_cannot_be_marked_failed_directly(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    with pytest.raises(TransactionStatusError):
        transaction.mark_failed("Ошибка")


def test_completed_transaction_cannot_be_cancelled(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.mark_processing()
    transaction.mark_completed()

    with pytest.raises(TransactionStatusError):
        transaction.cancel()


def test_cancelled_transaction_cannot_be_processed(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.cancel()

    with pytest.raises(TransactionStatusError):
        transaction.mark_processing()


def test_scheduled_transaction_cannot_be_processed_early(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
        status=TransactionStatus.SCHEDULED,
        scheduled_at=datetime.now() + timedelta(hours=1),
    )
    with pytest.raises(TransactionStatusError):
        transaction.mark_processing()


def test_failed_transaction_cannot_be_completed_again(account):
    transaction = Transaction(
        transaction_type=TransactionType.DEPOSIT,
        amount=Decimal("100"),
        currency=Currency.RUB,
        receiver=account,
    )
    transaction.mark_processing()
    transaction.mark_failed("Ошибка обработки")

    with pytest.raises(TransactionStatusError):
        transaction.mark_completed()