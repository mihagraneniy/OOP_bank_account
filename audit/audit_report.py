# audit/audit_report.py
"""Отчёты по журналу аудита.

Отчёт только ЧИТАЕТ журнал — поэтому работает одинаково
и для журнала в памяти, и для загруженного из файла.

События сравниваем только через == (и `in` по кортежу): в памяти
event — AuditEvent.RISK_BLOCKED, из файла — строка "risk.blocked",
и равны они именно по ==.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from audit.audit_entry import AuditEntry
from audit.audit_log import AuditLog
from enums.enums import AuditEvent, RiskLevel
from validators import BaseValidator

RISK_EVENTS = (AuditEvent.RISK_SUSPICIOUS, AuditEvent.RISK_BLOCKED)


def _count(entries: list[AuditEntry], event: AuditEvent) -> int:
    """Сколько записей с этим событием (сравнение через ==)."""
    return sum(1 for entry in entries if entry.event == event)


@dataclass(frozen=True)
class ClientRiskProfile:
    """Риск-профиль клиента по журналу."""

    client_id: UUID
    operations: int  # разных транзакций клиента в журнале
    completed: int
    failed: int  # упали с ошибкой (нет денег, счёт заморожен...)
    suspicious: int  # пропущены с предупреждением (MEDIUM)
    blocked: int  # остановлены охранником (HIGH)
    max_risk: RiskLevel  # самый высокий уровень риска у клиента
    rules: Counter = field(default_factory=Counter)  # правило → сколько раз


class AuditReport:
    """Отчёты: подозрительные операции, профиль клиента, ошибки."""

    def __init__(self, log: AuditLog) -> None:
        BaseValidator.validate_type(log, AuditLog, "log")
        self._log = log

    def suspicious_operations(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[AuditEntry]:
        """Подозрительные (MEDIUM) и заблокированные (HIGH), по времени."""
        entries = self._log.filter(since=since, until=until)
        return [entry for entry in entries if entry.event in RISK_EVENTS]

    def client_risk_profile(self, client_id: UUID) -> ClientRiskProfile:
        BaseValidator.validate_uuid(client_id, "client_id")
        entries = self._log.filter(client_id=client_id)

        rules: Counter = Counter()
        max_risk = RiskLevel.LOW
        for entry in entries:
            if entry.event in RISK_EVENTS:
                rules.update(entry.details.get("rules", []))
                # В details уровень хранится именем ("HIGH") — переживает JSON.
                level = RiskLevel[entry.details["risk_level"]]
                max_risk = max(max_risk, level)

        # Одна транзакция может оставить две записи
        # («подозрительная» и «выполнена») — множество считает её один раз.
        transaction_ids = {
            entry.transaction_id
            for entry in entries
            if entry.transaction_id is not None
        }

        return ClientRiskProfile(
            client_id=client_id,
            operations=len(transaction_ids),
            completed=_count(entries, AuditEvent.TRANSACTION_COMPLETED),
            failed=_count(entries, AuditEvent.TRANSACTION_FAILED),
            suspicious=_count(entries, AuditEvent.RISK_SUSPICIOUS),
            blocked=_count(entries, AuditEvent.RISK_BLOCKED),
            max_risk=max_risk,
            rules=rules,
        )

    def error_statistics(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> Counter:
        """Сколько раз какая ошибка: Counter({"InsufficientFundsError": 3, ...}).

        Заблокированные охранником считаются как SuspiciousActivityError.
        Самые частые: report.error_statistics().most_common(3)
        """
        stats: Counter = Counter()
        for entry in self._log.filter(since=since, until=until):
            if entry.event == AuditEvent.TRANSACTION_FAILED:
                stats[entry.details.get("error", "UnknownError")] += 1
            elif entry.event == AuditEvent.RISK_BLOCKED:
                stats["SuspiciousActivityError"] += 1
        return stats

    def level_summary(self) -> Counter:
        """Сколько записей каждого уровня: Counter({"INFO": 10, "ERROR": 2})."""
        return Counter(entry.level.name for entry in self._log.entries)
