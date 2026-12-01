# audit/audit_entry.py
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from enums.enums import AuditLevel
from validators import BaseValidator


@dataclass(frozen=True)
class AuditEntry:
    """Одна запись журнала аудита.
    Неизменяемая = новое событие — новая запись.
    """

    level: AuditLevel
    event: str        # код события
    message: str      # текст 
    client_id: UUID | None = None
    account_id: UUID | None = None
    transaction_id: UUID | None = None
    details: dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        BaseValidator.validate_type(self.level, AuditLevel, "level")
        BaseValidator.validate_non_empty_str(self.event, "event")
        BaseValidator.validate_non_empty_str(self.message, "message")

        for field_name in ("client_id", "account_id", "transaction_id"):
            value = getattr(self, field_name)
            if value is not None:
                BaseValidator.validate_uuid(value, field_name)
