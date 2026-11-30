# transaction/processor_config.py
from dataclasses import dataclass
from decimal import Decimal
from exceptions.exceptions import InvalidOperationError
from validators.base import BaseValidator

@dataclass(frozen=True)
class ProcessorConfig:
    max_attempts: int = 3
    external_transfer_fee_rate: Decimal = Decimal("0.02")

    def __post_init__(self):
        if not isinstance(self.max_attempts, int) and self.max_attempts < 0:
            raise InvalidOperationError(f'Число попыток ProcessorConfig должно быть целым положительным числом!')
        
        BaseValidator.validate_decimal(self.external_transfer_fee_rate)
       