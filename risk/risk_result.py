# risk/risk_result.py
from dataclasses import dataclass


@dataclass(frozen=True)
class RiskHit:
    """Сработавшее правило: какое, сколько баллов, почему."""

    rule: str
    points: int
    reason: str