# transaction/transaction_queue.py
import heapq
from datetime import datetime

from transaction.transaction import Transaction
from enums.enums import TransactionPriority, TransactionStatus
from validators import TransactionValidator

class TransactionQueue:

    PRIORITY_ORDER = {
        TransactionPriority.HIGH: 0,
        TransactionPriority.NORMAL: 1,
        TransactionPriority.LOW: 2,
    }

    def __init__(self):
        self._queue = []
        self._counter = 0
        self._transactions = {}


    def add(self, transaction: Transaction) -> None:
        TransactionValidator.validate_types(transaction=transaction)

        if transaction.id in self._transactions:
            raise ValueError(
                f"Транзакция {transaction.id} уже находится в очереди!"
            )

        priority = self.PRIORITY_ORDER[transaction.priority]

        heapq.heappush(
            self._queue,
            (priority, self._counter, transaction)
        )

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