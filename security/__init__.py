# security/__init__.py
"""Безопасность банка: настройки, ночной запрет, подозрительные действия.

Здесь экспортируется только «лёгкое» — то, что не тянет за собой
bank/ и transaction/. Модуль security_manager сюда НЕ добавлять:
он зависит от risk → transaction → bank → security, и импорт
через этот __init__ замкнул бы круг (circular import).
Его импортируют напрямую: from security.security_manager import ...
"""

from .operation_time_guard import operation_time_guard
from .security_config import SecurityConfig
from .suspicious_action import SuspiciousAction

__all__ = ["SecurityConfig", "SuspiciousAction", "operation_time_guard"]
