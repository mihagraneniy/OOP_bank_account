# security/security_manager.py
"""SecurityManager — «охранник» операций.

Спрашивает RiskAnalyzer и решает, что делать:
    LOW    — пропустить молча;
    MEDIUM — пропустить, записать WARNING в журнал;
    HIGH   — записать CRITICAL и остановить: SuspiciousActivityError.
Пропущенную операцию запоминает в правилах (частота, получатели).
"""

from datetime import datetime

from audit.audit_log import AuditLog
from enums.enums import AuditEvent, AuditLevel, RiskLevel
from exceptions.exceptions import SuspiciousActivityError
from risk.risk_analyzer import RiskAnalyzer
from risk.risk_result import RiskResult
from transaction.transaction import Transaction
from validators import BaseValidator


class SecurityManager:
    """Оценивает операцию, пишет решение в журнал, блокирует HIGH."""

    def __init__(self, analyzer: RiskAnalyzer, audit_log: AuditLog) -> None:
        BaseValidator.validate_type(analyzer, RiskAnalyzer, "analyzer")
        BaseValidator.validate_type(audit_log, AuditLog, "audit_log")
        self._analyzer = analyzer
        self._audit_log = audit_log

    @property
    def audit_log(self) -> AuditLog:
        return self._audit_log

    def check(
        self,
        transaction: Transaction,
        now: datetime | None = None,
    ) -> RiskResult:
        """Оценить операцию; при HIGH — SuspiciousActivityError."""
        if now is None:
            now = datetime.now()

        result = self._analyzer.analyze(transaction, now)
        reasons = "; ".join(result.reasons)

        if result.level == RiskLevel.HIGH:
            self._write(
                AuditLevel.CRITICAL,
                AuditEvent.RISK_BLOCKED,
                f"Операция заблокирована: {reasons}",
                transaction,
                result,
                now,
            )
            raise SuspiciousActivityError(f"Операция заблокирована: {reasons}")

        if result.level == RiskLevel.MEDIUM:
            self._write(
                AuditLevel.WARNING,
                AuditEvent.RISK_SUSPICIOUS,
                f"Подозрительная операция: {reasons}",
                transaction,
                result,
                now,
            )

        # Сюда доходят только пропущенные операции:
        # заблокированную не запоминаем, иначе повтор прошёл бы легче.
        self._analyzer.remember(transaction, now)
        return result

    def _write(
        self,
        level: AuditLevel,
        event: AuditEvent,
        message: str,
        transaction: Transaction,
        result: RiskResult,
        now: datetime,
    ) -> None:
        self._audit_log.log_transaction(
            level,
            event,
            message,
            transaction,
            details={
                "risk_level": result.level.name,
                "score": result.score,
                "rules": result.rules,
            },
            timestamp=now,
        )
