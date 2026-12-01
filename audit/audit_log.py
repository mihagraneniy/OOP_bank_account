# audit/audit_log.py
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from audit.audit_entry import AuditEntry
from audit.audit_filter import AuditFilter
from enums.enums import AuditLevel
from exceptions.exceptions import InvalidOperationError
from validators import BaseValidator


class AuditLog:
    """Журнал аудита: хранит записи и ищет по ним."""

    def __init__(self, path: str | Path | None = None) -> None:
        """path=None — журнал только в памяти.
        path задан — записи дописываются в файл, старые читаются при создании.
        """
        self._entries: list[AuditEntry] = []
        self._path = Path(path) if path is not None else None

        if self._path is not None and self._path.exists():
            self._load()

    # ---------- запись ----------

    def log(
        self,
        level: AuditLevel,
        event: str,
        message: str,
        *,
        client_id: UUID | None = None,
        account_id: UUID | None = None,
        transaction_id: UUID | None = None,
        details: dict | None = None,
        timestamp: datetime | None = None,
    ) -> AuditEntry:
        """Создаёт запись, кладёт в журнал и возвращает её.

        timestamp=None — «сейчас» (в момент вызова log).
        """
        entry = AuditEntry(
            level=level,
            event=event,
            message=message,
            client_id=client_id,
            account_id=account_id,
            transaction_id=transaction_id,
            details=dict(details) if details else {},
            timestamp=timestamp if timestamp is not None else datetime.now(),
        )
        self._entries.append(entry)
        if self._path is not None:
            self._append_to_file(entry)
        return entry

    def info(self, event: str, message: str, **kwargs) -> AuditEntry:
        return self.log(AuditLevel.INFO, event, message, **kwargs)

    def warning(self, event: str, message: str, **kwargs) -> AuditEntry:
        return self.log(AuditLevel.WARNING, event, message, **kwargs)

    def error(self, event: str, message: str, **kwargs) -> AuditEntry:
        return self.log(AuditLevel.ERROR, event, message, **kwargs)

    def critical(self, event: str, message: str, **kwargs) -> AuditEntry:
        return self.log(AuditLevel.CRITICAL, event, message, **kwargs)

    def log_transaction(
        self,
        level: AuditLevel,
        event: str,
        message: str,
        transaction,
        *,
        details: dict | None = None,
        timestamp: datetime | None = None,
    ) -> AuditEntry:
        """Запись о транзакции: клиент, счёт, ID, сумма — берутся из неё.

        transaction без аннотации типа: audit не должен зависеть от
        пакета transaction («утиная типизация» — нужны только атрибуты).
        """
        account = transaction.sender or transaction.receiver
        base = {
            "type": transaction.transaction_type.name,
            "amount": str(transaction.amount),
            "currency": transaction.currency.value,
        }
        return self.log(
            level,
            event,
            message,
            client_id=account.owner.id if account is not None else None,
            account_id=account.id if account is not None else None,
            transaction_id=transaction.id,
            details={**base, **(details or {})},
            timestamp=timestamp,
        )

    # ---------- чтение ----------

    @property
    def entries(self) -> list[AuditEntry]:
        """Копия списка: снаружи журнал не испортить."""
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def filter(
        self,
        criteria: AuditFilter | None = None,
        **conditions,
    ) -> list[AuditEntry]:
        """Записи под условия.

        Готовый фильтр:     log.filter(AuditFilter(min_level=AuditLevel.ERROR))
        Условия по имени:   log.filter(min_level=AuditLevel.ERROR)
        """
        if criteria is None:
            criteria = AuditFilter(**conditions)
        else:
            BaseValidator.validate_type(criteria, AuditFilter, "criteria")
            if conditions:
                raise InvalidOperationError(
                    "Передайте либо AuditFilter, либо условия по имени"
                )
        return [entry for entry in self._entries if criteria.matches(entry)]

    # ---------- файл ----------

    def _append_to_file(self, entry: AuditEntry) -> None:
        line = json.dumps(entry.to_dict(), ensure_ascii=False, default=str)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")

    def _load(self) -> None:
        with self._path.open(encoding="utf-8") as file:
            for number, line in enumerate(file, start=1):
                line = line.strip()
                if not line:
                    continue          # пустые строки пропускаем
                try:
                    data = json.loads(line)
                    entry = AuditEntry.from_dict(data)
                except (json.JSONDecodeError, KeyError, ValueError) as error:
                    raise InvalidOperationError(
                        f"Журнал {self._path} повреждён в строке {number}: {error}"
                    ) from error
                self._entries.append(entry)
