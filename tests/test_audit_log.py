# tests/test_audit_log.py
"""AuditLog в памяти: запись и фильтрация."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from audit import AuditFilter, AuditLog
from enums.enums import AuditLevel
from exceptions.exceptions import InvalidOperationError

T0 = datetime(2025, 6, 15, 12, 0)
HOUR = timedelta(hours=1)

CLIENT_A = uuid4()
CLIENT_B = uuid4()
ACCOUNT = uuid4()
TX = uuid4()


@pytest.fixture
def log():
    """4 записи, по одной на каждый уровень, с шагом в час."""
    log = AuditLog()
    log.info("login", "Вход", client_id=CLIENT_A, timestamp=T0)
    log.warning(
        "risk.medium", "Крупная сумма",
        client_id=CLIENT_A, account_id=ACCOUNT, timestamp=T0 + HOUR,
    )
    log.error(
        "tx.failed", "Недостаточно средств",
        client_id=CLIENT_B, transaction_id=TX, timestamp=T0 + 2 * HOUR,
    )
    log.critical(
        "risk.blocked", "Операция заблокирована",
        client_id=CLIENT_B, timestamp=T0 + 3 * HOUR,
    )
    return log


def events(entries):
    """Только коды событий — так проверки короче."""
    return [entry.event for entry in entries]


# ---------- запись ----------

def test_log_returns_and_stores_entry():
    log = AuditLog()

    entry = log.log(AuditLevel.INFO, "login", "Вход")

    assert len(log) == 1
    assert log.entries == [entry]


def test_shortcuts_set_levels(log):
    assert [e.level for e in log.entries] == [
        AuditLevel.INFO,
        AuditLevel.WARNING,
        AuditLevel.ERROR,
        AuditLevel.CRITICAL,
    ]


def test_timestamp_defaults_to_now():
    log = AuditLog()
    before = datetime.now()

    entry = log.info("login", "Вход")

    assert before <= entry.timestamp <= datetime.now()


def test_details_copied():
    details = {"amount": "100"}
    entry = AuditLog().info("x", "y", details=details)

    details["amount"] = "999"

    assert entry.details == {"amount": "100"}


def test_entries_is_copy(log):
    log.entries.clear()

    assert len(log) == 4


def test_invalid_entry_not_stored():
    log = AuditLog()

    with pytest.raises(InvalidOperationError):
        log.info("", "пустой event")

    assert len(log) == 0


# ---------- фильтр: по одному условию ----------

def test_filter_without_conditions_returns_all(log):
    assert len(log.filter()) == 4


def test_filter_by_exact_level(log):
    assert events(log.filter(level=AuditLevel.ERROR)) == ["tx.failed"]


def test_filter_by_min_level(log):
    assert events(log.filter(min_level=AuditLevel.WARNING)) == [
        "risk.medium", "tx.failed", "risk.blocked",
    ]


def test_filter_by_event(log):
    assert len(log.filter(event="login")) == 1


def test_filter_by_client(log):
    assert events(log.filter(client_id=CLIENT_B)) == ["tx.failed", "risk.blocked"]


def test_filter_by_account_and_transaction(log):
    assert events(log.filter(account_id=ACCOUNT)) == ["risk.medium"]
    assert events(log.filter(transaction_id=TX)) == ["tx.failed"]


def test_filter_by_time_inclusive(log):
    """Границы включительно: записи ровно в T0+1h и T0+2h попадают."""
    found = log.filter(since=T0 + HOUR, until=T0 + 2 * HOUR)

    assert events(found) == ["risk.medium", "tx.failed"]


# ---------- фильтр: комбинации ----------

def test_filter_conditions_combined_with_and(log):
    found = log.filter(client_id=CLIENT_A, min_level=AuditLevel.WARNING)

    assert events(found) == ["risk.medium"]


def test_filter_nothing_found(log):
    assert log.filter(client_id=uuid4()) == []


def test_filter_with_filter_object(log):
    suspicious = AuditFilter(min_level=AuditLevel.WARNING)

    assert len(log.filter(suspicious)) == 3


# ---------- фильтр: ошибки ----------

def test_filter_object_and_conditions_together_forbidden(log):
    with pytest.raises(InvalidOperationError):
        log.filter(AuditFilter(), client_id=CLIENT_A)


def test_filter_positional_level_forbidden(log):
    """Уровень вместо AuditFilter — ошибка, а не тихий пустой результат."""
    with pytest.raises(InvalidOperationError):
        log.filter(AuditLevel.ERROR)


def test_filter_level_must_be_audit_level(log):
    with pytest.raises(InvalidOperationError):
        log.filter(min_level="ERROR")


def test_filter_unknown_condition(log):
    with pytest.raises(TypeError):
        log.filter(clent_id=CLIENT_A)          # опечатка в имени