from datetime import date
from decimal import Decimal

import pytest
from fpdf import FPDF

from core.parsing import parse_date, parse_debit_sms, parse_statement_pdf, parse_statement_text

SMS = """Rs.199.00 debited from A/c **1234 on 05-01-26 to VPA netflix@ybl (UPI Ref No 512345678901). Not you? Call 1800.

INR 649.00 debited from a/c **1234 on 05-Jan-26 for NACH/ECS - SPOTIFY. Avl Bal INR 10,000.00

Sent Rs.299.00
From HDFC Bank A/C *1234
To YOUTUBE PREMIUM
On 06/01/26
Ref 123456789012

Your A/c XX1234 is debited for Rs 1,499.00 on 07/01/2026 towards AMAZON PRIME via e-mandate.

Rs 199.00 will be debited on 05-Feb-26 for NETFLIX mandate.

Rs.5,000.00 credited to A/c **1234 on 05-01-26 from VPA boss@okaxis."""

STATEMENT = """Statement of Account
Opening Balance 50,000.00
Date Narration Withdrawal Deposit Balance
01/01/2026 SALARY JAN 1,00,000.00 1,50,000.00
05/01/2026 NACH-DR-NETFLIX ENTERTAINMENT 199.00 1,49,801.00
06/01/2026 UPI/512345/spotify@ybl/Spotify 119.00 Dr 1,49,682.00
07/01/2026 REFUND AMAZON 0.00 500.00 1,50,182.00
08/01/2026 POS ZEE5 99.00 0.00 1,50,083.00
Closing Balance 1,50,083.00"""


@pytest.mark.parametrize(
    "raw", ["05-01-26", "05/01/2026", "05-Jan-26", "05Jan2026", "05 Jan 2026", "2026-01-05", "05.01.2026"]
)
def test_parse_date_day_first_formats(raw: str) -> None:
    assert parse_date(raw) == date(2026, 1, 5)


def test_parse_debit_sms_skips_credits_and_reminders() -> None:
    parsed = [(t.occurred_on, t.amount, t.merchant_descriptor) for t in parse_debit_sms(SMS)]

    assert parsed == [
        (date(2026, 1, 5), Decimal("199.00"), "netflix@ybl"),
        (date(2026, 1, 5), Decimal("649.00"), "NACH/ECS - SPOTIFY"),
        (date(2026, 1, 6), Decimal("299.00"), "YOUTUBE PREMIUM"),
        (date(2026, 1, 7), Decimal("1499.00"), "AMAZON PRIME"),
    ]


def test_parse_statement_text_keeps_debits_only() -> None:
    parsed = [(t.occurred_on, t.amount, t.merchant_descriptor) for t in parse_statement_text(STATEMENT)]

    assert parsed == [
        (date(2026, 1, 5), Decimal("199.00"), "NACH-DR-NETFLIX ENTERTAINMENT"),
        (date(2026, 1, 6), Decimal("119.00"), "UPI/512345/spotify@ybl/Spotify"),
        (date(2026, 1, 8), Decimal("99.00"), "POS ZEE5"),
    ]


def test_parse_statement_pdf(tmp_path) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in STATEMENT.splitlines():
        pdf.cell(text=line, new_x="LMARGIN", new_y="NEXT")
    path = tmp_path / "statement.pdf"
    pdf.output(str(path))

    transactions = parse_statement_pdf(path)

    assert [t.amount for t in transactions] == [Decimal("199.00"), Decimal("119.00"), Decimal("99.00")]
    assert {t.source for t in transactions} == {"statement_pdf"}
    assert parse_statement_pdf(path.read_bytes()) == transactions


def test_parse_debit_sms_single_multiline_message() -> None:
    sms = "Sent Rs.299.00\nFrom HDFC Bank A/C *1234\nTo YOUTUBE PREMIUM\nOn 06/01/26\nRef 123456789012"

    [transaction] = parse_debit_sms(sms)

    assert (transaction.amount, transaction.merchant_descriptor) == (Decimal("299.00"), "YOUTUBE PREMIUM")


