# transaction/transaction_processor.py


class TransactionProcessor:

    def __init__(
        self,
        sender_bank: Bank | None = None,
        receiver_bank: Bank | None = None
    ) -> None:
        self.sender_bank = sender_bank
        self.receiver_bank = receiver_bank

    def process(
        self,
        transaction: Transaction,
        sender_bank: Bank | None = None,
        receiver_bank: Bank | None = None
    ) -> None:
        pass 

    def _process_deposit(self, transaction, bank):
        pass

    def _process_withdrawal(self, transaction, bank):
        pass

    def _process_internal_transfer(self, transaction, bank):
        pass

    def _process_external_transfer(
        self,
        transaction,
        sender_bank,
        receiver_bank
    ):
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