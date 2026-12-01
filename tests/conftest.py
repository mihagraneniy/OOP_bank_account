# tests/conftest.py
import pytest
from datetime import date, timedelta
from uuid import uuid4
from bank.bank import Bank
from client.client import Client
from enums.enums import ClientStatus

from datetime import date, datetime, timedelta
from unittest.mock import patch

from enums.enums import AccountType, ClientStatus, Currency


def _born_years_ago(years: int) -> date:
    today = date.today()
    try:
        return today.replace(year=today.year - years)
    except ValueError:  # 29 февраля
        return today.replace(year=today.year - years, day=28)


@pytest.fixture
def make_client():
    """
    Фабрика валидных Client с разумными дефолтами.
    Использование:
        client = make_client()
        client = make_client(name="Пётр", birth_date=...)
    """
    def _factory(**overrides) -> Client:
        defaults = dict(
            status=ClientStatus.ACTIVE,
            name="Иван Иванов",
            birth_date=_born_years_ago(30),   # валидный возраст ≥ 18
            phone="+79990001122",
            email="ivan@example.com",
            pin_code ="1234",
            accounts=[],
        )
        defaults.update(overrides)
        return Client(**defaults)
    return _factory


@pytest.fixture
def client(make_client):
    """Готовый экземпляр — для тестов, где клиент нужен как есть."""
    return make_client()

@pytest.fixture
def bank():
    return Bank("Тестовый банк")

@pytest.fixture
def registered_client(bank, client):
    bank.add_client(client)
    return client

@pytest.fixture
def accounts(bank, registered_client):
    """Три счёта одного клиента: RUB, ещё RUB и USD.
    Открываем «днём» — ночью банк не работает."""
    noon = datetime(2025, 6, 15, 12, 0)
    with patch(
        "security.operation_time_guard.datetime",
        **{"now.return_value": noon},
    ):
        rub = bank.open_account(registered_client, AccountType.DEBET, Currency.RUB)
        rub2 = bank.open_account(registered_client, AccountType.DEBET, Currency.RUB)
        usd = bank.open_account(registered_client, AccountType.DEBET, Currency.USD)
    return rub, rub2, usd