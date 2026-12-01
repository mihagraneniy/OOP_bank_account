# transaction/transaction_queue.py
import heapq
from datetime import datetime

from audit.audit_log import AuditLog
from enums.enums import AuditEvent, AuditLevel, TransactionPriority, TransactionStatus
from transaction.transaction import Transaction
from validators import TransactionValidator


class TransactionQueue:

    PRIORITY_ORDER = {
        TransactionPriority.HIGH: 0,
        TransactionPriority.NORMAL: 1,
        TransactionPriority.LOW: 2,
    }

    def __init__(self, audit_log: AuditLog | None = None):
        """audit_log — журнал: «поставлена в очередь», «отменена»."""
        self._queue = []
        self._counter = 0
        self._transactions = {}
        self.audit_log = audit_log

    def add(self, transaction: Transaction) -> None:
        """Новая транзакция в очередь (пишется в журнал)."""
        TransactionValidator.validate_types(transaction=transaction)

        if transaction.id in self._transactions:
            raise ValueError(
                f"Транзакция {transaction.id} уже находится в очереди!"
            )

        self._push(transaction)
        self._audit(
            AuditEvent.TRANSACTION_QUEUED,
            "Транзакция поставлена в очередь",
            transaction,
            priority=transaction.priority.name,
            scheduled_at=(
                transaction.scheduled_at.isoformat()
                if transaction.scheduled_at else None
            ),
        )

    def requeue(self, transaction: Transaction) -> None:
        """Вернуть в очередь отложенную транзакцию.

        В журнал НЕ пишем: процессор уже записал «отложена до утра»,
        а «поставлена в очередь» второй раз только запутает.
        """
        TransactionValidator.validate_types(transaction=transaction)
        self._push(transaction)

    def _push(self, transaction: Transaction) -> None:
        priority = self.PRIORITY_ORDER[transaction.priority]
        heapq.heappush(self._queue, (priority, self._counter, transaction))
        self._counter += 1
        self._transactions[transaction.id] = transaction

    @staticmethod
    def _is_ready(
        transaction: Transaction,
        now: datetime | None = None
    ) -> bool:
        """Можно ли уже выполнять транзакцию.

        Обычная (не отложенная) — можно всегда.
        Отложенная — только когда наступило её время scheduled_at.
        """
        if (
            transaction.status != TransactionStatus.SCHEDULED
            or transaction.scheduled_at is None
        ):
            return True

        if now is None:
            now = datetime.now(tz=transaction.scheduled_at.tzinfo)

        return transaction.scheduled_at <= now

    def get_next(self, now: datetime | None = None) -> Transaction | None:
        """Показывает следующую готовую транзакцию, не забирая её."""
        if not self._queue:
            return None

        item = min(
            (
                entry for entry in self._queue
                if entry[2].status != TransactionStatus.CANCELLED
                and self._is_ready(entry[2], now)
            ),
            key=lambda entry: (entry[0], entry[1]),
            default=None,
        )
        return item[2] if item is not None else None

    def cancel(self, transaction_id) -> bool:
        transaction = self._transactions.get(transaction_id)

        if transaction is None:
            return False

        transaction.cancel()
        self._audit(
            AuditEvent.TRANSACTION_CANCELLED, "Транзакция отменена", transaction
        )

        return True

    def pop_next(self, now: datetime | None = None) -> Transaction | None:
        """Забирает следующую готовую транзакцию из очереди.

        Отменённые выбрасываются. Отложенные, чьё время ещё
        не наступило, остаются в очереди.
        """
        not_ready_yet = []
        result = None

        while self._queue:
            entry = heapq.heappop(self._queue)
            transaction = entry[2]

            if transaction.status == TransactionStatus.CANCELLED:
                self._transactions.pop(transaction.id, None)
                continue

            if not self._is_ready(transaction, now):
                # Рано: откладываем в сторонку, потом вернём в очередь.
                not_ready_yet.append(entry)
                continue

            self._transactions.pop(transaction.id, None)
            result = transaction
            break

        # Возвращаем отложенные обратно в очередь.
        for entry in not_ready_yet:
            heapq.heappush(self._queue, entry)

        return result

    def __len__(self)-> int:
        return len(self._queue)

    def _audit(self, event, message, transaction, **details) -> None:
        """Запись в журнал, если он подключён."""
        if self.audit_log is not None:
            self.audit_log.log_transaction(
                AuditLevel.INFO, event, message, transaction, details=details
            )
