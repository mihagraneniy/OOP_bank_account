# tests/test_currency_converter.py
"""Тесты для CurrencyConverter.

Курсы в конвертере — стоимость 1 USD в валюте:
USD 1, RUB 82.2732, EUR 0.9144, CNY 6.7080, KZT 458.13.
Формула: amount * (курс_целевой / курс_исходной), округление до 0.01
по ROUND_HALF_UP.
"""

from decimal import Decimal

import pytest

from enums.enums import Currency
from exceptions.exceptions import InvalidOperationError
from transaction.currency_converter import CurrencyConverter


@pytest.fixture
def converter():
    return CurrencyConverter()


# ---------- 1. Настройки конвертера ----------

def test_base_currency_is_usd(converter):
    assert converter.BASE_CURRENCY == Currency.USD


def test_supported_currencies_cover_all_enum_values(converter):
    supported = converter.get_supported_currencies()

    assert isinstance(supported, tuple)
    assert set(supported) == set(Currency)


def test_rates_are_independent_between_instances():
    """Курсы создаются в __init__, а не общие на класс."""
    first = CurrencyConverter()
    second = CurrencyConverter()

    del first._exchange_rates[Currency.KZT]

    assert Currency.KZT in second.get_supported_currencies()


# ---------- 2. Конвертация ----------

@pytest.mark.parametrize(
    ("amount", "source", "target", "expected"),
    [
        # Из базовой валюты: просто умножение на курс.
        (Decimal("100"), Currency.USD, Currency.RUB, Decimal("8227.32")),
        (Decimal("100"), Currency.USD, Currency.EUR, Decimal("91.44")),
        # В базовую валюту: деление на курс (109.3613...).
        (Decimal("100"), Currency.EUR, Currency.USD, Decimal("109.36")),
        # Кросс-курс через USD: 82.2732 / 6.7080 = 12.26493...
        (Decimal("100"), Currency.CNY, Currency.RUB, Decimal("1226.49")),
        # 458.13 / 82.2732 = 5.568398...
        (Decimal("1000"), Currency.RUB, Currency.KZT, Decimal("5568.40")),
    ],
)
def test_convert_between_currencies(converter, amount, source, target, expected):
    assert converter.convert(amount, source, target) == expected


def test_convert_result_has_two_decimal_places(converter):
    result = converter.convert(Decimal("100"), Currency.EUR, Currency.USD)

    assert isinstance(result, Decimal)
    assert result.as_tuple().exponent == -2


def test_convert_rounds_half_up(converter):
    """0.5 * 458.13 = 229.065 ровно — половина округляется вверх.

    При банковском округлении (ROUND_HALF_EVEN) было бы 229.06.
    """
    result = converter.convert(Decimal("0.5"), Currency.USD, Currency.KZT)

    assert result == Decimal("229.07")


def test_convert_round_trip_returns_original_amount(converter):
    rub = converter.convert(Decimal("100"), Currency.USD, Currency.RUB)
    usd = converter.convert(rub, Currency.RUB, Currency.USD)

    assert usd == Decimal("100.00")


@pytest.mark.parametrize("currency", list(Currency))
def test_convert_same_currency_returns_amount_unchanged(converter, currency):
    amount = Decimal("123.45")

    assert converter.convert(amount, currency, currency) == amount


# ---------- 3. Проверка суммы ----------

@pytest.mark.parametrize(
    "amount",
    [
        Decimal("0"),
        Decimal("-100"),
        Decimal("NaN"),
        Decimal("Infinity"),
        100,
        100.0,
        "100",
        None,
    ],
)
def test_convert_rejects_invalid_amount(converter, amount):
    with pytest.raises(InvalidOperationError):
        converter.convert(amount, Currency.USD, Currency.RUB)


def test_convert_rejects_invalid_amount_even_for_same_currency(converter):
    """Сумма проверяется до сравнения валют."""
    with pytest.raises(InvalidOperationError):
        converter.convert(Decimal("-1"), Currency.RUB, Currency.RUB)


# ---------- 4. Проверка валют ----------

@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("USD", Currency.RUB),
        (Currency.USD, "RUB"),
        (None, Currency.RUB),
    ],
)
def test_convert_rejects_non_currency(converter, source, target):
    with pytest.raises(InvalidOperationError):
        converter.convert(Decimal("100"), source, target)


def test_convert_rejects_same_non_currency(converter):
    """Тип валюты проверяется и тогда, когда валюты совпадают."""
    with pytest.raises(InvalidOperationError):
        converter.convert(Decimal("100"), "RUB", "RUB")


def test_convert_raises_when_rate_missing(converter):
    del converter._exchange_rates[Currency.KZT]

    with pytest.raises(InvalidOperationError, match="Курс"):
        converter.convert(Decimal("100"), Currency.USD, Currency.KZT)
