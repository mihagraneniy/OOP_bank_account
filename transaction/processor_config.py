# transaction/processor_config.py
from dataclasses import dataclass
from decimal import Decimal

from validators.base import BaseValidator


@dataclass(frozen=True)
class ProcessorConfig:
    max_attempts: int = 3
    external_transfer_fee_rate: Decimal = Decimal("0.02")

    def __post_init__(self) -> None:
        # Хотя бы одна попытка обработки транзакции.
        BaseValidator.validate_int(
            self.max_attempts,
            "Число попыток обработки",
            min_value=1
        )

        # Ставка комиссии — доля от суммы: от 0 (0%) до 1 (100%).
        BaseValidator.validate_decimal_range(
            self.external_transfer_fee_rate,
            "Ставка комиссии внешнего перевода",
            min_value=Decimal("0"),
            max_value=Decimal("1")
        )
