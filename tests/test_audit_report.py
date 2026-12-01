# tests/test_audit_report.py
"""Отчёты по журналу: подозрительные операции, профиль клиента, ошибки."""

from collections import Counter
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from audit import AuditLog, AuditReport
from enums.enums import AuditEvent, AuditLevel, RiskLevel
from exceptions.exceptions import InvalidOperationError

T0 = datetime(2025, 6, 15, 12, 0)
HOUR = timedelta(hours=1)

CLIENT_A = uuid4()
CLIENT_B = uuid4()


def fill(log: AuditLog) -> None:
    """Типичный день.

    Клиент A: обычная операция, крупная (пропущена с WARNING),
              крупная на нового получателя (заблокирована).
    Клиент B: две нехватки денег, замороженный счёт, одна успешная.
    """
    tx = [uuid4() for _ in range(7)]

    def at(hours):
        return T0 + hours * HOUR

    # --- клиент A ---
    log.info(
        AuditEvent.TRANSACTION_COMPLETED, "ok",
        client_id=CLIENT_A, transaction_id=tx[0], timestamp=at(0),
    )
    log.warning(
        AuditEvent.RISK_SUSPICIOUS, "крупная сумма",
        client_id=CLIENT_A, transaction_id=tx[1], timestamp=at(1),
        details={"risk_level": "MEDIUM", "rules": ["large_amount"]},
    )
    log.info(
        AuditEvent.TRANSACTION_COMPLETED, "ok",
        client_id=CLIENT_A, transaction_id=tx[1], timestamp=at(1),
    )
    log.critical(
        AuditEvent.RISK_BLOCKED, "заблокировано",
        client_id=CLIENT_A, transaction_id=tx[2], timestamp=at(2),
        details={
            "risk_level": "HIGH",
            "rules": ["large_amount", "new_recipient"],
        },
    )

    # --- клиент B ---
    for number, error in [
        (3, "InsufficientFundsError"),
        (4, "InsufficientFundsError"),
        (5, "AccountFrozenError"),
    ]:
        log.error(
            AuditEvent.TRANSACTION_FAILED, error,
            client_id=CLIENT_B, transaction_id=tx[number],
            timestamp=at(number), details={"error": error},
        )
    log.info(
        AuditEvent.TRANSACTION_COMPLETED, "ok",
        client_id=CLIENT_B, transaction_id=tx[6], timestamp=at(6),
    )


@pytest.fixture
def report():
    log = AuditLog()
    fill(log)
    return AuditReport(log)


# ---------- подозрительные операции ----------

def test_suspicious_operations(report):
    found = report.suspicious_operations()

    assert [e.event for e in found] == [
        AuditEvent.RISK_SUSPICIOUS,
        AuditEvent.RISK_BLOCKED,
    ]


def test_suspicious_operations_by_time(report):
    found = report.suspicious_operations(since=T0 + 2 * HOUR)

    assert [e.level for e in found] == [AuditLevel.CRITICAL]


# ---------- профиль клиента ----------

def test_risky_client_profile(report):
    profile = report.client_risk_profile(CLIENT_A)

    assert profile.operations == 3  # tx0, tx1, tx2 (у tx1 — две записи)
    assert profile.completed == 2
    assert profile.failed == 0
    assert profile.suspicious == 1
    assert profile.blocked == 1
    assert profile.max_risk == RiskLevel.HIGH
    assert profile.rules == Counter({"large_amount": 2, "new_recipient": 1})


def test_careful_client_profile(report):
    profile = report.client_risk_profile(CLIENT_B)

    assert profile.operations == 4
    assert profile.failed == 3
    assert profile.max_risk == RiskLevel.LOW
    assert profile.rules == Counter()


def test_unknown_client_profile_is_empty(report):
    profile = report.client_risk_profile(uuid4())

    assert profile.operations == 0
    assert profile.max_risk == RiskLevel.LOW


def test_profile_needs_uuid(report):
    with pytest.raises(InvalidOperationError):
        report.client_risk_profile("не uuid")


# ---------- статистика ошибок ----------

def test_error_statistics(report):
    stats = report.error_statistics()

    assert stats == Counter({
        "InsufficientFundsError": 2,
        "AccountFrozenError": 1,
        "SuspiciousActivityError": 1,  # заблокированная — тоже «ошибка»
    })
    assert stats.most_common(1) == [("InsufficientFundsError", 2)]


def test_error_statistics_by_time(report):
    stats = report.error_statistics(until=T0 + 3 * HOUR)

    assert stats == Counter({
        "SuspiciousActivityError": 1,
        "InsufficientFundsError": 1,
    })


def test_level_summary(report):
    assert report.level_summary() == Counter({
        "INFO": 3, "WARNING": 1, "CRITICAL": 1, "ERROR": 3,
    })


# ---------- журнал из файла ----------

def test_report_same_for_file_log(tmp_path):
    """В файле события — обычные строки, но отчёт тот же."""
    path = tmp_path / "audit.jsonl"
    memory_log = AuditLog(path)
    fill(memory_log)

    from_memory = AuditReport(memory_log)
    from_file = AuditReport(AuditLog(path))

    assert from_file.client_risk_profile(CLIENT_A) == (
        from_memory.client_risk_profile(CLIENT_A)
    )
    assert from_file.error_statistics() == from_memory.error_statistics()
    assert len(from_file.suspicious_operations()) == 2


def test_report_needs_audit_log():
    with pytest.raises(InvalidOperationError):
        AuditReport("не журнал")
