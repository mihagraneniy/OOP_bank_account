# tests/test_security_manager.py
"""SecurityManager: LOW — молча, MEDIUM — WARNING, HIGH — CRITICAL и стоп."""

from datetime import datetime
from unittest.mock import patch

import pytest

from audit import AuditLog
from enums.enums import AuditEvent, AuditLevel, RiskLevel, TransactionType
from exceptions.exceptions import InvalidOperationError, SuspiciousActivityError
from risk import RiskAnalyzer
from security.security_config import SecurityConfig
from security.security_manager import SecurityManager
from transaction.currency_converter import CurrencyConverter

T = TransactionType
NOON = datetime(2025, 6, 15, 12, 0)
NIGHT = datetime(2025, 6, 15, 2, 0)


@pytest.fixture
def log():
    return AuditLog()


@pytest.fixture
def manager(log):
    analyzer = RiskAnalyzer.default(SecurityConfig(), CurrencyConverter())
    return SecurityManager(analyzer, log)


def test_low_risk_passes_silently(manager, log, accounts, make_transaction):
    rub, _, _ = accounts

    result = manager.check(make_transaction(T.WITHDRAWAL, "100", sender=rub), NOON)

    assert result.level == RiskLevel.LOW
    assert len(log) == 0


def test_medium_risk_passes_with_warning(manager, log, accounts, make_transaction):
    rub, _, _ = accounts
    tx = make_transaction(T.WITHDRAWAL, "150000", sender=rub)

    result = manager.check(tx, NOON)

    assert result.level == RiskLevel.MEDIUM
    [entry] = log.entries  # ровно одна запись
    assert entry.level == AuditLevel.WARNING
    assert entry.event == AuditEvent.RISK_SUSPICIOUS
    assert entry.transaction_id == tx.id
    assert entry.client_id == rub.owner.id
    assert entry.account_id == rub.id
    assert entry.details["rules"] == ["large_amount"]
    assert entry.details["amount"] == "150000"
    assert entry.timestamp == NOON


def test_high_risk_is_blocked(manager, log, accounts, make_transaction):
    rub, rub2, _ = accounts
    tx = make_transaction(T.INTERNAL_TRANSFER, "150000", sender=rub, receiver=rub2)

    with pytest.raises(SuspiciousActivityError, match="Крупная сумма"):
        manager.check(tx, NOON)

    [entry] = log.entries
    assert entry.level == AuditLevel.CRITICAL
    assert entry.event == AuditEvent.RISK_BLOCKED
    assert entry.details["score"] == 3


def test_blocked_operation_not_remembered(manager, accounts, make_transaction):
    """Повтор заблокированного перевода не делает получателя «знакомым»."""
    rub, rub2, _ = accounts

    for _ in range(2):
        with pytest.raises(SuspiciousActivityError):
            manager.check(
                make_transaction(
                    T.INTERNAL_TRANSFER, "150000", sender=rub, receiver=rub2
                ),
                NOON,
            )


def test_allowed_operation_is_remembered(manager, accounts, make_transaction):
    rub, rub2, _ = accounts
    small = make_transaction(T.INTERNAL_TRANSFER, "100", sender=rub, receiver=rub2)
    big = make_transaction(T.INTERNAL_TRANSFER, "150000", sender=rub, receiver=rub2)

    manager.check(small, NOON)  # MEDIUM (новый получатель), пропущен
    result = manager.check(big, NOON)  # получатель уже знаком

    assert result.level == RiskLevel.MEDIUM


def test_now_defaults_to_current_time(manager, accounts, make_transaction):
    rub, _, _ = accounts
    tx = make_transaction(T.WITHDRAWAL, "100", sender=rub)

    with patch(
        "security.security_manager.datetime",
        **{"now.return_value": NIGHT},
    ):
        result = manager.check(tx)

    assert result.rules == ["night"]


def test_dependencies_validated(log):
    analyzer = RiskAnalyzer.default(SecurityConfig(), CurrencyConverter())

    with pytest.raises(InvalidOperationError):
        SecurityManager("не анализатор", log)
    with pytest.raises(InvalidOperationError):
        SecurityManager(analyzer, "не журнал")


def test_audit_event_is_a_string():
    """AuditEvent — наследник str: совпадает со строкой из файла журнала."""
    assert AuditEvent.RISK_BLOCKED == "risk.blocked"
    assert isinstance(AuditEvent.RISK_BLOCKED, str)
