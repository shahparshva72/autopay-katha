"""Input parsing.

Everything here runs locally. Parsers return debits only; credits, balance
lines and future-debit reminders are skipped.
"""

import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from core.models import Transaction

MAX_AMOUNT = Decimal("1000000000")
MAX_LINE_CHARS = 2000

_MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC"
DATE_PATTERN = (
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    rf"|\d{{1,2}}[- ]?(?:{_MONTHS})[A-Z]*[- ,]?\s?\d{{2,4}}"
)
_DATE_RE = re.compile(rf"\b({DATE_PATTERN})\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"(?:RS\.?|INR|₹)\s*(\d[\d,]*(?:\.\d{1,2})?)", re.IGNORECASE)
_DEBIT_RE = re.compile(r"\b(debited|debit|spent|sent|paid|withdrawn|deducted|charged)\b", re.IGNORECASE)
_SKIP_RE = re.compile(r"\b(will be debited|to be debited|is due|due on|OTP|requested)\b", re.IGNORECASE)
_REVERSAL_RE = re.compile(r"\b(reversed|reversal|refunded)\b|\brefund of\b", re.IGNORECASE)
_MERCHANT_KEYWORDS = ("VPA", "towards", "at", "to", "Info:?", "for")
_MERCHANT_STOP = (
    r"(?=\s+on\b|\s+via\b|\s+using\b|\s+Ref|\s+UPI\b|\s*\(|\.\s|\.$|;|\s+Avl|\s+Available"
    r"|\s+Not you|\s+If not|\s+Bal\b|\s+from\b|$)"
)


def parse_date(text: str) -> date | None:
    raw = re.sub(r"[\s,]+", " ", text.strip().upper()).replace("SEPT", "SEP")
    raw = re.sub(r"(\d)([A-Z])", r"\1 \2", raw)
    raw = re.sub(r"([A-Z])(\d)", r"\1 \2", raw)
    raw = re.sub(r"[-/. ]+", "-", raw)
    formats = ("%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y", "%d-%b-%Y", "%d-%b-%y", "%d-%B-%Y", "%d-%B-%y")
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _to_decimal(raw: str) -> Decimal:
    return Decimal(raw.replace(",", ""))


def _extract_merchant(message: str) -> str | None:
    for keyword in _MERCHANT_KEYWORDS:
        pattern = rf"\b{keyword}\s+(.+?){_MERCHANT_STOP}"
        for match in re.finditer(pattern, message, re.IGNORECASE):
            candidate = match.group(1).strip(" -:")
            if not candidate or re.match(r"(RS\.?|INR|₹|\d|your\b|a/?c\b)", candidate, re.IGNORECASE):
                continue
            return candidate
    return None


def _split_messages(text: str) -> list[str]:
    """Blank lines always separate messages; within a block, a line with an amount starts a new one."""
    messages: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        block_messages: list[str] = []
        for line in block.splitlines():
            if not line.strip():
                continue
            if block_messages and not _AMOUNT_RE.search(line) and not _SKIP_RE.search(line):
                block_messages[-1] += " " + line
            else:
                block_messages.append(line)
        messages += block_messages
    return [" ".join(m.split()) for m in messages]


def parse_debit_sms(text: str) -> list[Transaction]:
    """Parse one or more debit SMS messages (blank-line or line separated)."""
    transactions = []
    for message in _split_messages(text):
        if not _DEBIT_RE.search(message) or _SKIP_RE.search(message) or _REVERSAL_RE.search(message):
            continue
        amount_match = _AMOUNT_RE.search(message)
        date_match = _DATE_RE.search(message)
        merchant = _extract_merchant(message)
        if not (amount_match and date_match and merchant):
            continue
        occurred_on = parse_date(date_match.group(1))
        if occurred_on is None:
            continue
        amount = _to_decimal(amount_match.group(1))
        if amount > MAX_AMOUNT:
            continue
        transactions.append(
            Transaction(
                occurred_on=occurred_on,
                amount=amount,
                currency="INR",
                merchant_descriptor=merchant,
                source="sms",
            )
        )
    return transactions


_AMOUNT_CELL = r"(?:-?\d[\d,]*\.\d{2}(?:\s*(?:CR|DR))?|-)"
_ROW_HEAD_RE = re.compile(rf"^\s*({DATE_PATTERN})\s+(.*)$", re.IGNORECASE)
_AMOUNT_CELL_FULLMATCH_RE = re.compile(_AMOUNT_CELL, re.IGNORECASE)
_NUMBER_TOKEN_RE = re.compile(r"-?\d[\d,]*\.\d{2}")


def _split_row_cells(rest: str) -> tuple[str, str] | None:
    """Split a row tail into (narration, cells): walk tokens from the end, taking amount cells."""
    tokens = rest.split()
    end = len(tokens)
    while end > 0:
        token = tokens[end - 1]
        if _AMOUNT_CELL_FULLMATCH_RE.fullmatch(token):
            end -= 1
        elif (
            token.upper() in {"CR", "DR"}
            and end >= 2
            and _NUMBER_TOKEN_RE.fullmatch(tokens[end - 2])
        ):
            end -= 2
        else:
            break
    if end == len(tokens):
        return None
    return " ".join(tokens[:end]), " ".join(tokens[end:])


_ROW_AMOUNT_RE = re.compile(r"(-?\d[\d,]*\.\d{2})\s*(CR|DR)?|-", re.IGNORECASE)
_OPENING_RE = re.compile(r"opening balance\D*(\d[\d,]*\.\d{2})", re.IGNORECASE)
_CREDIT_HINT_RE = re.compile(r"\b(CR|CREDIT|SALARY|REFUND|REVERSAL|INTEREST|CASHBACK|DEPOSIT)\b", re.IGNORECASE)


def _parse_amount_cells(cells: str) -> list[tuple[Decimal | None, str]]:
    """Return (signed value, DR/CR marker) per cell; a "-" cell is empty (None)."""
    parsed = []
    for match in _ROW_AMOUNT_RE.finditer(cells):
        raw, marker = match.group(1), (match.group(2) or "").upper()
        value = _to_decimal(raw) if raw else None
        parsed.append((value, marker or ("DR" if value is not None and value < 0 else "")))
    return parsed


def parse_statement_text(text: str) -> list[Transaction]:
    """Parse statement rows shaped like: date, narration, amount(s), balance.

    Rows may be oldest-first or newest-first; balance comparisons run oldest-first.
    """
    opening_balance: Decimal | None = None
    rows: list[tuple[date, str, list[tuple[Decimal | None, str]]]] = []
    for line in text.splitlines():
        if len(line) > MAX_LINE_CHARS:
            continue
        opening = _OPENING_RE.search(line)
        if opening:
            if opening_balance is None:
                opening_balance = _to_decimal(opening.group(1))
            continue
        row = _ROW_HEAD_RE.match(line)
        if not row:
            continue
        occurred_on = parse_date(row.group(1))
        if occurred_on is None:
            continue
        split = _split_row_cells(row.group(2))
        if split is None:
            continue
        narration, cells = split
        rows.append((occurred_on, narration, _parse_amount_cells(cells)))
    if len(rows) > 1 and rows[0][0] > rows[-1][0]:
        rows.reverse()

    transactions = []
    previous_balance = opening_balance
    for occurred_on, narration, amounts in rows:
        balance = amounts[-1][0] if len(amounts) >= 2 else None
        if len(amounts) >= 3:
            (withdrawal, withdrawal_marker), (deposit, deposit_marker) = amounts[-3], amounts[-2]
            withdrawal, deposit = abs(withdrawal or 0), abs(deposit or 0)
            if withdrawal > 0 and deposit == 0:
                amount, is_debit = withdrawal, withdrawal_marker != "CR"
            else:
                amount, is_debit = deposit, deposit_marker == "DR"
        else:
            amount, marker = abs(amounts[0][0] or 0), amounts[0][1]
            if marker:
                is_debit = marker == "DR"
            elif balance is not None and previous_balance is not None:
                is_debit = balance < previous_balance
            else:
                is_debit = not _CREDIT_HINT_RE.search(narration)
        if balance is not None:
            previous_balance = balance
        if not is_debit or amount <= 0 or amount > MAX_AMOUNT:
            continue
        transactions.append(
            Transaction(
                occurred_on=occurred_on,
                amount=amount,
                currency="INR",
                merchant_descriptor=narration,
                source="statement_pdf",
            )
        )
    return transactions


class EncryptedPdfError(ValueError):
    """The PDF is locked and the given password (if any) doesn't open it."""


def extract_pdf_text(pdf: str | Path | bytes, password: str = "") -> str:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(pdf) if isinstance(pdf, bytes) else pdf)
    if reader.is_encrypted and not (reader.decrypt(password) or (password and reader.decrypt(""))):
        raise EncryptedPdfError("wrong PDF password" if password else "PDF is password-protected")
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def parse_statement_pdf(pdf: str | Path | bytes, password: str = "") -> list[Transaction]:
    """Parse a text-based (not scanned) bank statement PDF, unlocking it with `password` if needed."""
    return parse_statement_text(extract_pdf_text(pdf, password))
