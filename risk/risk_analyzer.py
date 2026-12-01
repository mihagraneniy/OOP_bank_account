# risk/risk_analyzer.py
from datetime import datetime

from enums.enums import RiskLevel
from exceptions.exceptions import InvalidOperationError
from risk.risk_result import RiskHit, RiskResult
from risk.risk_rules import (
    FrequencyRule,
    LargeAmountRule,
    NewRecipientRule,
    NightRule,
    RiskRule,
)
from security.security_config import SecurityConfig
from transaction.currency_converter import CurrencyConverter
from transaction.transaction import Transaction
from validators import BaseValidator


class RiskAnalyzer:
    """Прогоняет операцию через правила и выставляет уровень риска.

    Только оценивает — ничего не блокирует и не пишет в журнал.
    """

    def __init__(
        self,
        rules: list[RiskRule],
        *,
        medium_score: int = 1,
        high_score: int = 3,
    ) -> None:
        BaseValidator.validate_type(rules, list, "rules")
        if not rules:
            raise InvalidOperationError("Нужно хотя бы одно правило")
        for rule in rules:
            BaseValidator.validate_type(rule, RiskRule, "rule")

        BaseValidator.validate_int(medium_score, "medium_score", min_value=1)
        BaseValidator.validate_int(
            high_score, "high_score", min_value=medium_score + 1
        )

        self._rules = list(rules)
        self._medium_score = medium_score
        self._high_score = high_score

    @classmethod
    def default(
        cls,
        config: SecurityConfig,
        converter: CurrencyConverter,
    ) -> "RiskAnalyzer":
        """Стандартный набор из 4 правил дня 5."""
        return cls([
            LargeAmountRule(config, converter),
            FrequencyRule(config),
            NewRecipientRule(),
            NightRule(config),
        ])

    def analyze(self, transaction: Transaction, now: datetime) -> RiskResult:
        """Оценить операцию. Правила при этом ничего не запоминают."""
        BaseValidator.validate_type(transaction, Transaction, "transaction")
        BaseValidator.validate_datetime(now, "now")

        hits: list[RiskHit] = []
        for rule in self._rules:
            hit = rule.check(transaction, now)
            if hit is not None:
                hits.append(hit)

        score = sum(hit.points for hit in hits)
        return RiskResult(
            level=self.level_for(score),
            score=score,
            hits=tuple(hits),
        )

    def remember(self, transaction: Transaction, now: datetime) -> None:
        """Запомнить РАЗРЕШЁННУЮ операцию во всех правилах."""
        for rule in self._rules:
            rule.remember(transaction, now)

    def level_for(self, score: int) -> RiskLevel:
        """Баллы → уровень."""
        if score >= self._high_score:
            return RiskLevel.HIGH
        if score >= self._medium_score:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW
