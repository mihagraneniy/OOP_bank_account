# tests/test_audit_entry.py
from dataclasses import FrozenInstanceError
from datetime import datetime
from uuid import UUID, uuid4

import pytest

from audit import AuditEntry
from enums.enums import AuditLevel
from exceptions.exceptions import InvalidOperationError


def make_entry(**overrides):
    """Валидная запись; любое поле можно переопределить."""
    data = dict(
        level=AuditLevel.INFO,
        event="transaction_completed",
        message="Транзакция выполнена",
    )
    data.update(overrides)
    return AuditEntry(**data)


def test_entry_defaults():
    entry = make_entry()

    assert entry.client_id is None
    assert entry.details == {}
    assert isinstance(entry.timestamp, datetime)
    assert isinstance(entry.id, UUID)


def test_entries_do_not_share_details():
    """default_factory: у каждой записи свой словарь."""
    first, second = make_entry(), make_entry()

    assert first.details is not second.details


def test_entry_is_frozen():
    entry = make_entry()

    with pytest.raises(FrozenInstanceError):
        entry.level = AuditLevel.ERROR


def test_entry_keeps_ids():
    client_id = uuid4()

    entry = make_entry(client_id=client_id)

    assert entry.client_id == client_id


@pytest.mark.parametrize(
    "overrides",
    [
        {"level": 1},                   # число, а не AuditLevel
        {"level": "INFO"},
        {"event": ""},
        {"event": "   "},
        {"message": ""},
        {"client_id": "не-uuid"},
        {"transaction_id": 123},
    ],
)
def test_invalid_entry_raises(overrides):
    with pytest.raises(InvalidOperationError):
        make_entry(**overrides)