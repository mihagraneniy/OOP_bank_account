# tests/test_risk_analyzer.py
"""RiskAnalyzer: сумма баллов → уровень риска."""

from datetime import datetime
from decimal import Decimal

import pytest

from enums.enums import RiskLevel, TransactionType
from exceptions.exceptions import InvalidOperationError
from risk import RiskAnalyzer, RiskRule
from security.security_config import SecurityConfig
from transaction.currency_converter import CurrencyConverter
from transaction.transaction import Transaction

NOON = datetime(2025, 6, 15, 12, 0)
NIGHT = datetime(2025, 6, 15, 2, 0)


class FixedRule(RiskRule):
    """Подставное правило: срабатывает (или нет) всегда одинаково."""

    name = "fixed"

    def __init__(self, points: int = 1, fires: bool = True) -> None:
        super().__init__(points)
        self.fires = fires
        self.remembered: list[Transaction] = []

    def check(self, transaction, now):
        return self._hit(f"сработало на {self.points}") if self.fires else None

    def remember(self, transaction, now):
        self.remembered.append(transaction)


def withdrawal(account, amount="100"):
    return Transaction(
        transaction_type=TransactionType.WITHDRAWAL,
        amount=Decimal(amount),
        currency=account.currency,
        sender=account,
    )


def transfer(sender, receiver, amount="100"):
    return Transaction(
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        amount=Decimal(amount),
        currency=sender.currency,
        sender=sender,
        receiver=receiver,
    )


@pytest.fixture
def tx(accounts):
    rub, _, _ = accounts
    return withdrawal(rub)


# ---------- уровни ----------

@pytest.mark.parametrize(
    "score, level",
    [
        (0, RiskLevel.LOW),
        (1, RiskLevel.MEDIUM),
        (2, RiskLevel.MEDIUM),
        (3, RiskLevel.HIGH),
        (5, RiskLevel.HIGH),
    ],
)
def test_level_for(score, level):
    analyzer = RiskAnalyzer([FixedRule()])

    assert analyzer.level_for(score) == level


def test_custom_thresholds():
    analyzer = RiskAnalyzer([FixedRule()], medium_score=2, high_score=4)

    assert analyzer.level_for(1) == RiskLevel.LOW
    assert analyzer.level_for(3) == RiskLevel.MEDIUM
    assert analyzer.level_for(4) == RiskLevel.HIGH


# ---------- analyze ----------

def test_nothing_fired_is_low(tx):
    analyzer = RiskAnalyzer([FixedRule(fires=False)])

    result = analyzer.analyze(tx, NOON)

    assert result.level == RiskLevel.LOW
    assert result.score == 0
    assert result.hits == ()


def test_points_are_summed(tx):
    analyzer = RiskAnalyzer([FixedRule(2), FixedRule(fires=False), FixedRule(1)])

    result = analyzer.analyze(tx, NOON)

    assert result.score == 3
    assert result.level == RiskLevel.HIGH
    assert result.reasons == ["сработало на 2", "сработало на 1"]   # порядок правил


def test_analyze_does_not_remember(tx):
    rule = FixedRule()

    RiskAnalyzer([rule]).analyze(tx, NOON)

    assert rule.remembered == []


def test_remember_reaches_every_rule(tx):
    first, second = FixedRule(), FixedRule(fires=False)

    RiskAnalyzer([first, second]).remember(tx, NOON)

    assert first.remembered == [tx]
    assert second.remembered == [tx]    # даже не сработавшее — запоминает


# ---------- ошибки ----------

@pytest.mark.parametrize("rules", [[], [object()], "не список"])
def test_bad_rules(rules):
    with pytest.raises(InvalidOperationError):
        RiskAnalyzer(rules)


def test_high_must_be_above_medium():
    with pytest.raises(InvalidOperationError):
        RiskAnalyzer([FixedRule()], medium_score=3, high_score=3)


def test_analyze_needs_transaction():
    with pytest.raises(InvalidOperationError):
        RiskAnalyzer([FixedRule()]).analyze("не транзакция", NOON)


# ---------- настоящие правила вместе ----------

@pytest.fixture
def analyzer():
    return RiskAnalyzer.default(SecurityConfig(), CurrencyConverter())


def test_small_withdrawal_at_noon_is_low(analyzer, accounts):
    rub, _, _ = accounts

    assert analyzer.analyze(withdrawal(rub), NOON).level == RiskLevel.LOW


def test_large_withdrawal_is_medium(analyzer, accounts):
    rub, _, _ = accounts

    result = analyzer.analyze(withdrawal(rub, "150000"), NOON)

    assert result.level == RiskLevel.MEDIUM
    assert result.rules == ["large_amount"]


def test_large_transfer_to_new_recipient_is_high(analyzer, accounts):
    rub, rub2, _ = accounts

    result = analyzer.analyze(transfer(rub, rub2, "150000"), NOON)

    assert result.level == RiskLevel.HIGH
    assert result.score == 3
    assert set(result.rules) == {"large_amount", "new_recipient"}


def test_known_recipient_lowers_risk(analyzer, accounts):
    rub, rub2, _ = accounts
    analyzer.remember(transfer(rub, rub2), NOON)

    result = analyzer.analyze(transfer(rub, rub2, "150000"), NOON)

    assert result.level == RiskLevel.MEDIUM      # только крупная сумма


def test_night_transfer_to_new_recipient_is_medium(analyzer, accounts):
    rub, rub2, _ = accounts

    result = analyzer.analyze(transfer(rub, rub2), NIGHT)

    assert result.score == 2
    assert result.level == RiskLevel.MEDIUM