# transaction/currency_converter.py

from decimal import Decimal, ROUND_HALF_UP

from enums.enums import Currency
from exceptions.exceptions import InvalidOperationError
from validators import BaseValidator


class CurrencyConverter:
    BASE_CURRENCY = Currency.USD
    _QUANT = Decimal("0.01")

    def __init__(self) -> None:
        # Курсы указаны как стоимость 1 USD в соответствующей валюте.
        self._exchange_rates: dict[Currency, Decimal] = {
            Currency.USD: Decimal("1"),
            Currency.RUB: Decimal("82.2732"),
            Currency.EUR: Decimal("0.9144"),
            Currency.CNY: Decimal("6.7080"),
            Currency.KZT: Decimal("458.13"),
        }

    def _get_rate(self, currency: Currency) -> Decimal:
        BaseValidator.validate_type(
            currency,
            Currency,
            "Валюта"
        )

        try:
            return self._exchange_rates[currency]
        except KeyError as exc:
            raise InvalidOperationError(
                f"Курс для валюты {currency!r} не задан"
            ) from exc

    def convert(
        self,
        amount: Decimal,
        source_currency: Currency,
        target_currency: Currency,
    ) -> Decimal:
        # Проверяем сумму.
        BaseValidator.validate_amount(
            amount,
            "Сумма конвертации",
            strict=True
        )

        # Получаем курсы валют. _get_rate заодно проверяет тип валюты,
        # поэтому вызываем его до сравнения валют.
        source_rate = self._get_rate(source_currency)
        target_rate = self._get_rate(target_currency)

        if source_currency == target_currency:
            return amount

        # Конвертируем сумму.
        result = amount * (target_rate / source_rate)

        # Округляем результат.
        return result.quantize(
            self._QUANT,
            rounding=ROUND_HALF_UP
        )

    def get_supported_currencies(self) -> tuple[Currency, ...]:
        return tuple(self._exchange_rates)
