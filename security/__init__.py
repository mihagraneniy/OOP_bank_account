# security/__init__.py
"""Безопасность банка: настройки, ночной запрет, подозрительные действия.

Здесь экспортируется только «лёгкое» — то, что не тянет за собой
bank/ и transaction/. Модуль security_manager сюда НЕ добавлять:
он зависит от risk → transaction → bank → security, и импорт
через этот __init__ замкнул бы круг (circular import).
Его импортируют напрямую: from security.security_manager import ...

operation_time_guard тоже НЕ экспортируем: функция называется так же,
как модуль security/operation_time_guard.py. Строка
`from .operation_time_guard import operation_time_guard` заменила бы
атрибут пакета security.operation_time_guard (модуль) на функцию,
и patch("security.operation_time_guard.datetime") в тестах
искал бы datetime у функции. Импорт: from security.operation_time_guard import ...
"""

from .security_config import SecurityConfig
from .suspicious_action import SuspiciousAction

__all__ = ["SecurityConfig", "SuspiciousAction"]
