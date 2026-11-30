# validators/transaction.py

from __future__ import annotations

from decimal import Decimal
from datetime import datetime
from uuid import UUID
from typing import TYPE_CHECKING

from enums.enums import (
    TransactionType,
    TransactionStatus,
    TransactionPriority,
    Currency,
)
from exceptions.exceptions import InvalidOperationError, TransactionStatusError
from validators.base import BaseValidator

if TYPE_CHECKING:
    from bank_account.bank_account import BankAccount


class TransactionValidator:
    """Валидаторы для транзакций."""

    @staticmethod
    def validate_types(**kwargs) -> None:
        
        from transaction.transaction import Transaction

        schema = {
            "transaction_type": TransactionType,
            "currency": Currency,
            "status": TransactionStatus,
            "priority": TransactionPriority,
            "transaction": Transaction,
        }

        unknown = kwargs.keys() - schema.keys()
        if unknown:
            raise InvalidOperationError(f"Неизвестные поля: {', '.join(unknown)}")

        for field_name, value in kwargs.items():
            expected_type = schema[field_name]
            if not isinstance(value, expected_type):
                raise InvalidOperationError(
                    f"{field_name} должен быть {expected_type.__name__}"
                )

    @staticmethod
    def validate_amount_and_fee(
        amount: Decimal,
        fee: Decimal
    ) -> None:
        """Валидация суммы и комиссии транзакции."""

        BaseValidator.validate_amount(
            amount, "Сумма транзакции", strict=True
        )
        BaseValidator.validate_amount(
            fee, "Комиссия", strict=False
        )

    @staticmethod
    def validate_accounts_by_type(
        transaction_type: TransactionType,
        sender: BankAccount | None,
        receiver: BankAccount | None
    ) -> None:
        """Проверка наличия счетов в зависимости от типа транзакции."""

        from bank_account.bank_account import BankAccount

        for field_name, account in (
            ("sender", sender),
            ("receiver", receiver)
        ):
            if account is not None and not isinstance(account, BankAccount):
                raise InvalidOperationError(
                    f"{field_name} должен быть BankAccount или None, "
                    f"получен {type(account).__name__}"
                )

        if transaction_type == TransactionType.INTERNAL_TRANSFER:
            if sender is None or receiver is None:
                raise InvalidOperationError(
                    "Для внутреннего перевода обязательны оба счета"
                )

        elif transaction_type == TransactionType.DEPOSIT:
            if receiver is None:
                raise InvalidOperationError(
                    "Для пополнения обязателен receiver"
                )

        elif transaction_type == TransactionType.WITHDRAWAL:
            if sender is None:
                raise InvalidOperationError(
                    "Для снятия обязателен sender"
                )

        elif transaction_type == TransactionType.EXTERNAL_TRANSFER:
            if sender is None or receiver is None:
                raise InvalidOperationError(
                    "Для внешнего перевода обязательны оба счета"
                )
            
        else:
            raise InvalidOperationError(
                f"Неизвестный тип транзакции: {transaction_type}"
            )

    @staticmethod
    def validate_bank_details(
        transaction_type: TransactionType,
        sender: BankAccount | None,
        receiver: BankAccount | None,
        sender_bank: UUID | None,
        receiver_bank: UUID | None,
        sender_account_number: str | None,
        receiver_account_number: str | None
    ) -> None:
        """Проверка банковских реквизитов внешнего перевода."""

        if transaction_type != TransactionType.EXTERNAL_TRANSFER:
            return

        required_details = {
            "sender": sender,
            "receiver": receiver,
            "sender_bank": sender_bank,
            "receiver_bank": receiver_bank,
        }

        for field_name, value in required_details.items():
            if value is None:
                raise InvalidOperationError(
                    f"Для внешнего перевода обязательно поле {field_name}"
                )

        BaseValidator.validate_type(sender_bank, UUID, "ID банка отправителя")
        BaseValidator.validate_type(receiver_bank, UUID, "ID банка получателя")

    @staticmethod
    def validate_currency_consistency(
        transaction_currency: Currency,
        sender: BankAccount | None,
        receiver: BankAccount | None
    ) -> None:
        """Валюта транзакции — валюта списания.

        - Есть отправитель: валюта транзакции = валюта счёта sender.
          Счёт получателя может быть в другой валюте — сумму
          конвертирует TransactionProcessor.
        - Нет отправителя (пополнение): валюта транзакции = валюта
          счёта receiver.
        """

        if sender is not None:
            field_name, account = "sender", sender
        elif receiver is not None:
            field_name, account = "receiver", receiver
        else:
            return

        if account.currency != transaction_currency:
            raise InvalidOperationError(
                f"Валюта {field_name} ({account.currency}) не совпадает "
                f"с валютой транзакции ({transaction_currency})"
            )

    @staticmethod
    def validate_temporal_fields(
        id: UUID,
        created_at: datetime,
        scheduled_at: datetime | None,
        processed_at: datetime | None
    ) -> None:
        """Валидация UUID и временных полей."""

        BaseValidator.validate_uuid(id, "ID транзакции")
        BaseValidator.validate_datetime(created_at, "created_at")
        BaseValidator.validate_not_future(created_at, "created_at")

        for field_name, value in (
            ("scheduled_at", scheduled_at),
            ("processed_at", processed_at)
        ):
            if value is not None:
                BaseValidator.validate_datetime(
                    value, field_name, allow_none=True
                )

    @staticmethod
    def validate_status_consistency(
        status: TransactionStatus,
        scheduled_at: datetime | None,
        processed_at: datetime | None
    ) -> None:
        """Проверка согласованности статуса с временными полями."""

        if status == TransactionStatus.SCHEDULED and scheduled_at is None:
            raise InvalidOperationError(
                "Для статуса SCHEDULED обязательно поле scheduled_at"
            )

        terminal_statuses = (
            TransactionStatus.COMPLETED,
            TransactionStatus.FAILED,
            TransactionStatus.CANCELLED,
        )

        if status in terminal_statuses and processed_at is None:
            raise InvalidOperationError(
                f"Для терминального статуса ({status.name}) "
                f"обязательно поле processed_at"
            )

        if (
            processed_at is not None
            and status not in terminal_statuses
        ):
            raise InvalidOperationError(
                "processed_at не может быть установлен "
                "для незавершенного статуса"
            )
        if (
            status == TransactionStatus.PENDING
            and scheduled_at is not None
        ):
            raise InvalidOperationError(
                "Для статуса PENDING поле scheduled_at должно отсутствовать"
            )

    @staticmethod
    def validate_status_transition(
        current_status: TransactionStatus,
        new_status: TransactionStatus,
    ) -> None:
        """Проверка допустимости перехода между статусами."""

        allowed_transitions = {
            TransactionStatus.PENDING: {
                TransactionStatus.PROCESSING,
                TransactionStatus.CANCELLED,
                TransactionStatus.SCHEDULED,   # откладываем до утра
            },
            TransactionStatus.SCHEDULED: {
                TransactionStatus.PROCESSING,
                TransactionStatus.CANCELLED,
                TransactionStatus.SCHEDULED,   # переносим ещё раз
            },
            TransactionStatus.PROCESSING: {
                TransactionStatus.COMPLETED,
                TransactionStatus.FAILED,
            },
        }

        if new_status not in allowed_transitions.get(current_status, set()):
            raise TransactionStatusError(
                f"Недопустимый переход из {current_status.name} "
                f"в {new_status.name}"
            )