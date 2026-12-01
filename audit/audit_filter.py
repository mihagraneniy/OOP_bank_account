# audit/audit_filter.py
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from audit.audit_entry import AuditEntry
from enums.enums import AuditLevel
from validators import BaseValidator


@dataclass(frozen=True)
class AuditFilter:
    """Условия поиска в журнале. None — «не фильтровать по полю».

    level     — ровно этот уровень;
    min_level — этот уровень и важнее;
    since / until — границы по времени, включительно.
    """

    level: AuditLevel | None = None
    min_level: AuditLevel | None = None
    event: str | None = None
    client_id: UUID | None = None
    account_id: UUID | None = None
    transaction_id: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None

    def __post_init__(self) -> None:
        for name in ("level", "min_level"):
            value = getattr(self, name)
            if value is not None:
                BaseValidator.validate_type(value, AuditLevel, name)

    def matches(self, entry: AuditEntry) -> bool:
        """Подходит ли запись под ВСЕ условия."""
        if self.level is not None and entry.level != self.level:
            return False
        if self.min_level is not None and entry.level < self.min_level:
            return False
        if self.event is not None and entry.event != self.event:
            return False
        if self.client_id is not None and entry.client_id != self.client_id:
            return False
        if self.account_id is not None and entry.account_id != self.account_id:
            return False
        if (
            self.transaction_id is not None
            and entry.transaction_id != self.transaction_id
        ):
            return False
        if self.since is not None and entry.timestamp < self.since:
            return False
        if self.until is not None and entry.timestamp > self.until:
            return False
        return True
