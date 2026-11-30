# tests/test_processor_config.py
"""Тесты для ProcessorConfig."""

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from exceptions.exceptions import InvalidOperationError
from transaction.processor_config import ProcessorConfig


def test_default_config():
    config = ProcessorConfig()

    assert config.max_attempts == 3
    assert config.external_transfer_fee_rate == Decimal("0.02")


def test_config_is_frozen():
    config = ProcessorConfig()

    with pytest.raises(FrozenInstanceError):
        config.max_attempts = 5


# ---------- max_attempts ----------

@pytest.mark.parametrize("value", [1, 3, 100])
def test_max_attempts_accepts_positive_int(value):
    assert ProcessorConfig(max_attempts=value).max_attempts == value


@pytest.mark.parametrize("value", [0, -5, "3", 3.0, True, None])
def test_max_attempts_rejects_invalid(value):
    with pytest.raises(InvalidOperationError):
        ProcessorConfig(max_attempts=value)


# ---------- external_transfer_fee_rate ----------

@pytest.mark.parametrize(
    "value",
    [Decimal("0"), Decimal("0.02"), Decimal("1")]
)
def test_fee_rate_accepts_valid(value):
    config = ProcessorConfig(external_transfer_fee_rate=value)

    assert config.external_transfer_fee_rate == value


@pytest.mark.parametrize(
    "value",
    [
        Decimal("-0.01"),
        Decimal("1.01"),
        Decimal("7"),
        Decimal("NaN"),
        Decimal("Infinity"),
        0.02,
        "0.02",
        None,
    ]
)
def test_fee_rate_rejects_invalid(value):
    with pytest.raises(InvalidOperationError):
        ProcessorConfig(external_transfer_fee_rate=value)
