# transaction/transaction_processor.py

from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from audit.audit_log import AuditLog
from bank.bank import Bank
from bank_account.bank_account import BankAccount
from enums.enums import AuditEvent, AuditLevel, TransactionStatus, TransactionType
from exceptions.exceptions import (
    BaseError,
    InvalidOperationError,
    SuspiciousActivityError,
    TemporaryTransactionError,
)
from security.security_config import SecurityConfig
from security.security_manager import SecurityManager
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction
from transaction.transaction_history import TransactionHistory
from transaction.transaction_queue import TransactionQueue
from validators import AccountValidator, BaseValidator


class TransactionProcessor:
    # Деньги округляем до копеек.
    _QUANT = Decimal("0.01")

    def __init__(
        self,
        config: ProcessorConfig,
        currency_converter: CurrencyConverter,
        *,
        security: SecurityManager | None = None,
        audit_log: AuditLog | None = None,
        history: TransactionHistory | None = None,
    ) -> None:
        """security  — охранник: блокирует операции с высоким риском;
        audit_log — журнал: выполненные (INFO) и упавшие (ERROR) операции;
        history   — история: каждая завершённая транзакция.
        Все необязательны: без них процессор работает как в дне 4.
        """
        self.config = config
        self.currency_converter = currency_converter
        self.security = security
        self.audit_log = audit_log
        self.history = history
        self._handlers = {
            TransactionType.DEPOSIT: self._process_deposit,
            TransactionType.WITHDRAWAL: self._process_withdrawal,
            TransactionType.INTERNAL_TRANSFER: self._process_internal_transfer,
            TransactionType.EXTERNAL_TRANSFER: self._process_external_transfer,
        }

    def process(
        self,
        transaction: Transaction,
        sender_bank: Bank | None = None,
        receiver_bank: Bank | None = None
    ) -> None:

        # Проверим статус
        if transaction.status in (
            TransactionStatus.COMPLETED,
            TransactionStatus.FAILED,
            TransactionStatus.CANCELLED,
            TransactionStatus.PROCESSING,
        ):
            raise InvalidOperationError(
                f"Нельзя обработать транзакцию со статусом {transaction.status}"
            )

        # Ищем нужный обработчик
        handler = self._handlers.get(transaction.transaction_type)
        if handler is None:
            raise InvalidOperationError(
                f'Неизвестный тип транзакции: {transaction.transaction_type}'
            )
        # Переводим в обработку
        transaction.mark_processing()
        self._run(transaction, handler, sender_bank, receiver_bank)

        # Сюда доходит каждая транзакция, которую начали обрабатывать:
        # она уже COMPLETED или FAILED.
        if self.history is not None:
            self.history.record(transaction)

    def _run(self, transaction, handler, sender_bank, receiver_bank) -> None:
        """Охранник + попытки обработчика. Итог — COMPLETED или FAILED."""
        # Охранник. Проверяем ПОСЛЕ mark_processing:
        # из PENDING в FAILED перейти нельзя, из PROCESSING — можно.
        if self.security is not None:
            try:
                self.security.check(transaction)
            except SuspiciousActivityError as exc:
                transaction.mark_failed(str(exc))  # CRITICAL уже записал охранник
                return

        for _ in range(self.config.max_attempts):
            transaction.increment_attempt()
            try:
                handler(transaction, sender_bank, receiver_bank)
            except TemporaryTransactionError as exc:
                # Временная ошибка: пробуем ещё раз, пока есть попытки.
                if transaction.attempt_count >= self.config.max_attempts:
                    transaction.mark_failed(str(exc))
                    self._audit_failed(transaction, exc)
                    return
            except BaseError as exc:
                # Бизнес-ошибка (нет денег, счёт заморожен, ночь...):
                # повтор не поможет — сразу фиксируем отказ.
                # Ловим именно BaseError, а не TransactionError: ошибки
                # счетов (BankAccountError) и банка (BankError) тоже
                # должны переводить транзакцию в FAILED.
                # Порядок except важен: TemporaryTransactionError тоже
                # наследник BaseError, поэтому он стоит выше.
                # str(exc) у ошибок проекта — "code: <Класс>, message: <текст>",
                # так что причина всегда непустая и видно тип ошибки.
                transaction.mark_failed(str(exc))
                self._audit_failed(transaction, exc)
                return
            else:
                transaction.mark_completed()
                self._audit(
                    AuditLevel.INFO,
                    AuditEvent.TRANSACTION_COMPLETED,
                    "Транзакция выполнена",
                    transaction,
                    fee=str(transaction.fee),
                )
                return

    # ------------------------------------------------------------------
    # Обработка всей очереди
    # ------------------------------------------------------------------

    def process_queue(
        self,
        queue: TransactionQueue,
        banks: list[Bank],
    ) -> dict:
        """Обрабатывает все готовые транзакции из очереди.

        banks — банки, среди которых ищем счета транзакций.
        Одна упавшая транзакция не останавливает остальные.

        Возвращает отчёт:
            completed — выполненные (в порядке обработки);
            failed    — завершённые с ошибкой (причина в reason);
            skipped   — те, что process не смог даже начать;
            postponed — отложенные до утра, потому что сейчас ночь;
            remaining — сколько осталось в очереди (отложенные).
        """
        report: dict = {
            "completed": [],
            "failed": [],
            "skipped": [],
            "postponed": [],
            "remaining": 0,
        }

        while True:
            transaction = queue.pop_next()
            if transaction is None:
                break

            sender_bank, receiver_bank = self._resolve_banks(transaction, banks)

            # Ночь? Проверяем ДО process, пока статус ещё не PROCESSING:
            # из PROCESSING в «ожидание» уже не вернуться.
            now = datetime.now()
            night_config = self._night_config(sender_bank, receiver_bank, now)
            if night_config is not None:
                until = self._next_morning(night_config, now)
                try:
                    transaction.reschedule(until)
                except BaseError:
                    report["skipped"].append(transaction)
                    continue
                # Возвращаем в очередь. Она SCHEDULED, поэтому
                # pop_next не отдаст её до утра — бесконечного цикла нет.
                # requeue, а не add: «поставлена в очередь» уже записано.
                queue.requeue(transaction)
                self._audit(
                    AuditLevel.INFO,
                    AuditEvent.TRANSACTION_POSTPONED,
                    f"Ночь: отложена до {until:%H:%M}",
                    transaction,
                    until=until.isoformat(),
                )
                report["postponed"].append(transaction)
                continue

            try:
                self.process(transaction, sender_bank, receiver_bank)
            except BaseError:
                # Ошибка ДО начала обработки: неверный статус,
                # время отложенной не пришло, неизвестный тип.
                report["skipped"].append(transaction)
                continue

            if transaction.status == TransactionStatus.COMPLETED:
                report["completed"].append(transaction)
            else:
                report["failed"].append(transaction)

        report["remaining"] = len(queue)
        return report

    def _resolve_banks(
        self,
        transaction: Transaction,
        banks: list[Bank],
    ) -> tuple[Bank | None, Bank | None]:
        """Находит банки отправителя и получателя.

        Внешний перевод — по ID банков, записанным в транзакции.
        Остальные — по тому, какому банку принадлежит счёт.
        Не нашли — None: обработчик сам выдаст понятную ошибку.
        """
        if transaction.transaction_type == TransactionType.EXTERNAL_TRANSFER:
            return (
                self._find_bank_by_id(banks, transaction.sender_bank),
                self._find_bank_by_id(banks, transaction.receiver_bank),
            )

        return (
            self._find_bank_by_account(banks, transaction.sender),
            self._find_bank_by_account(banks, transaction.receiver),
        )

    @staticmethod
    def _find_bank_by_id(
        banks: list[Bank],
        bank_id: UUID | None,
    ) -> Bank | None:
        for bank in banks:
            if bank.id == bank_id:
                return bank
        return None

    @staticmethod
    def _find_bank_by_account(
        banks: list[Bank],
        account: BankAccount | None,
    ) -> Bank | None:
        if account is None:
            return None
        for bank in banks:
            if bank.owns_account(account):
                return bank
        return None

    @staticmethod
    def _night_config(
        sender_bank: Bank | None,
        receiver_bank: Bank | None,
        now: datetime,
    ) -> SecurityConfig | None:
        """Если хоть у одного банка транзакции сейчас ночь —
        возвращает его настройки, иначе None."""
        for bank in (sender_bank, receiver_bank):
            if bank is not None and bank.security_config.is_night_time(now):
                return bank.security_config
        return None

    @staticmethod
    def _next_morning(config: SecurityConfig, now: datetime) -> datetime:
        """Ближайший момент, когда ночь закончится."""
        morning = now.replace(
            hour=config.night_end_hour, minute=0, second=0, microsecond=0
        )
        # Ночь перешла через полночь (например, 23:30 при ночи 23–05):
        # «сегодня 05:00» уже прошло — значит, утро завтра.
        if morning <= now:
            morning += timedelta(days=1)
        return morning

    # ------------------------------------------------------------------
    # Обработчики. У всех одинаковые параметры — так их можно держать
    # в одной табличке _handlers. Каждый берёт только то, что ему нужно.
    # ------------------------------------------------------------------

    def _process_deposit(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        """Пополнение: деньги приходят на счёт receiver."""
        bank = self._require_bank(receiver_bank, "receiver_bank")
        receiver = self._require_account(transaction.receiver, "receiver")

        self._validate_account_ownership(bank, receiver, "receiver")

        receiver.deposit(transaction.amount)

    def _process_withdrawal(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        """Снятие: деньги уходят со счёта sender."""
        bank = self._require_bank(sender_bank, "sender_bank")
        sender = self._require_account(transaction.sender, "sender")

        self._validate_account_ownership(bank, sender, "sender")

        # Правила «нельзя в минус (кроме премиум)» и «нельзя
        # с замороженного» проверяет сам withdraw.
        sender.withdraw(transaction.amount)

    def _process_internal_transfer(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        """Перевод внутри одного банка, без комиссии."""
        bank = self._require_bank(sender_bank, "sender_bank")

        if receiver_bank is not None and receiver_bank is not bank:
            raise InvalidOperationError(
                "Для внутреннего перевода оба счёта должны быть в одном банке"
            )

        sender = self._require_account(transaction.sender, "sender")
        receiver = self._require_account(transaction.receiver, "receiver")

        self._validate_account_ownership(bank, sender, "sender")
        self._validate_account_ownership(bank, receiver, "receiver")

        self._transfer(sender, receiver, transaction.amount, fee=Decimal("0"))

    def _process_external_transfer(
        self,
        transaction: Transaction,
        sender_bank: Bank | None,
        receiver_bank: Bank | None
    ) -> None:
        """Перевод в другой банк, с комиссией за счёт отправителя."""
        from_bank = self._require_bank(sender_bank, "sender_bank")
        to_bank = self._require_bank(receiver_bank, "receiver_bank")

        if from_bank is to_bank:
            raise InvalidOperationError(
                "Для внешнего перевода банки должны быть разными"
            )

        # В транзакции записаны ID банков — они должны совпадать
        # с банками, которые передали в процессор.
        if transaction.sender_bank != from_bank.id:
            raise InvalidOperationError(
                "sender_bank транзакции не совпадает с переданным банком"
            )
        if transaction.receiver_bank != to_bank.id:
            raise InvalidOperationError(
                "receiver_bank транзакции не совпадает с переданным банком"
            )

        sender = self._require_account(transaction.sender, "sender")
        receiver = self._require_account(transaction.receiver, "receiver")

        self._validate_account_ownership(from_bank, sender, "sender")
        self._validate_account_ownership(to_bank, receiver, "receiver")

        fee = self._calculate_external_fee(transaction.amount)
        transaction.fee = fee

        self._transfer(sender, receiver, transaction.amount, fee=fee)

    # ------------------------------------------------------------------
    # Общие шаги
    # ------------------------------------------------------------------

    def _transfer(
        self,
        sender: BankAccount,
        receiver: BankAccount,
        amount: Decimal,
        *,
        fee: Decimal
    ) -> None:
        """Перевод между счетами: снять, сконвертировать, зачислить.

        Порядок важен, чтобы деньги не «испарились»:
        1. всё, что можно проверить заранее, проверяем ДО списания;
        2. списываем сумму + комиссию в валюте отправителя;
        3. зачисляем сконвертированную сумму (без комиссии);
        4. если зачисление всё же упало — возвращаем деньги отправителю.
        """
        # 1. Проверки до движения денег.
        AccountValidator.validate_account_status(receiver.status)
        converted = self.currency_converter.convert(
            amount,
            sender.currency,
            receiver.currency,
        )

        # 2. Списание.
        sender.withdraw(amount + fee)

        # 3-4. Зачисление с откатом.
        try:
            receiver.deposit(converted)
        except BaseError:
            sender.deposit(amount + fee)
            raise

    def _calculate_external_fee(self, amount: Decimal) -> Decimal:
        """Комиссия = сумма × ставка, округлённая до копеек."""
        fee = amount * self.config.external_transfer_fee_rate
        return fee.quantize(self._QUANT, rounding=ROUND_HALF_UP)

    @staticmethod
    def _require_bank(bank: Bank | None, field_name: str) -> Bank:
        """Банк обязателен для операции — иначе понятная ошибка."""
        if bank is None:
            raise InvalidOperationError(
                f"Для этой операции нужно передать {field_name}"
            )
        BaseValidator.validate_type(bank, Bank, field_name)
        return bank

    @staticmethod
    def _require_account(
        account: BankAccount | None,
        field_name: str
    ) -> BankAccount:
        """Счёт обязателен для операции — иначе понятная ошибка.

        Transaction уже проверяет наличие счетов по типу, это
        страховка (и подсказка для mypy, что дальше не None).
        """
        if account is None:
            raise InvalidOperationError(
                f"В транзакции не указан счёт {field_name}"
            )
        return account

    def _validate_account_ownership(
        self,
        bank: Bank,
        account: BankAccount,
        field_name: str
    ) -> None:
        if not bank.owns_account(account):
            raise InvalidOperationError(
                f"Счёт {field_name} не принадлежит указанному банку"
            )

    # ------------------------------------------------------------------
    # Журнал аудита
    # ------------------------------------------------------------------

    def _audit(
        self,
        level: AuditLevel,
        event: AuditEvent,
        message: str,
        transaction: Transaction,
        **details,
    ) -> None:
        """Запись в журнал, если он подключён."""
        if self.audit_log is not None:
            self.audit_log.log_transaction(
                level, event, message, transaction, details=details
            )

    def _audit_failed(self, transaction: Transaction, exc: BaseError) -> None:
        self._audit(
            AuditLevel.ERROR,
            AuditEvent.TRANSACTION_FAILED,
            transaction.reason,
            transaction,
            error=exc.code,  # имя класса ошибки — для статистики ошибок
        )