def test_parse_debit_sms_one_message_per_line() -> None:
    sms = (
        "Rs.199.00 debited from A/c **1234 on 05-01-26 to VPA netflix@ybl. Not you? Call 1800.\n"
        "INR 649.00 debited from a/c **1234 on 05-Jan-26 for NACH/ECS - SPOTIFY. Avl Bal INR 10,000.00"
    )

    assert [t.amount for t in parse_debit_sms(sms)] == [Decimal("199.00"), Decimal("649.00")]


def test_parse_statement_text_dash_and_negative_cells() -> None:
    statement = """Opening Balance 1,50,000.00
05/01/2026 NACH-DR-NETFLIX 199.00 - 1,49,801.00
06/01/2026 UPI/spotify@ybl/Spotify -119.00 1,49,682.00
07/01/2026 REFUND AMAZON - 500.00 1,50,182.00"""

    parsed = [(t.amount, t.merchant_descriptor) for t in parse_statement_text(statement)]

    assert parsed == [(Decimal("199.00"), "NACH-DR-NETFLIX"), (Decimal("119.00"), "UPI/spotify@ybl/Spotify")]


def test_parse_statement_text_newest_first() -> None:
    statement = """Opening Balance 50,000.00
08/01/2026 UPI/zomato@hdfc/Zomato 300.00 1,49,382.00
07/01/2026 REFUND AMAZON 500.00 1,49,682.00
06/01/2026 UPI/spotify@ybl/Spotify 119.00 1,49,182.00
05/01/2026 NACH-DR-NETFLIX 199.00 1,49,301.00
01/01/2026 SALARY JAN 1,00,000.00 1,49,500.00"""

    parsed = [(t.occurred_on.day, t.amount) for t in parse_statement_text(statement)]

    assert parsed == [(5, Decimal("199.00")), (6, Decimal("119.00")), (8, Decimal("300.00"))]


def test_parse_debit_sms_keeps_debit_before_amountless_otp() -> None:
    sms = """Rs 199.00 debited from A/c XX1234 on 05-01-26 to NETFLIX. Ref 123
Your OTP for login is 482913. Do not share it."""

    parsed = [(t.amount, t.merchant_descriptor) for t in parse_debit_sms(sms)]

    assert parsed == [(Decimal("199.00"), "NETFLIX")]


def test_parse_statement_text_blank_balance_keeps_last_known_balance() -> None:
    statement = """Opening Balance 1,50,000.00
05/01/2026 NACH-DR-NETFLIX 199.00 DR -
06/01/2026 UPI/spotify@ybl/Spotify 119.00 1,49,682.00"""

    parsed = [(t.amount, t.merchant_descriptor) for t in parse_statement_text(statement)]

    assert parsed == [(Decimal("199.00"), "NACH-DR-NETFLIX"), (Decimal("119.00"), "UPI/spotify@ybl/Spotify")]


def test_parse_statement_text_narration_ending_in_dash() -> None:
    statement = """Opening Balance 1,50,000.00
05/01/2026 NACH NETFLIX - 199.00 DR 1,49,801.00
06/01/2026 UPI SPOTIFY - 119.00 - 1,49,682.00
07/01/2026 REFUND AMAZON - - 500.00 1,50,182.00"""

    parsed = [(t.amount, t.merchant_descriptor) for t in parse_statement_text(statement)]

    assert parsed == [(Decimal("199.00"), "NACH NETFLIX"), (Decimal("119.00"), "UPI SPOTIFY")]


def test_parse_statement_text_uses_first_opening_balance() -> None:
    statement = """Opening Balance 1,50,000.00
01/01/2026 REFUND AMAZON 500.00 1,50,500.00
05/01/2026 NACH-DR-NETFLIX 199.00 1,50,301.00
31/01/2026 SALARY JAN 49,699.00 2,00,000.00
Opening Balance 2,00,000.00
05/02/2026 NACH-DR-NETFLIX 199.00 1,99,801.00"""

    parsed = [(t.occurred_on, t.amount) for t in parse_statement_text(statement)]

    assert parsed == [(date(2026, 1, 5), Decimal("199.00")), (date(2026, 2, 5), Decimal("199.00"))]


