# transaction/processor_config.py
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ProcessorConfig:
    max_attempts: int = 3
    external_transfer_fee_rate: Decimal = Decimal("0.02")
    default_fee: Decimal = Decimal("0.00")