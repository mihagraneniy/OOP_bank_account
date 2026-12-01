# security/__init__.py
"""Безопасность банка: настройки, ночной запрет, подозрительные действия.

НЕ экспортировать здесь security_manager (круговой импорт)
и operation_time_guard (затенит модуль, сломает patch в тестах).
"""

from .security_config import SecurityConfig
from .suspicious_action import SuspiciousAction

__all__ = ["SecurityConfig", "SuspiciousAction"]
