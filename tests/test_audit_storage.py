# tests/test_audit_storage.py
"""AuditLog с файлом: запись в JSON Lines и чтение обратно."""

import json
from decimal import Decimal
from uuid import uuid4

import pytest

from audit import AuditEntry, AuditLog
from enums.enums import AuditLevel
from exceptions.exceptions import InvalidOperationError

CLIENT = uuid4()


@pytest.fixture
def path(tmp_path):
    """tmp_path — пустая временная папка pytest, своя у каждого теста."""
    return tmp_path / "audit.jsonl"


# ---------- to_dict / from_dict ----------

def test_entry_round_trip():
    entry = AuditEntry(
        level=AuditLevel.WARNING,
        event="risk.medium",
        message="Крупная сумма",
        client_id=CLIENT,
        details={"rule": "large_amount"},
    )

    assert AuditEntry.from_dict(entry.to_dict()) == entry


def test_to_dict_uses_simple_types():
    data = AuditEntry(
        level=AuditLevel.ERROR, event="e", message="m", client_id=CLIENT
    ).to_dict()

    assert data["level"] == "ERROR"
    assert data["client_id"] == str(CLIENT)
    assert data["account_id"] is None
    json.dumps(data)                            # не падает — значит, всё сериализуемо


# ---------- файл ----------

def test_each_entry_is_one_line(path):
    log = AuditLog(path)
    log.info("login", "Вход", client_id=CLIENT)
    log.warning("risk.medium", "Крупная сумма", client_id=CLIENT)

    lines = path.read_text(encoding="utf-8").splitlines()

    assert len(lines) == 2
    assert json.loads(lines[1])["level"] == "WARNING"
    assert "Крупная сумма" in lines[1]          # не \u-коды


def test_reload_restores_entries(path):
    log = AuditLog(path)
    log.info("login", "Вход", client_id=CLIENT)
    log.error("tx.failed", "Ошибка", details={"code": "X"})

    reloaded = AuditLog(path)                   # «перезапуск программы»

    assert reloaded.entries == log.entries
    assert reloaded.filter(client_id=CLIENT)[0].event == "login"


def test_new_entries_appended_after_reload(path):
    AuditLog(path).info("first", "1")
    log = AuditLog(path)
    log.info("second", "2")

    assert [e.event for e in AuditLog(path).entries] == ["first", "second"]


def test_decimal_in_details_saved_as_string(path):
    AuditLog(path).warning(
        "risk", "Сумма", details={"amount": Decimal("1000.50")}
    )

    entry = AuditLog(path).entries[0]

    assert entry.details["amount"] == "1000.50"


def test_memory_log_creates_no_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                 # если бы писал «куда-то рядом» — увидели бы
    log = AuditLog()
    log.info("x", "y")

    assert list(tmp_path.iterdir()) == []


def test_corrupted_file(path):
    path.write_text("{это не json\n", encoding="utf-8")

    with pytest.raises(InvalidOperationError, match="строке 1"):
        AuditLog(path)


def test_empty_lines_ignored(path):
    AuditLog(path).info("x", "y")
    with path.open("a", encoding="utf-8") as file:
        file.write("\n\n")

    assert len(AuditLog(path)) == 1