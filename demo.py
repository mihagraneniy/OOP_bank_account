# demo.py
"""Демонстрация банковской системы.
Запуск из корня проекта:  python demo.py
Ночью (по SecurityConfig банка) банк закрыт — демо это показывает и выходит.
"""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from audit import AuditLog, AuditReport
from bank.bank import Bank
from bank.bank_report import BankReport
from client.client import Client
from enums.enums import AccountType, Currency, TransactionStatus
from enums.enums import TransactionType as T
from exceptions.exceptions import OperationTimeError
from reports import (
    ReportBuilder,
    export_to_csv,
    export_to_json,
    export_to_text,
    save_charts,
)
from risk import RiskAnalyzer
from security.security_manager import SecurityManager
from transaction.currency_converter import CurrencyConverter
from transaction.processor_config import ProcessorConfig
from transaction.transaction import Transaction
from transaction.transaction_history import TransactionHistory
from transaction.transaction_processor import TransactionProcessor
from transaction.transaction_queue import TransactionQueue

NAMES = [
    "Иван Петров",
    "Мария Соколова",
    "Алексей Смирнов",
    "Елена Кузнецова",
    "Дмитрий Попов",
    "Ольга Васильева",
    "Сергей Новиков",
]


def money(amount: Decimal, currency: Currency = Currency.RUB) -> str:
    """Decimal("12345.6") → '12 345.60 RUB'."""
    return f"{amount:,.2f} {currency.value}".replace(",", " ")


def make_client(i: int) -> Client:
    return Client(
        name=NAMES[i],
        birth_date=date(1980 + i, 1, 15),
        phone=f"+7900000000{i}",
        email=f"client{i}@demo.bank",
        pin_code="1234",
    )


def tx(kind: T, amount: str, sender=None, receiver=None) -> Transaction:
    return Transaction(
        transaction_type=kind,
        amount=Decimal(amount),
        currency=(sender or receiver).currency,
        sender=sender,
        receiver=receiver,
    )


def describe(t: Transaction) -> str:
    """'перевод внутри банка 2 000.00 RUB (Мария Соколова → Алексей Смирнов)'"""
    people = " → ".join(
        account.owner.name for account in (t.sender, t.receiver) if account
    )
    return f"{t.transaction_type.value} {money(t.amount, t.currency)} ({people})"


