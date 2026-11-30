# transaction/transaction_processor.py

from bank.bank import Bank
from bank_account.bank_account import BankAccount
from enums.enums import TransactionStatus, TransactionType
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction

from exceptions.exceptions import (
    BaseError,
    InvalidOperationError,
    TemporaryTransactionError,
)


class TransactionProcessor:

    def __init__(
        self,
        config: ProcessorConfig,
        currency_converter: CurrencyConverter
    ) -> None:
        self.config = config
        self.currency_converter = currency_converter
        self._handlers = {
            TransactionType.DEPOSIT: self._process_deposit,
            TransactionType.WITHDRAWAL: self._process_withdrawal,
            TransactionType.INTERNAL_TRANSFER: self._process_internal_transfer,
            TransactionType.EXTERNAL_TRANSFER: self._process_external_transfer,
        }

    def process(
        self,
        transaction: Transaction,
        sender_bank: Bank | None = None,
        receiver_bank: Bank | None = None
    ) -> None:

        # Проверим статус
        if transaction.status in (
            TransactionStatus.COMPLETED,
            TransactionStatus.FAILED,
            TransactionStatus.CANCELLED,
            TransactionStatus.PROCESSING,
        ):
            raise InvalidOperationError(
                f"Нельзя обработать транзакцию со статусом {transaction.status}"
            )

        # Ищем нужный обработчик
        handler = self._handlers.get(transaction.transaction_type)
        if handler is None:
            raise InvalidOperationError(
                f'Неизвестный тип транзакции: {transaction.transaction_type}'
            )
        # Переводим в обработку
        transaction.mark_processing()

        for _ in range(self.config.max_attempts):
            transaction.increment_attempt()
            try:
                handler(transaction, sender_bank, receiver_bank)
            except TemporaryTransactionError as exc:
                # Временная ошибка: пробуем ещё раз, пока есть попытки.
                if transaction.attempt_count >= self.config.max_attempts:
                    transaction.mark_failed(str(exc))
                    return
            except BaseError as exc:
                # Бизнес-ошибка (нет денег, счёт заморожен, ночь...):
                # повтор не поможет — сразу фиксируем отказ.
                # Ловим именно BaseError, а не TransactionError: ошибки
                # счетов (BankAccountError) и банка (BankError) тоже
                # должны переводить транзакцию в FAILED.
                # Порядок except важен: TemporaryTransactionError тоже
                # наследник BaseError, поэтому он стоит выше.
                # str(exc) у ошибок проекта — "code: <Класс>, message: <текст>",
                # так что причина всегда непустая и видно тип ошибки.
                transaction.mark_failed(str(exc))
                return
            else:
                transaction.mark_completed()
                return


    def _process_deposit(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        pass

    def _process_withdrawal(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        pass

    def _process_internal_transfer(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        pass

    def _process_external_transfer(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        pass

    def _validate_account_ownership(
        self,
        bank: Bank,
        account: BankAccount,
        field_name: str
    ) -> None:
        if not bank.owns_account(account):
            raise InvalidOperationError(
                f"Счёт {field_name} не принадлежит указанному банку"
            )
