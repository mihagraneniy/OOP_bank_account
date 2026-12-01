# audit/audit_entry.py
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from enums.enums import AuditLevel
from validators import BaseValidator


#Утилитка для помощи выбора 
def _uuid_or_none(value: str | None) -> UUID | None:
    """'6f1c…' → UUID, None → None."""
    return UUID(value) if value is not None else None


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

    
    def to_dict(self) -> dict:
        """Словарь из простых типов — готов для json.dumps."""
        return {
            "id": str(self.id),
            "timestamp": self.timestamp.isoformat(),
            "level": self.level.name,
            "event": self.event,
            "message": self.message,
            "client_id": str(self.client_id) if self.client_id else None,
            "account_id": str(self.account_id) if self.account_id else None,
            "transaction_id": (
                str(self.transaction_id) if self.transaction_id else None
            ),
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AuditEntry":
        """Обратное превращение: словарь из файла → AuditEntry."""
        return cls(
            id=UUID(data["id"]),
            timestamp=datetime.fromisoformat(data["timestamp"]),
            level=AuditLevel[data["level"]],
            event=data["event"],
            message=data["message"],
            client_id=_uuid_or_none(data.get("client_id")),
            account_id=_uuid_or_none(data.get("account_id")),
            transaction_id=_uuid_or_none(data.get("transaction_id")),
            details=data.get("details", {}),
        )