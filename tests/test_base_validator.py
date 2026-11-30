# tests/test_base_validator.py
"""Тесты для BaseValidator: проверки Decimal и int."""

from decimal import Decimal

import pytest

from exceptions.exceptions import InvalidOperationError
from validators.base import BaseValidator


# ---------- 1. validate_decimal / validate_finite ----------

@pytest.mark.parametrize("value", [1, 1.5, "1", None])
def test_validate_decimal_rejects_non_decimal(value):
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_decimal(value)


@pytest.mark.parametrize(
    "value",
    [Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), Decimal("-Infinity")]
)
def test_validate_finite_rejects_special_values(value):
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_finite(value)


# ---------- 2. validate_amount ----------

@pytest.mark.parametrize("value", [Decimal("0"), Decimal("0.01"), Decimal("100")])
def test_validate_amount_non_strict_accepts_zero_and_positive(value):
    BaseValidator.validate_amount(value)


@pytest.mark.parametrize("value", [Decimal("0"), Decimal("-1")])
def test_validate_amount_strict_rejects_non_positive(value):
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_amount(value, strict=True)


def test_validate_amount_rejects_negative():
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_amount(Decimal("-0.01"))


# ---------- 3. validate_decimal_range ----------

@pytest.mark.parametrize(
    "value",
    [Decimal("0"), Decimal("0.5"), Decimal("1")]
)
def test_validate_decimal_range_accepts_bounds_inclusive(value):
    BaseValidator.validate_decimal_range(
        value, min_value=Decimal("0"), max_value=Decimal("1")
    )


@pytest.mark.parametrize(
    "value",
    [Decimal("-0.01"), Decimal("1.01"), Decimal("NaN"), Decimal("Infinity")]
)
def test_validate_decimal_range_rejects_out_of_range(value):
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_decimal_range(
            value, min_value=Decimal("0"), max_value=Decimal("1")
        )


def test_validate_decimal_range_without_bounds_checks_only_type():
    BaseValidator.validate_decimal_range(Decimal("-1000000"))

    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_decimal_range(0.5)


# ---------- 4. validate_int ----------

@pytest.mark.parametrize("value", [0, 1, -5, 10_000])
def test_validate_int_accepts_int(value):
    BaseValidator.validate_int(value)


@pytest.mark.parametrize(
    "value",
    [True, False, 1.0, "1", None, Decimal("1")]
)
def test_validate_int_rejects_non_int(value):
    """bool — подкласс int, но числом попыток быть не может."""
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_int(value)


@pytest.mark.parametrize("value", [1, 5, 10])
def test_validate_int_accepts_bounds_inclusive(value):
    BaseValidator.validate_int(value, min_value=1, max_value=10)


@pytest.mark.parametrize("value", [0, -1, 11])
def test_validate_int_rejects_out_of_range(value):
    with pytest.raises(InvalidOperationError):
        BaseValidator.validate_int(value, min_value=1, max_value=10)


def test_validate_int_error_contains_field_name():
    with pytest.raises(InvalidOperationError, match="Число попыток"):
        BaseValidator.validate_int(0, "Число попыток", min_value=1)
