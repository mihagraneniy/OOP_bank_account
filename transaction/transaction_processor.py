# transaction/transaction_processor.py

from bank.bank import Bank
from bank_account.bank_account import BankAccount
from exceptions.exceptions import InvalidOperationError

from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction


class TransactionProcessor:

    def __init__(
        self,
        config: ProcessorConfig,
        currency_converter: CurrencyConverter
    ) -> None:
        self.config = config
        self.currency_converter = currency_converter

    def process(
        self,
        transaction: Transaction,
        sender_bank: Bank | None = None,
        receiver_bank: Bank | None = None
    ) -> None:
        pass

    def _process_deposit(
        self,
        transaction: Transaction,
        bank: Bank
    ) -> None:
        pass

    def _process_withdrawal(
        self,
        transaction: Transaction,
        bank: Bank
    ) -> None:
        pass

    def _process_internal_transfer(
        self,
        transaction: Transaction,
        bank: Bank
    ) -> None:
        pass

    def _process_external_transfer(
        self,
        transaction: Transaction,
        sender_bank: Bank,
        receiver_bank: Bank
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
