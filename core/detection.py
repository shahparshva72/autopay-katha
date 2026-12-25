"""Recurring-payment detection.

Groups debits by normalized merchant and flags a group as recurring when its
charge intervals match a known cadence and its amounts stay close together.
"""

import math
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from core.cancellation import get_cancellation_guide
from core.merchants import normalize_merchant_descriptor
from core.models import RecurringPayment, Transaction

# cadence: (min days, max days, charges per year, min occurrences)
CADENCES: dict[str, tuple[int, int, int, int]] = {
    "weekly": (5, 9, 52, 3),
    "monthly": (25, 35, 12, 2),
    "quarterly": (84, 98, 4, 2),
    "yearly": (350, 380, 1, 2),
}
INTERVAL_MATCH_RATIO = 0.8
MAX_AMOUNT_RATIO = Decimal("1.5")


def _cadence_for(intervals: list[int]) -> str | None:
    typical = median(intervals)
    for name, (low, high, _, min_occurrences) in CADENCES.items():
        if not low <= typical <= high or len(intervals) + 1 < min_occurrences:
            continue
        matching = sum(low <= i <= high for i in intervals)
        if matching >= math.ceil(INTERVAL_MATCH_RATIO * len(intervals)):
            return name
    return None


def detect_recurring_payments(transactions: list[Transaction]) -> list[RecurringPayment]:
    reference = max((t.occurred_on for t in transactions), default=None)
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for transaction in transactions:
        merchant = normalize_merchant_descriptor(transaction.merchant_descriptor)
        groups[(merchant, transaction.currency)].append(transaction)

    results = []
    for (merchant, currency), group in groups.items():
        unique = {(t.occurred_on, t.amount): t for t in group}
        charges = sorted(unique.values(), key=lambda t: t.occurred_on)
        if len(charges) < 2:
            continue
        amounts = [t.amount for t in charges]
        if min(amounts) <= 0 or max(amounts) / min(amounts) > MAX_AMOUNT_RATIO:
            continue
        intervals = [(b.occurred_on - a.occurred_on).days for a, b in zip(charges, charges[1:])]
        if min(intervals) == 0:
            continue
        cadence = _cadence_for(intervals)
        if cadence is None:
            continue
        latest = charges[-1]
        charges_per_year = CADENCES[cadence][2]
        active = (
            reference is not None and (reference - latest.occurred_on).days <= CADENCES[cadence][1] + 7
        )
        results.append(
            RecurringPayment(
                merchant=merchant,
                amount=latest.amount,
                currency=currency,
                cadence=cadence,
                annual_cost=(latest.amount * charges_per_year).quantize(Decimal("0.01"), ROUND_HALF_UP),
                last_charged_on=latest.occurred_on,
                occurrences=len(charges),
                active=active,
                cancellation=get_cancellation_guide(merchant),
            )
        )
    return sorted(results, key=lambda p: (not p.active, -p.annual_cost))
