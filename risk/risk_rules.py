# risk/risk_rules.py
"""Правила оценки риска операции.

У каждого правила два метода:
    check(transaction, now)    — смотрит, сработало ли; ничего не запоминает;
    remember(transaction, now) — запоминает РАЗРЕШЁННУЮ операцию
                                 (нужно правилам с памятью).
"""

from abc import ABC, abstractmethod
from collections import deque
from datetime import datetime, timedelta
from uuid import UUID

from security.security_config import SecurityConfig
from enums.enums import TransactionType
from risk.risk_result import RiskHit
from transaction.currency_converter import CurrencyConverter
from transaction.transaction import Transaction
from validators import BaseValidator

TRANSFER_TYPES = (
    TransactionType.INTERNAL_TRANSFER,
    TransactionType.EXTERNAL_TRANSFER,
)


def _acting_account_id(transaction: Transaction) -> UUID | None:
    """Чей счёт действует: отправитель, а у пополнения — получатель."""
    account = transaction.sender or transaction.receiver
    return account.id if account is not None else None


def _transfer_pair(transaction: Transaction) -> tuple | None:
    """(откуда, куда) для перевода; None — если это не перевод."""
    if transaction.transaction_type not in TRANSFER_TYPES:
        return None
    if transaction.sender is None:
        return None
    if transaction.receiver is not None:
        target = transaction.receiver.id
    else:
        target = transaction.receiver_account_number   # внешний счёт по номеру
    return (transaction.sender.id, target)


class RiskRule(ABC):
    """Базовое правило. Наследник задаёт name и пишет check."""

    name: str = "rule"

    def __init__(self, points: int) -> None:
        BaseValidator.validate_int(points, "points", min_value=1)
        self.points = points

    @abstractmethod
    def check(self, transaction: Transaction, now: datetime) -> RiskHit | None:
        """RiskHit, если правило сработало, иначе None."""

    def remember(self, transaction: Transaction, now: datetime) -> None:
        """По умолчанию правилу нечего запоминать."""

    def _hit(self, reason: str) -> RiskHit:
        return RiskHit(rule=self.name, points=self.points, reason=reason)


class LargeAmountRule(RiskRule):
    """Сумма (в валюте порога) не меньше порога."""

    name = "large_amount"

    def __init__(
        self,
        config: SecurityConfig,
        converter: CurrencyConverter,
        points: int = 2,
    ) -> None:
        super().__init__(points)
        self._config = config
        self._converter = converter

    def check(self, transaction: Transaction, now: datetime) -> RiskHit | None:
        currency = self._config.large_amount_currency
        amount = self._converter.convert(
            transaction.amount, transaction.currency, currency
        )
        if amount >= self._config.large_amount_threshold:
            return self._hit(
                f"Крупная сумма: {amount} {currency.value} "
                f"(порог {self._config.large_amount_threshold})"
            )
        return None


class FrequencyRule(RiskRule):
    """Слишком много операций по одному счёту за короткое время."""

    name = "frequency"

    def __init__(self, config: SecurityConfig, points: int = 2) -> None:
        super().__init__(points)
        self._limit = config.suspicious_frequency_threshold
        self._window = timedelta(minutes=config.suspicious_frequency_window_minutes)
        # счёт → времена его разрешённых операций (старые — слева)
        self._history: dict[UUID, deque[datetime]] = {}

    def check(self, transaction: Transaction, now: datetime) -> RiskHit | None:
        account_id = _acting_account_id(transaction)
        if account_id is None:
            return None

        count = len(self._recent(account_id, now)) + 1    # +1 — текущая
        if count > self._limit:
            return self._hit(
                f"{count} операций за {self._window} (лимит {self._limit})"
            )
        return None

    def remember(self, transaction: Transaction, now: datetime) -> None:
        account_id = _acting_account_id(transaction)
        if account_id is not None:
            self._history.setdefault(account_id, deque()).append(now)

    def _recent(self, account_id: UUID, now: datetime) -> deque[datetime]:
        """Операции счёта внутри окна; более старые выбрасываем."""
        times = self._history.get(account_id, deque())
        while times and times[0] < now - self._window:
            times.popleft()
        return times


class NewRecipientRule(RiskRule):
    """Первый перевод с этого счёта этому получателю."""

    name = "new_recipient"

    def __init__(self, points: int = 1) -> None:
        super().__init__(points)
        self._known_pairs: set[tuple] = set()

    def check(self, transaction: Transaction, now: datetime) -> RiskHit | None:
        pair = _transfer_pair(transaction)
        if pair is not None and pair not in self._known_pairs:
            return self._hit("Первый перевод этому получателю")
        return None

    def remember(self, transaction: Transaction, now: datetime) -> None:
        pair = _transfer_pair(transaction)
        if pair is not None:
            self._known_pairs.add(pair)


class NightRule(RiskRule):
    """Операция в ночные часы из SecurityConfig."""

    name = "night"

    def __init__(self, config: SecurityConfig, points: int = 1) -> None:
        super().__init__(points)
        self._config = config

    def check(self, transaction: Transaction, now: datetime) -> RiskHit | None:
        if self._config.is_night_time(now):
            return self._hit(f"Операция ночью ({now:%H:%M})")
        return None
