# bank_account/abstract_account.py
from abc import ABC, abstractmethod
from decimal import Decimal
from uuid import UUID, uuid4
from typing import Dict
from security.security_config import SecurityConfig

from enums.enums import AccountStatus
from validators import BaseValidator


class AbstractAccount(ABC):

    def __init__(
        self,
        owner,
        account_id: UUID | None = None,
        security_config: SecurityConfig | None = None
    ) -> None:
        if account_id is not None:
            BaseValidator.validate_uuid(account_id, "ID счёта")

        self._id = account_id if account_id is not None else uuid4()
        self._balance = Decimal("0")
        self._status = AccountStatus.ACTIVE
        self.owner = owner
        # Если конфиг не передали, используем настройки по умолчанию.
        self._security_config = (
            security_config if security_config is not None
            else SecurityConfig()
        )

    @property
    def id(self) -> UUID:
        return self._id

    @property
    def balance(self) -> Decimal:
        return self._balance

    @property
    def status(self) -> AccountStatus:
        return self._status

    @abstractmethod
    def deposit(self, amount: Decimal) -> None:
        """Пополнение счёта."""

    @abstractmethod
    def withdraw(self, amount: Decimal) -> None:
        """Снятие средств со счёта."""

    @abstractmethod
    def get_account_info(self) -> Dict:
        """Получение информации о счёте."""
