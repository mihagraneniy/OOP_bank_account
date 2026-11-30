# decorators/operation_time_guard.py
import functools
from datetime import datetime

from exceptions.exceptions import OperationTimeError


def operation_time_guard(config_attr: str, operation_name: str | None = None):
    """Блокирует команду в запрещённое время.

    config_attr    — имя атрибута с SecurityConfig у объекта.
    operation_name — понятное название операции для сообщения;
                     если не задано, берётся имя метода.
    """
    def decorator(method):
        name = operation_name or method.__name__

        @functools.wraps(method)
        def wrapper(self, *args, **kwargs):
            config = getattr(self, config_attr)
            now = datetime.now()
            if config.is_night_time(now):
                raise OperationTimeError(
                    f"Операция '{name}' недоступна в ночное время "
                    f"({config.night_start_hour:02d}:00-"
                    f"{config.night_end_hour:02d}:00), "
                    f"сейчас {now.strftime('%H:%M')}"
                )

            return method(self, *args, **kwargs)

        return wrapper

    return decorator