# tests/test_audit_levels.py
"""AuditLevel и RiskLevel — IntEnum: уровни можно сравнивать."""

from enums.enums import AuditLevel, RiskLevel


def test_audit_levels_ordered():
    assert AuditLevel.INFO < AuditLevel.WARNING < AuditLevel.ERROR
    assert AuditLevel.ERROR < AuditLevel.CRITICAL


def test_risk_levels_ordered():
    assert RiskLevel.LOW < RiskLevel.MEDIUM < RiskLevel.HIGH


def test_max_gives_most_important_level():
    levels = [AuditLevel.INFO, AuditLevel.CRITICAL, AuditLevel.WARNING]

    assert max(levels) == AuditLevel.CRITICAL
    assert max(RiskLevel.LOW, RiskLevel.HIGH) == RiskLevel.HIGH


def test_level_by_name():
    """По имени — так уровень будет читаться из файла журнала (шаг 4)."""
    assert AuditLevel["WARNING"] is AuditLevel.WARNING
    assert RiskLevel["HIGH"] is RiskLevel.HIGH
