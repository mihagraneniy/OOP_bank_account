# reports/export.py
"""Экспорт отчёта в файлы: JSON, CSV, текст.

JSON — один файл на отчёт (для программ).
CSV  — по файлу на таблицу (для Excel): UTF-8 с BOM и разделитель «;»,
       чтобы русский Excel открыл кириллицу и колонки без настроек.
Текст — to_text() в файл (для людей).
"""

import csv
import json
from pathlib import Path

from reports.report import Report
from validators import BaseValidator

CSV_ENCODING = "utf-8-sig"  # BOM: по нему Excel узнаёт UTF-8
CSV_DELIMITER = ";"  # в русском Excel запятая — десятичная


def export_to_json(report: Report, path: str | Path) -> Path:
    """Весь отчёт одним JSON-файлом. Возвращает путь к файлу."""
    BaseValidator.validate_type(report, Report, "report")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    text = json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
    path.write_text(text, encoding="utf-8")
    return path


def export_to_csv(report: Report, folder: str | Path) -> list[Path]:
    """По CSV-файлу на таблицу: <вид>_<таблица>.csv. Возвращает пути."""
    BaseValidator.validate_type(report, Report, "report")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    paths = []
    for table in report.tables:
        path = folder / f"{report.kind.name.lower()}_{table.name}.csv"
        # newline="" — переводы строк пишет сам csv; иначе на Windows
        # получится \r\r\n и пустые строки в Excel.
        with path.open("w", encoding=CSV_ENCODING, newline="") as file:
            writer = csv.DictWriter(
                file, fieldnames=table.columns, delimiter=CSV_DELIMITER
            )
            writer.writeheader()
            writer.writerows(table.as_dicts())
        paths.append(path)
    return paths


def export_to_text(report: Report, path: str | Path) -> Path:
    """Отчёт для чтения глазами — в текстовый файл."""
    BaseValidator.validate_type(report, Report, "report")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.to_text() + "\n", encoding="utf-8")
    return path
