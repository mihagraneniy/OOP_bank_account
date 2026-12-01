# risk/risk_result.py
from dataclasses import dataclass

from enums.enums import RiskLevel


@dataclass(frozen=True)
class RiskHit:
    """Сработавшее правило: какое, сколько баллов, почему."""

    rule: str
    points: int
    reason: str

@dataclass(frozen=True)
class RiskResult:
    """Итог оценки операции: уровень, сумма баллов, сработавшие правила."""

    level: RiskLevel
    score: int
    hits: tuple[RiskHit, ...] = ()

    @property
    def reasons(self) -> list[str]:
        """Причины — для сообщений и журнала."""
        return [hit.reason for hit in self.hits]

    @property
    def rules(self) -> list[str]:
        """Имена сработавших правил."""
        return [hit.rule for hit in self.hits]