def test_parse_debit_sms_mixed_line_and_blank_line_separators() -> None:
    sms = """Rs 199.00 debited from A/c XX1234 on 05-01-26 to NETFLIX. Ref 1
Rs 119.00 debited from A/c XX1234 on 06-01-26 to SPOTIFY. Ref 2

Rs 299.00 debited from A/c XX1234 on 07-01-26 to HOTSTAR. Ref 3"""

    parsed = [(t.amount, t.merchant_descriptor) for t in parse_debit_sms(sms)]

    assert parsed == [
        (Decimal("199.00"), "NETFLIX"),
        (Decimal("119.00"), "SPOTIFY"),
        (Decimal("299.00"), "HOTSTAR"),
    ]


def test_comma_only_amount_does_not_crash() -> None:
    text = "Rs , debited from A/c XX1 on 05-01-26 to NETFLIX. Ref 1"
    assert parse_debit_sms(text) == []


def test_amount_above_max_is_skipped_sms() -> None:
    big = "9" * 30 + ".00"
    text = f"Rs {big} debited from A/c XX1 on 05-01-26 to NETFLIX. Ref 1"
    assert parse_debit_sms(text) == []
    at_max = "Rs 1000000000.00 debited from A/c XX1 on 05-01-26 to NETFLIX. Ref 1"
    assert len(parse_debit_sms(at_max)) == 1
    over = "Rs 1000000001.00 debited from A/c XX1 on 05-01-26 to NETFLIX. Ref 1"
    assert parse_debit_sms(over) == []


def test_amount_above_max_is_skipped_statement() -> None:
    big = "9" * 30 + ".00"
    text = f"Opening Balance 1,000.00\n05/01/2026 NACH-DR-NETFLIX {big} 800.00"
    assert parse_statement_text(text) == []
    huge_balance = f"05/01/2026 NACH-DR-NETFLIX 199.00 {'9' * 30}.00"
    assert len(parse_statement_text(huge_balance)) == 1
    huge_opening = f"Opening Balance {'9' * 30}.00\n05/01/2026 NACH-DR-NETFLIX 199.00 1,000.00"
    parse_statement_text(huge_opening)


def test_comma_only_cells_do_not_crash() -> None:
    assert isinstance(parse_statement_text("05/01/2026 X ,.00 100.00"), list)
    assert isinstance(parse_statement_text("05/01/2026 X ,,,,.00"), list)


def test_separated_dr_marker_cell() -> None:
    text = "05/01/2026 NACH-DR-NETFLIX 199.00 DR 1,000.00"
    [txn] = parse_statement_text(text)
    assert txn.amount == Decimal("199.00")


def test_dash_empty_cells() -> None:
    text = "Opening Balance 1,000.00\n05/01/2026 NACH-DR-NETFLIX 199.00 - 801.00"
    [txn] = parse_statement_text(text)
    assert txn.amount == Decimal("199.00")
    credit = "Opening Balance 1,000.00\n05/01/2026 REFUND - 199.00 1,199.00"
    assert parse_statement_text(credit) == []


def test_row_parsing_is_fast_on_adversarial_lines() -> None:
    import time

    long_line = "05/01/2026 NARR " + "1.00 " * 3000 + "x"
    short_lines = "\n".join("05/01/2026 NARR " + "1.00 " * 390 + "x" for _ in range(100))
    start = time.perf_counter()
    parse_statement_text(long_line)
    parse_statement_text(short_lines)
    assert time.perf_counter() - start < 1.0


def test_lines_over_max_line_chars_are_skipped() -> None:
    line = "05/01/2026 NACH-DR-NETFLIX 199.00 1,000.00 " + "x" * 2000
    assert parse_statement_text(line) == []


def test_reversal_messages_are_skipped() -> None:
    for word in ("reversed", "reversal", "refunded"):
        text = f"Rs 199.00 debited from A/c XX1 on 05-01-26 to NETFLIX {word}. Ref 1"
        assert parse_debit_sms(text) == [], word
    text = "refund of Rs 199.00 debited from A/c XX1 on 05-01-26 to NETFLIX. Ref 1"
    assert parse_debit_sms(text) == []
