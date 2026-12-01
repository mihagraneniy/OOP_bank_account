# transaction/transaction_history.py
"""История обработанных транзакций.

В журнале аудита операция записана на отправителя. История видит
обе стороны: перевод Ивана → Петру есть и у Ивана, и у Петра.
"""

from uuid import UUID

from enums.enums import HistoryDirection, TransactionStatus
from exceptions.exceptions import InvalidOperationError
from transaction.transaction import Transaction
from validators import BaseValidator

FINAL_STATUSES = (
    TransactionStatus.COMPLETED,
    TransactionStatus.FAILED,
    TransactionStatus.CANCELLED,
)


def _owner_id(account) -> UUID | None:
    """ID владельца счёта; None — если счёта нет (например, у пополнения)."""
    return account.owner.id if account is not None else None


def _account_id(account) -> UUID | None:
    return account.id if account is not None else None


class TransactionHistory:
    """Завершённые транзакции в порядке обработки."""

    def __init__(self) -> None:
        self._transactions: list[Transaction] = []
        self._ids: set[UUID] = set()

    def record(self, transaction: Transaction) -> None:
        """Добавить завершённую транзакцию (COMPLETED, FAILED или CANCELLED)."""
        BaseValidator.validate_type(transaction, Transaction, "transaction")
        if transaction.status not in FINAL_STATUSES:
            raise InvalidOperationError(
                "В историю попадают только завершённые транзакции, "
                f"а у этой статус {transaction.status.name}"
            )
        if transaction.id in self._ids:
            raise InvalidOperationError(
                f"Транзакция {transaction.id} уже есть в истории"
            )
        self._transactions.append(transaction)
        self._ids.add(transaction.id)

    @property
    def transactions(self) -> list[Transaction]:
        """Копия списка: снаружи историю не испортить."""
        return list(self._transactions)

    def __len__(self) -> int:
        return len(self._transactions)

    def for_client(
        self,
        client_id: UUID,
        *,
        status: TransactionStatus | None = None,
    ) -> list[Transaction]:
        """Транзакции, где клиент — отправитель ИЛИ получатель."""
        BaseValidator.validate_uuid(client_id, "client_id")
        return [
            tx
            for tx in self._with_status(status)
            if client_id in (_owner_id(tx.sender), _owner_id(tx.receiver))
        ]

    def for_account(
        self,
        account_id: UUID,
        *,
        status: TransactionStatus | None = None,
    ) -> list[Transaction]:
        """Транзакции, где счёт — откуда ИЛИ куда."""
        BaseValidator.validate_uuid(account_id, "account_id")
        return [
            tx
            for tx in self._with_status(status)
            if account_id in (_account_id(tx.sender), _account_id(tx.receiver))
        ]

    @staticmethod
    def direction(transaction: Transaction, client_id: UUID) -> HistoryDirection:
        """Списание, зачисление или перевод между своими — для этого клиента."""
        is_sender = _owner_id(transaction.sender) == client_id
        is_receiver = _owner_id(transaction.receiver) == client_id

        if is_sender and is_receiver:
            return HistoryDirection.INTERNAL
        if is_sender:
            return HistoryDirection.OUTGOING
        if is_receiver:
            return HistoryDirection.INCOMING
        raise InvalidOperationError("Транзакция не относится к этому клиенту")

    def _with_status(self, status: TransactionStatus | None) -> list[Transaction]:
        if status is None:
            return self._transactions
        BaseValidator.validate_type(status, TransactionStatus, "status")
        return [tx for tx in self._transactions if tx.status == status]
