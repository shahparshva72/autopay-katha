from datetime import date
from decimal import Decimal

from core.detection import detect_recurring_payments
from core.models import Transaction


def debit(day: date, amount: str, descriptor: str, source: str = "statement_pdf") -> Transaction:
    return Transaction(day, Decimal(amount), "INR", descriptor, source)


def test_detects_monthly_and_yearly_with_annual_cost() -> None:
    transactions = [debit(date(2026, month, 5), "199.00", "NACH-DR-NETFLIX") for month in range(1, 5)]
    transactions += [debit(date(2025, 3, 1), "1499.00", "AMAZON PRIME"), debit(date(2026, 3, 1), "1499.00", "AMZNPRIME")]

    payments = detect_recurring_payments(transactions)

    assert [(p.merchant, p.cadence, p.annual_cost, p.occurrences) for p in payments] == [
        ("Netflix", "monthly", Decimal("2388.00"), 4),
        ("Amazon Prime", "yearly", Decimal("1499.00"), 2),
    ]
    assert payments[0].last_charged_on == date(2026, 4, 5)


def test_uses_latest_amount_after_price_change() -> None:
    transactions = [
        debit(date(2026, 1, 10), "119.00", "spotify@ybl"),
        debit(date(2026, 2, 10), "119.00", "spotify@ybl"),
        debit(date(2026, 3, 10), "139.00", "spotify@ybl"),
    ]

    [payment] = detect_recurring_payments(transactions)

    assert payment.amount == Decimal("139.00")
    assert payment.annual_cost == Decimal("1668.00")


def test_dedupes_same_charge_from_sms_and_statement() -> None:
    transactions = [
        debit(date(2026, 1, 5), "199.00", "NACH-DR-NETFLIX"),
        debit(date(2026, 1, 5), "199.00", "netflix@ybl", source="sms"),
        debit(date(2026, 2, 5), "199.00", "NACH-DR-NETFLIX"),
    ]

    [payment] = detect_recurring_payments(transactions)

    assert payment.occurrences == 2


def test_ignores_irregular_spending() -> None:
    transactions = [
        debit(date(2026, 1, 3), "450.00", "UPI/zomato@hdfc/Zomato"),
        debit(date(2026, 1, 9), "230.00", "UPI/zomato@hdfc/Zomato"),
        debit(date(2026, 2, 27), "800.00", "UPI/zomato@hdfc/Zomato"),
        debit(date(2026, 1, 15), "50.00", "UPI/chai@okaxis/Chai"),
    ]

    assert detect_recurring_payments(transactions) == []


def test_active_at_cadence_boundary() -> None:
    charges = [
        debit(date(2026, 1, 5), "199.00", "NACH-DR-NETFLIX"),
        debit(date(2026, 2, 5), "199.00", "NACH-DR-NETFLIX"),
    ]
    # monthly max 35 + 7 = 42 days after 2026-02-05 -> 2026-03-19 still active
    reference_active = debit(date(2026, 3, 19), "10.00", "SHOP")
    [payment] = detect_recurring_payments(charges + [reference_active])
    assert payment.active is True
    reference_inactive = debit(date(2026, 3, 20), "10.00", "SHOP")
    [payment] = detect_recurring_payments(charges + [reference_inactive])
    assert payment.active is False


def test_active_sorts_before_inactive() -> None:
    transactions = [
        debit(date(2026, 1, 5), "199.00", "NACH-DR-NETFLIX"),
        debit(date(2026, 2, 5), "199.00", "NACH-DR-NETFLIX"),
        debit(date(2026, 3, 1), "10.00", "SPOTIFY"),
        debit(date(2026, 3, 30), "10.00", "SPOTIFY"),
        debit(date(2026, 4, 1), "5.00", "SHOP"),
    ]
    payments = detect_recurring_payments(transactions)
    assert [(p.merchant, p.active) for p in payments][0][1] is True
    assert [p.active for p in payments] == sorted((p.active for p in payments), reverse=True)