def main(output_dir: str | Path = "output") -> int:
    """output_dir — куда сохранить отчёты и графики (тесты передают tmp_path)."""
    bank = Bank("Демо-банк")
    now = datetime.now()
    print(f"🏦 {bank.name}, {now:%d.%m.%Y %H:%M}")

    # 0. Ночью банк закрыт — так решает его SecurityConfig.
    if bank.security_config.is_night_time(now):
        try:
            bank.add_client(make_client(0))
        except OperationTimeError as exc:
            print(f"🌙 Банк закрыт: {exc}")
        return 0

    # 1. Клиенты и счета: 7 клиентов, 12 счетов (7 RUB + 5 USD).
    print("\n== 1. Клиенты и счета ==")
    clients, rub, usd = [], [], []
    for i in range(len(NAMES)):
        client = make_client(i)
        bank.add_client(client)
        clients.append(client)

        account = bank.open_account(client, AccountType.DEBET, Currency.RUB)
        account.deposit(Decimal("500000" if i == 0 else "50000"))
        rub.append(account)

        if i < 5:
            account = bank.open_account(client, AccountType.DEBET, Currency.USD)
            account.deposit(Decimal("1000"))
            usd.append(account)

    bank.freeze_account(rub[6].id)  # счёт Сергея заморожен
    print(f"Клиентов: {len(clients)}, счетов: {len(bank.accounts)}")

    # 2. Транзакции: 30 обычных + 3 ошибки + 4 подозрительные = 37.
    #    Обычные раскладываем по 6 открытым рублёвым счетам:
    #    i % 6 — чей счёт, i % 3 — что делаем. На счёт — не больше 5 операций,
    #    поэтому лимит частоты (10 за 10 минут) не срабатывает.
    transactions = []
    for i in range(30):
        a, b = rub[i % 6], rub[(i + 1) % 6]
        if i % 3 == 0:
            transactions.append(tx(T.DEPOSIT, "1000", receiver=a))
        elif i % 3 == 1:
            transactions.append(tx(T.WITHDRAWAL, "500", sender=a))
        else:
            transactions.append(tx(T.INTERNAL_TRANSFER, "2000", a, b))

    transactions += [
        tx(T.WITHDRAWAL, "60000", sender=rub[1]),  # ❌ не хватает денег
        tx(T.WITHDRAWAL, "100", sender=rub[6]),  # ❌ счёт заморожен
        tx(T.DEPOSIT, "100", receiver=rub[6]),  # ❌ счёт заморожен
        tx(T.WITHDRAWAL, "150000", sender=rub[0]),  # ⚠️ крупная сумма
        tx(T.INTERNAL_TRANSFER, "300", usd[0], usd[1]),  # ⚠️ новый получатель
        tx(T.INTERNAL_TRANSFER, "200000", rub[0], rub[4]),  # 🚫 крупная + новый
        tx(T.INTERNAL_TRANSFER, "120000", rub[0], rub[3]),  # 🚫 крупная + новый
    ]
    number = {t.id: n for n, t in enumerate(transactions, start=1)}

    # 3. Очередь.
    print("\n== 2. Очередь ==")
    audit_log = AuditLog()
    history = TransactionHistory()
    converter = CurrencyConverter()
    # Стартовые точки для графика баланса — до всех операций.
    for account in rub + usd:
        history.snapshot(account)
    queue = TransactionQueue(audit_log=audit_log)
    for t in transactions:
        queue.add(t)
        print(f"📥 #{number[t.id]:02d} {describe(t)}")

    # 4. Обработка: охранник проверяет каждую, журнал и история пишутся сами.
    print("\n== 3. Обработка ==")
    security = SecurityManager(
        RiskAnalyzer.default(bank.security_config, converter), audit_log
    )
    processor = TransactionProcessor(
        ProcessorConfig(),
        converter,
        security=security,
        audit_log=audit_log,
        history=history,
    )
    processor.process_queue(queue, [bank])

    for t in history.transactions:
        if t.status == TransactionStatus.COMPLETED:
            print(f"✅ #{number[t.id]:02d} {describe(t)}")
        else:
            icon = "🚫" if "SuspiciousActivityError" in t.reason else "❌"
            print(f"{icon} #{number[t.id]:02d} {describe(t)}\n      {t.reason}")

    # 5. Клиент: счета, история, подозрительные операции.
    ivan = clients[0]
    audit = AuditReport(audit_log)
    print(f"\n== 4. Клиент {ivan.name} ==")
    print("💰 Счета:")
    for account in bank.search_accounts(client_id=ivan.id):
        print(f"  {money(account.balance, account.currency)}")
    print("📜 История:")
    for t in history.for_client(ivan.id):
        print(
            f"  #{number[t.id]:02d} {history.direction(t, ivan.id).value}: "
            f"{money(t.amount, t.currency)} — {t.status.value}"
        )
    print("⚠️ Подозрительные операции:")
    for entry in audit.suspicious_operations():
        if entry.client_id == ivan.id:
            print(f"  #{number[entry.transaction_id]:02d} {entry.message}")

    # 6. Отчёты.
    report = BankReport(bank, converter)
    print("\n== 5. Отчёты ==")
    print("🏆 Топ-3 клиентов:")
    for place, row in enumerate(report.top_clients(3), start=1):
        print(f"  {place}. {row.client.name} — {money(row.total)}")

    stats = report.transaction_stats(history)
    print(f"📊 Транзакций: {stats.total}, успешных: {stats.success_rate}%")
    for status, count in stats.by_status.items():
        print(f"  {TransactionStatus[status].value}: {count}")
    for error, count in audit.error_statistics().most_common():
        print(f"  {error}: {count}")

    print("💎 Общий баланс:")
    for currency, amount in report.total_balance().items():
        print(f"  {money(amount, currency)}")
    print(f"  Итого: {money(report.total_balance_converted())}")

    # 7. Экспорт: три отчёта в JSON, CSV и текст + графики.
    print("\n== 6. Экспорт ==")
    out = Path(output_dir)
    builder = ReportBuilder(bank, history, audit_log, converter)
    reports = [
        builder.client_report(ivan.id),
        builder.bank_report(),
        builder.risk_report(),
    ]
    csv_files = []
    for rep in reports:  # не report: это имя уже занято BankReport выше
        name = rep.kind.name.lower()  # client / bank / risk
        export_to_json(rep, out / f"{name}.json")
        export_to_text(rep, out / f"{name}.txt")
        csv_files += export_to_csv(rep, out / "csv")
        print(f"💾 {rep.title}: {name}.json, {name}.txt")

    charts = save_charts(builder, out / "charts", accounts=[rub[0], usd[0]])
    print(f"💾 CSV-таблиц: {len(csv_files)}, графиков: {len(charts)}")
    print(f"📂 Всё сохранено в папку: {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
