from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from core.cancellation import CancellationGuide


@dataclass(frozen=True)
class Transaction:
    occurred_on: date
    amount: Decimal
    currency: str
    merchant_descriptor: str
    source: str


@dataclass(frozen=True)
class RecurringPayment:
    merchant: str
    amount: Decimal
    currency: str
    cadence: str
    annual_cost: Decimal
    last_charged_on: date
    occurrences: int
    active: bool
    cancellation: CancellationGuide
