# enums/enums.py
from enum import Enum, IntEnum


# Статус счёта: определяет, можно ли проводить операции по счёту
class AccountStatus(Enum):
    ACTIVE = "Активный"     # счёт работает, операции разрешены
    FROZEN = "Заморожен"    # счёт временно заблокирован, операции запрещены
    CLOSED = "Закрыт"       # счёт закрыт навсегда, операции запрещены


# Валюта счёта и транзакции
class Currency(Enum):
    RUB = "RUB"   # российский рубль
    USD = "USD"   # доллар США (базовая валюта конвертера)
    EUR = "EUR"   # евро
    KZT = "KZT"   # казахстанский тенге
    CNY = "CNY"   # китайский юань


# Типы активов для инвестиционного счёта
class AssetType(Enum):
    STOCKS = "stocks"   # акции
    BONDS = "bonds"     # облигации
    ETF = "etf"         # биржевые фонды


# Статус клиента банка
class ClientStatus(Enum):
    ACTIVE = "Активен"            # клиент может пользоваться банком
    BLOCKED = "Заблокирован"      # заблокирован (например, после неудачных входов)
    DELETED = "Удален"            # клиент удалён из банка


# Тип счёта: от него зависит, какой класс счёта создаёт банк
class AccountType(Enum):
    DEBET = "Дебетовый"                # обычный счёт (BankAccount), в минус нельзя
    SAVING = "Накопительный"           # SavingsAccount: минимальный остаток и проценты
    PREMIUM = "Премиум"                # PremiumAccount: овердрафт, лимит снятия, комиссия
    INVESTMENT = "Инвестиционный"      # InvestmentAccount: вложения в активы


# Типы подозрительных действий, которые фиксирует банк
class SuspiciousEventType(Enum):
    FAILED_LOGIN = "Неудачная попытка входа"                    # неверный PIN
    CLIENT_BLOCKED = "Клиент заблокирован после серии неудачных входов"
    OPERATION_ON_FROZEN = "Попытка операции по замороженному счёту"
    OPERATION_ON_CLOSED = "Попытка операции по закрытому счёту"
    NIGHT_OPERATION = "Операция в ночное время"                 # с 00:00 до 05:00
    RAPID_ACCOUNT_OPENING = "Открытие нескольких счетов за короткое время"
    SUSPICIOUS_FREQUENCY = "Подозрительно высокая частота операций"


# Тип транзакции: по нему процессор выбирает обработчик
class TransactionType(Enum):
    DEPOSIT = "пополнение"                     # деньги приходят на счёт receiver
    WITHDRAWAL = "снятие"                      # деньги уходят со счёта sender
    INTERNAL_TRANSFER = "перевод внутри банка"  # оба счёта в одном банке, без комиссии
    EXTERNAL_TRANSFER = "внешний перевод"      # счета в разных банках, с комиссией


# Статус транзакции (жизненный цикл)
class TransactionStatus(Enum):
    PENDING = "ожидает обработки"   # создана, ждёт очереди
    PROCESSING = "обрабатывается"   # процессор выполняет её прямо сейчас
    COMPLETED = "выполнена"         # успешно завершена (конечный статус)
    FAILED = "ошибка"               # завершена с ошибкой, причина в reason (конечный)
    CANCELLED = "отменена"          # отменена до выполнения (конечный статус)
    SCHEDULED = "отложена"          # ждёт времени scheduled_at


# Приоритет транзакции в очереди: HIGH обрабатывается первой
class TransactionPriority(Enum):
    LOW = "low"         # низкий — в последнюю очередь
    NORMAL = "normal"   # обычный (по умолчанию)
    HIGH = "high"       # высокий — в первую очередь


class AuditLevel(IntEnum):
    """Уровень записи аудита: чем больше число, тем важнее."""
    INFO = 1
    WARNING = 2
    ERROR = 3
    CRITICAL = 4


class RiskLevel(IntEnum):
    """Уровень риска операции."""
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class AuditEvent(str, Enum):
    """Коды событий журнала аудита.

    Наследник str: каждый член — одновременно строка. Поэтому его можно
    положить в AuditEntry.event (там проверка на str), записать в JSON
    и сравнить со строкой, прочитанной из файла:
        AuditEvent.RISK_BLOCKED == "risk.blocked"  → True
    StrEnum появился только в Python 3.11, а CI проверяет и 3.10.
    """
    TRANSACTION_QUEUED = "transaction.queued"
    TRANSACTION_POSTPONED = "transaction.postponed"
    TRANSACTION_CANCELLED = "transaction.cancelled"
    TRANSACTION_COMPLETED = "transaction.completed"
    TRANSACTION_FAILED = "transaction.failed"
    RISK_SUSPICIOUS = "risk.suspicious"
    RISK_BLOCKED = "risk.blocked"


class HistoryDirection(Enum):
    """Направление операции для конкретного клиента."""
    INCOMING = "Зачисление"
    OUTGOING = "Списание"
    INTERNAL = "Между своими счетами"


class ReportKind(Enum):
    """Вид отчёта."""
    CLIENT = "Отчёт по клиенту"
    BANK = "Отчёт по банку"
    RISK = "Отчёт по рискам"
