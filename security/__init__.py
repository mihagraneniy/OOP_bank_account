# security/__init__.py
"""Безопасность банка: настройки, ночной запрет, подозрительные действия."""

from .security_config import SecurityConfig
from .suspicious_action import SuspiciousAction

__all__ = ["SecurityConfig", "SuspiciousAction"]
