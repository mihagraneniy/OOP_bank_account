# reports/charts.py
"""Графики matplotlib: круговые, столбчатые, движение баланса.

Рисуем через Figure, без pyplot: никаких окон и глобального
состояния — работает и в CI, где нет экрана.

Данные берём из готовых отчётов (таблицы ReportBuilder), поэтому
функции рисования про банк ничего не знают: на входе {подпись: число}.
"""

from pathlib import Path

from matplotlib.figure import Figure

from reports.report import Table
from reports.report_builder import ReportBuilder
from transaction.transaction_history import BalancePoint
from validators import BaseValidator


def table_values(table: Table, label: str, value: str) -> dict[str, float]:
    """Две колонки таблицы → {подпись: число} для графика.

    В таблицах деньги лежат строками ("1500.50"), matplotlib нужны float.
    """
    return {str(row[label]): float(row[value]) for row in table.as_dicts()}


def pie_chart(title: str, data: dict[str, float]) -> Figure:
    """🥧 Круговая диаграмма: доли от целого."""
    figure = Figure(figsize=(6, 6))
    axes = figure.add_subplot()
    if data:
        axes.pie(
            list(data.values()),
            labels=list(data),
            autopct="%1.0f%%",  # подпись доли: «60%»
            startangle=90,  # первый сектор — сверху
        )
    else:
        axes.text(0.5, 0.5, "нет данных", ha="center", va="center")
        axes.axis("off")
    axes.set_title(title)
    return figure


def bar_chart(title: str, data: dict[str, float], *, ylabel: str = "") -> Figure:
    """📊 Столбчатая диаграмма: сравнение величин."""
    figure = Figure(figsize=(8, 5))
    axes = figure.add_subplot()
    axes.bar(list(data), list(data.values()))
    axes.set_title(title)
    axes.set_ylabel(ylabel)
    axes.tick_params(axis="x", labelrotation=20)  # длинные имена не налезают
    figure.tight_layout()
    return figure


def balance_chart(
    title: str, points: list[BalancePoint], *, currency: str = ""
) -> Figure:
    """📈 Движение баланса: старт и баланс после каждой операции."""
    figure = Figure(figsize=(8, 5))
    axes = figure.add_subplot()

    # Ось X — номер шага, а не время: в демо операции идут
    # за секунду, и по времени точки слиплись бы в одну.
    steps = list(range(len(points)))
    axes.plot(steps, [float(point.balance) for point in points], marker="o")
    axes.axhline(0, color="grey", linewidth=0.8)  # ноль: овердрафт виден сразу

    axes.set_xticks(steps)
    axes.set_xticklabels(
        [
            "старт" if point.transaction_id is None else str(step)
            for step, point in enumerate(points)
        ]
    )
    axes.set_title(title)
    axes.set_xlabel("операция")
    axes.set_ylabel(f"баланс, {currency}" if currency else "баланс")
    figure.tight_layout()
    return figure


def save_figure(figure: Figure, path: str | Path) -> Path:
    """Сохранить график в PNG (папки создаются сами)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=100)
    return path


def save_charts(
    builder: ReportBuilder,
    folder: str | Path,
    *,
    accounts=(),
) -> list[Path]:
    """Все графики банка в папку. accounts — счета для графика баланса."""
    BaseValidator.validate_type(builder, ReportBuilder, "builder")
    folder = Path(folder)

    bank = builder.bank_report()
    risk = builder.risk_report()
    top = bank.table("top_clients")

    charts = {
        "pie_statuses.png": pie_chart(
            "Транзакции по статусам",
            table_values(bank.table("by_status"), "статус", "количество"),
        ),
        "pie_types.png": pie_chart(
            "Транзакции по типам",
            table_values(bank.table("by_type"), "тип", "количество"),
        ),
        "bar_top_clients.png": bar_chart(
            top.title, table_values(top, "клиент", "сумма"), ylabel="сумма"
        ),
        "bar_errors.png": bar_chart(
            "Ошибки по видам",
            table_values(risk.table("errors"), "ошибка", "количество"),
            ylabel="количество",
        ),
    }
    # Номер по порядку, а не хвост ID: у двух счетов последние
    # символы ID могут совпасть, и один график затёр бы другой.
    for number, account in enumerate(accounts, start=1):
        currency = account.currency.value
        charts[f"line_balance_{number}_{currency}.png"] = balance_chart(
            f"Баланс: {account.owner.name}, {currency}",
            builder.history.balance_series(account.id),
            currency=currency,
        )

    return [save_figure(figure, folder / name) for name, figure in charts.items()]
