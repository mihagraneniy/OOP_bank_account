# reports/report_builder.py
"""ReportBuilder: отчёты по клиенту, банку и рискам.

Сам ничего не считает — берёт готовое у BankReport, AuditReport
и TransactionHistory и раскладывает по таблицам Report.
Значения кладёт как есть (Decimal, enum, datetime): в строки
их превращает plain() при выводе.
"""

from uuid import UUID

from audit import AuditLog, AuditReport
from bank.bank import Bank
from bank.bank_report import BankReport
from enums.enums import Currency, ReportKind, TransactionStatus, TransactionType
from exceptions.exceptions import InvalidOperationError
from reports.report import Report, Table
from transaction.currency_converter import CurrencyConverter
from transaction.transaction_history import TransactionHistory
from validators import BaseValidator

# Класс счёта → «Дебетовый», «Премиум»...
ACCOUNT_LABELS = {
    account_class: account_type.value
    for account_type, account_class in Bank.ACCOUNT_TYPE_TO_CLASS.items()
}


def _short_id(value: UUID) -> str:
    """Последние 4 символа ID — для людей хватает."""
    return f"…{str(value)[-4:]}"


class ReportBuilder:
    """Собирает отчёты из готовых данных банка, истории и журнала."""

    def __init__(
        self,
        bank: Bank,
        history: TransactionHistory,
        audit_log: AuditLog,
        converter: CurrencyConverter,
        *,
        currency: Currency = Currency.RUB,
        top: int = 3,
    ) -> None:
        BaseValidator.validate_type(bank, Bank, "bank")
        BaseValidator.validate_type(history, TransactionHistory, "history")
        BaseValidator.validate_type(audit_log, AuditLog, "audit_log")
        BaseValidator.validate_int(top, "top", min_value=1)

        self._bank = bank
        self._history = history
        # BankReport сам проверит converter и currency.
        self._bank_report = BankReport(bank, converter, currency)
        self._audit = AuditReport(audit_log)
        self._top = top

    @property
    def history(self) -> TransactionHistory:
        """История — нужна графику движения баланса."""
        return self._history

    # ---------- по клиенту ----------

    def client_report(self, client_id: UUID) -> Report:
        BaseValidator.validate_uuid(client_id, "client_id")
        client = self._bank.clients.get(client_id)
        if client is None:
            raise InvalidOperationError(f"Клиент {client_id} не найден в банке")

        accounts = Table(
            name="accounts",
            title="Счета",
            columns=("счёт", "тип", "валюта", "баланс", "статус"),
            rows=tuple(
                (
                    _short_id(account.id),
                    ACCOUNT_LABELS.get(type(account), type(account).__name__),
                    account.currency,
                    account.balance,
                    account.status,
                )
                for account in self._bank.search_accounts(client_id=client_id)
            ),
        )

        history = Table(
            name="history",
            title="История операций",
            columns=("дата", "направление", "тип", "сумма", "валюта", "статус"),
            rows=tuple(
                (
                    tx.processed_at,
                    self._history.direction(tx, client_id),
                    tx.transaction_type,
                    tx.amount,
                    tx.currency,
                    tx.status,
                )
                for tx in self._history.for_client(client_id)
            ),
        )

        profile = self._audit.client_risk_profile(client_id)
        risk = Table(
            name="risk",
            title="Риск-профиль",
            columns=("показатель", "значение"),
            rows=(
                ("операций", profile.operations),
                ("выполнено", profile.completed),
                ("ошибок", profile.failed),
                ("подозрительных", profile.suspicious),
                ("заблокировано", profile.blocked),
                ("максимальный риск", profile.max_risk),
            ),
        )

        return Report(
            kind=ReportKind.CLIENT,
            title=f"{ReportKind.CLIENT.value}: {client.name}",
            tables=(accounts, history, risk),
        )

    # ---------- по банку ----------

    def bank_report(self) -> Report:
        currency = self._bank_report.currency

        balance_rows = list(self._bank_report.total_balance().items())
        balance_rows.append(
            (
                f"итого в {currency.value}",
                self._bank_report.total_balance_converted(),
            )
        )
        balance = Table(
            name="balance",
            title="Общий баланс",
            columns=("валюта", "сумма"),
            rows=tuple(balance_rows),
        )

        top = Table(
            name="top_clients",
            title=f"Топ-{self._top} клиентов (в {currency.value})",
            columns=("место", "клиент", "сумма", "счетов"),
            rows=tuple(
                (place, row.client.name, row.total, row.accounts)
                for place, row in enumerate(
                    self._bank_report.top_clients(self._top), start=1
                )
            ),
        )

        stats = self._bank_report.transaction_stats(self._history)
        summary = Table(
            name="transactions",
            title="Транзакции",
            columns=("показатель", "значение"),
            rows=(
                ("всего", stats.total),
                ("успешных, %", stats.success_rate),
                (f"оборот, {currency.value}", stats.completed_amount),
            ),
        )
        by_status = Table(
            name="by_status",
            title="По статусам",
            columns=("статус", "количество"),
            rows=tuple(
                (TransactionStatus[name], count)
                for name, count in stats.by_status.most_common()
            ),
        )
        by_type = Table(
            name="by_type",
            title="По типам",
            columns=("тип", "количество"),
            rows=tuple(
                (TransactionType[name], count)
                for name, count in stats.by_type.most_common()
            ),
        )

        return Report(
            kind=ReportKind.BANK,
            title=f"{ReportKind.BANK.value}: {self._bank.name}",
            tables=(balance, top, summary, by_status, by_type),
        )

    # ---------- по рискам ----------

    def risk_report(self) -> Report:
        names = {
            client_id: client.name
            for client_id, client in self._bank.clients.items()
        }

        suspicious = Table(
            name="suspicious",
            title="Подозрительные операции",
            columns=("время", "уровень", "клиент", "транзакция", "причина"),
            rows=tuple(
                (
                    entry.timestamp,
                    entry.level,
                    names.get(entry.client_id, "—"),
                    _short_id(entry.transaction_id)
                    if entry.transaction_id
                    else "—",
                    entry.message,
                )
                for entry in self._audit.suspicious_operations()
            ),
        )

        errors = Table(
            name="errors",
            title="Ошибки",
            columns=("ошибка", "количество"),
            rows=tuple(self._audit.error_statistics().most_common()),
        )

        profiles = [
            self._audit.client_risk_profile(client_id) for client_id in names
        ]
        risky = sorted(
            (p for p in profiles if p.suspicious or p.blocked),
            key=lambda p: (-p.max_risk, -p.blocked, names[p.client_id]),
        )
        clients = Table(
            name="risky_clients",
            title="Клиенты с риском",
            columns=("клиент", "предупреждений", "заблокировано", "макс. риск"),
            rows=tuple(
                (names[p.client_id], p.suspicious, p.blocked, p.max_risk)
                for p in risky
            ),
        )

        return Report(
            kind=ReportKind.RISK,
            title=f"{ReportKind.RISK.value}: {self._bank.name}",
            tables=(suspicious, errors, clients),
        )
