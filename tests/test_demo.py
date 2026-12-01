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


def run_demo(capsys, moment, output_dir):
    with clock(moment):
        code = main(output_dir)
    return code, capsys.readouterr().out


def test_demo_daytime(capsys, tmp_path):
    code, out = run_demo(capsys, NOON, tmp_path)

    assert code == 0
    assert "Клиентов: 7, счетов: 12" in out
    assert out.count("📥") == 37  # все в очереди
    assert out.count("✅") == 32  # выполнены
    assert out.count("❌") == 3  # ошибки
    assert out.count("🚫") == 2  # заблокированы охранником
    for text in ["История", "Подозрительные операции", "Топ-3", "Общий баланс"]:
        assert text in out, text

    # Экспорт: 3 отчёта × (JSON + текст), CSV-таблицы, PNG-графики.
    for name in ["client", "bank", "risk"]:
        assert (tmp_path / f"{name}.json").exists(), name
        assert (tmp_path / f"{name}.txt").exists(), name
    assert len(list((tmp_path / "csv").glob("*.csv"))) == 11  # 3 + 5 + 3 таблицы
    charts = list((tmp_path / "charts").glob("*.png"))
    assert len(charts) == 6  # 4 банка + 2 графика баланса Ивана


def test_demo_at_night(capsys, tmp_path):
    code, out = run_demo(capsys, NIGHT, tmp_path)

    assert code == 0
    assert "OperationTimeError" in out
    assert "Топ-3" not in out
    assert list(tmp_path.iterdir()) == []  # ночью ничего не сохраняем
