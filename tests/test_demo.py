# tests/test_demo.py
"""Демо днём проходит все разделы, ночью — показывает, что банк закрыт."""

from contextlib import ExitStack, contextmanager
from datetime import datetime
from unittest.mock import patch

from demo import main

NOON = datetime(2025, 6, 15, 12, 0)
NIGHT = datetime(2025, 6, 15, 2, 0)

# Все модули, которые сами спрашивают «который час».
CLOCK_MODULES = [
    "demo",
    "security.operation_time_guard",
    "security.security_manager",
    "transaction.transaction_processor",
    "transaction.transaction_queue",
    "transaction.transaction",
]


@contextmanager
def clock(moment):
    """Подменяет «сейчас» сразу во всех модулях из CLOCK_MODULES."""
    with ExitStack() as stack:
        for module in CLOCK_MODULES:
            stack.enter_context(
                patch(f"{module}.datetime", **{"now.return_value": moment})
            )
        yield


def run_demo(capsys, moment):
    with clock(moment):
        code = main()
    return code, capsys.readouterr().out


def test_demo_daytime(capsys):
    code, out = run_demo(capsys, NOON)

    assert code == 0
    assert "Клиентов: 7, счетов: 12" in out
    assert out.count("📥") == 37  # все в очереди
    assert out.count("✅") == 32  # выполнены
    assert out.count("❌") == 3  # ошибки
    assert out.count("🚫") == 2  # заблокированы охранником
    for text in ["История", "Подозрительные операции", "Топ-3", "Общий баланс"]:
        assert text in out, text


def test_demo_at_night(capsys):
    code, out = run_demo(capsys, NIGHT)

    assert code == 0
    assert "OperationTimeError" in out
    assert "Топ-3" not in out
