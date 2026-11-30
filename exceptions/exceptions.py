# exceptions/exceptions.py
"""Исключения проекта.

BaseError
├── BankAccountError       — ошибки счёта
│   ├── AccountFrozenError
│   ├── AccountClosedError
│   ├── InvalidOperationError
│   ├── InsufficientFundsError
│   └── AccountNotFoundError
├── BankError              — ошибки банка
│   ├── ClientNotFoundError
│   ├── AuthenticationError
│   ├── ClientBlockedError
│   ├── SuspiciousActivityError
│   └── OperationTimeError
└── TransactionError       — ошибки транзакций
    ├── TransactionStatusError
    └── TemporaryTransactionError
"""


class BaseError(Exception):
    """Базовый класс для всех ошибок проекта.

    Хранит код ошибки (имя класса) и сообщение.
    str(ошибка) выглядит так: "code: <Класс>, message: <текст>".
    """

    def __init__(self, message):
        super().__init__(message)
        self.code = self.__class__.__name__

    def __str__(self):
        return f"code: {self.code}, message: {self.args[0]}"


# ---------------------------------------------------------------------
# Ошибки счёта
# ---------------------------------------------------------------------

class BankAccountError(BaseError):
    """Базовый класс для ошибок банковского счёта."""


class AccountFrozenError(BankAccountError):
    """Операция по замороженному счёту запрещена."""


class AccountClosedError(BankAccountError):
    """Операция по закрытому счёту запрещена."""


class InvalidOperationError(BankAccountError):
    """Некорректная операция или неверные данные.

    Например: неверный тип или значение, отрицательная сумма,
    счёт не принадлежит банку, неизвестный тип транзакции.
    """


class InsufficientFundsError(BankAccountError):
    """Недостаточно средств на счёте для списания."""


class AccountNotFoundError(BankAccountError):
    """Счёт с указанным ID не найден в банке."""


# ---------------------------------------------------------------------
# Ошибки банка
# ---------------------------------------------------------------------

class BankError(BaseError):
    """Базовый класс для ошибок операций банка."""


class ClientNotFoundError(BankError):
    """Клиент с указанным ID не найден в банке."""


class AuthenticationError(BankError):
    """Неверные данные для входа (например, неправильный PIN-код)."""


class ClientBlockedError(BankError):
    """Клиент заблокирован, операции для него запрещены."""


class SuspiciousActivityError(BankError):
    """Обнаружена подозрительная активность, операция остановлена."""


class OperationTimeError(BankError):
    """Операция запрещена в текущее время (ночной запрет)."""


# ---------------------------------------------------------------------
# Ошибки транзакций
# ---------------------------------------------------------------------

class TransactionError(BaseError):
    """Базовый класс для ошибок транзакций и их обработки."""


class TransactionStatusError(TransactionError):
    """Недопустимый переход между статусами транзакции.

    Например: повторная отмена или обработка выполненной транзакции.
    """


class TemporaryTransactionError(TransactionError):
    """Временная ошибка: процессор повторит обработку транзакции."""
