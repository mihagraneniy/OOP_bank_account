# bank/bank_report.py
"""Отчёты банка: топ клиентов, общий баланс, статистика транзакций.

Разные валюты складываем, переводя в одну — валюту отчёта (по умолчанию RUB).
"""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from bank.bank import Bank
from client.client import Client
from enums.enums import AccountStatus, Currency, TransactionStatus
from transaction.currency_converter import CurrencyConverter
from transaction.transaction_history import TransactionHistory
from validators import BaseValidator

ZERO = Decimal("0")


@dataclass(frozen=True)
class ClientTotal:
    """Строка рейтинга: клиент и сумма всех его открытых счетов."""

    client: Client
    total: Decimal  # в валюте отчёта
    accounts: int  # сколько открытых счетов


@dataclass(frozen=True)
class TransactionStats:
    """Статистика по истории транзакций."""

    total: int
    by_status: Counter = field(default_factory=Counter)  # "COMPLETED" → 30
    by_type: Counter = field(default_factory=Counter)  # "WITHDRAWAL" → 12
    completed_amount: Decimal = ZERO  # оборот выполненных, в валюте отчёта

    @property
    def success_rate(self) -> float:
        """Доля выполненных, в процентах (одна цифра после запятой)."""
        if self.total == 0:
            return 0.0
        return round(self.by_status["COMPLETED"] / self.total * 100, 1)


class BankReport:
    """Отчёты по банку в одной валюте."""

    def __init__(
        self,
        bank: Bank,
        converter: CurrencyConverter,
        currency: Currency = Currency.RUB,
    ) -> None:
        BaseValidator.validate_type(bank, Bank, "bank")
        BaseValidator.validate_type(converter, CurrencyConverter, "converter")
        BaseValidator.validate_type(currency, Currency, "currency")
        self._bank = bank
        self._converter = converter
        self._currency = currency

    @property
    def currency(self) -> Currency:
        return self._currency

    # ---------- баланс ----------

    def total_balance(self) -> dict[Currency, Decimal]:
        """Сумма по каждой валюте отдельно, без конвертации."""
        return self._bank.get_total_balance()

    def total_balance_converted(self) -> Decimal:
        """Всё вместе, в валюте отчёта."""
        return sum(
            (
                self._convert(amount, currency)
                for currency, amount in self.total_balance().items()
            ),
            ZERO,
        )

    # ---------- клиенты ----------

    def top_clients(self, n: int = 3) -> list[ClientTotal]:
        """Самые богатые клиенты по сумме открытых счетов (в валюте отчёта)."""
        BaseValidator.validate_int(n, "n", min_value=1)

        rows: dict = {}  # client.id → [client, сумма, счетов]
        for account in self._bank.accounts.values():
            if account.status == AccountStatus.CLOSED:
                continue
            row = rows.setdefault(account.owner.id, [account.owner, ZERO, 0])
            row[1] += self._convert(account.balance, account.currency)
            row[2] += 1

        ranking = sorted(
            (
                ClientTotal(client, total, count)
                for client, total, count in rows.values()
            ),
            key=lambda row: (-row.total, row.client.name),
        )
        return ranking[:n]

    # ---------- транзакции ----------

    def transaction_stats(self, history: TransactionHistory) -> TransactionStats:
        BaseValidator.validate_type(history, TransactionHistory, "history")
        transactions = history.transactions
        completed = [
            tx for tx in transactions if tx.status == TransactionStatus.COMPLETED
        ]
        return TransactionStats(
            total=len(transactions),
            by_status=Counter(tx.status.name for tx in transactions),
            by_type=Counter(tx.transaction_type.name for tx in transactions),
            completed_amount=sum(
                (self._convert(tx.amount, tx.currency) for tx in completed),
                ZERO,
            ),
        )

    # ---------- конвертация ----------

    def _convert(self, amount: Decimal, currency: Currency) -> Decimal:
        """В валюту отчёта.

        Конвертер принимает только суммы > 0, а баланс бывает нулевым
        и отрицательным (овердрафт) — ноль и знак обрабатываем сами.
        """
        if amount == 0:
            return ZERO
        converted = self._converter.convert(abs(amount), currency, self._currency)
        return converted if amount > 0 else -converted
