from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF
from fpdf.enums import EncryptionMethod

import tools.main
from core.cancellation import MANDATE_STEPS
from tools.main import app

client = TestClient(app)

SMS = """Rs 199.00 debited from A/c XX1234 on 05-01-26 to NETFLIX. Ref 123
Rs 199.00 debited from A/c XX1234 on 05-02-26 to NETFLIX. Ref 456
Rs 119.00 debited from A/c XX1234 on 06-01-26 to SPOTIFY. Ref 789"""

STATEMENT = """Opening Balance 1,50,000.00
05/01/2026 NACH-DR-NETFLIX 199.00 1,49,801.00
05/02/2026 NACH-DR-NETFLIX 199.00 1,49,602.00
05/03/2026 NACH-DR-NETFLIX 199.00 1,49,403.00"""


def _pdf(
    lines: str, user_password: str | None = None, encryption_method: EncryptionMethod = EncryptionMethod.AES_256
) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in lines.splitlines():
        pdf.cell(text=line, new_x="LMARGIN", new_y="NEXT")
    if user_password is not None:
        pdf.set_encryption(owner_password="owner", user_password=user_password, encryption_method=encryption_method)
    return bytes(pdf.output())


def test_index_serves_web_page() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Autopay Katha" in response.text


def test_analyze_sms() -> None:
    response = client.post("/analyze/sms", json={"text": SMS})

    assert response.status_code == 200
    assert response.json() == {
        "debits_found": 3,
        "first_debit_on": "2026-01-05",
        "last_debit_on": "2026-02-05",
        "recurring": [
            {
                "merchant": "Netflix",
                "amount": "199.00",
                "currency": "INR",
                "cadence": "monthly",
                "annual_cost": "2388.00",
                "last_charged_on": "2026-02-05",
                "occurrences": 2,
                "active": True,
                "cancellation": {
                    "steps": [
                        "Sign in at netflix.com/cancelplan, select Cancel, then Finish Cancellation.",
                        "If there is no cancel option, cancel with the partner that bills you (see your Account page).",
                    ],
                    "url": "https://help.netflix.com/en/node/407",
                    "verified": True,
                },
            }
        ],
        "total_annual_cost": "2388.00",
        "mandate_steps": list(MANDATE_STEPS),
    }


def test_analyze_sms_rejects_empty_text() -> None:
    assert client.post("/analyze/sms", json={"text": ""}).status_code == 422


def test_analyze_statement_pdf() -> None:
    response = client.post(
        "/analyze/statement", content=_pdf(STATEMENT), headers={"Content-Type": "application/pdf"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["debits_found"] == 3
    assert [(p["merchant"], p["occurrences"]) for p in body["recurring"]] == [("Netflix", 3)]


def test_analyze_statement_rejects_non_pdf() -> None:
    response = client.post("/analyze/statement", content=b"hello", headers={"Content-Type": "application/pdf"})

    assert response.status_code == 400


def test_analyze_statement_rejects_large_pdf(monkeypatch) -> None:
    monkeypatch.setattr(tools.main, "MAX_PDF_BYTES", 100)

    response = client.post(
        "/analyze/statement", content=_pdf(STATEMENT), headers={"Content-Type": "application/pdf"}
    )

    assert response.status_code == 413


def test_analyze_sms_rejects_large_body(monkeypatch) -> None:
    monkeypatch.setattr(tools.main, "MAX_SMS_BYTES", 100)

    response = client.post("/analyze/sms", json={"text": SMS})

    assert response.status_code == 413


def test_analyze_sms_rejects_invalid_json() -> None:
    response = client.post("/analyze/sms", content=b"not json", headers={"Content-Type": "application/json"})

    assert response.status_code == 422


def _post_statement(pdf: bytes, password: str | None = None):
    headers = {"Content-Type": "application/pdf"}
    if password is not None:
        headers["X-PDF-Password"] = quote(password)
    return client.post("/analyze/statement", content=pdf, headers=headers)


@pytest.mark.parametrize("method", [EncryptionMethod.AES_256, EncryptionMethod.AES_128, EncryptionMethod.RC4])
def test_analyze_statement_unlocks_password_protected_pdf(method: EncryptionMethod) -> None:
    response = _post_statement(_pdf(STATEMENT, user_password="RAHU1501", encryption_method=method), "RAHU1501")

    assert response.status_code == 200
    assert response.json()["debits_found"] == 3


def test_analyze_statement_unlocks_with_non_ascii_password() -> None:
    response = _post_statement(_pdf(STATEMENT, user_password="pässwort"), "pässwort")

    assert response.status_code == 200


def test_analyze_statement_asks_for_password_when_locked() -> None:
    response = _post_statement(_pdf(STATEMENT, user_password="RAHU1501"))

    assert response.status_code == 400
    assert "password-protected" in response.json()["detail"]


def test_analyze_statement_rejects_wrong_password() -> None:
    response = _post_statement(_pdf(STATEMENT, user_password="RAHU1501"), "WRONG")

    assert response.status_code == 400
    assert response.json()["detail"] == "Wrong PDF password"


def test_analyze_statement_opens_aes_pdf_with_empty_user_password() -> None:
    pdf = _pdf(STATEMENT, user_password="")

    assert _post_statement(pdf).json()["debits_found"] == 3
    assert _post_statement(pdf, "anything").json()["debits_found"] == 3


def test_analyze_statement_rejects_long_password_without_echoing_it() -> None:
    response = _post_statement(_pdf(STATEMENT, user_password="RAHU1501"), "x" * 2000)

    assert response.status_code == 400
    assert "xxxx" not in response.text


def test_analyze_sms_rejects_non_utf8_body() -> None:
    response = client.post(
        "/analyze/sms", content=b'{"text": "\xff\xfe"}', headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert "UTF-8" in response.json()["detail"]


def test_analyze_sms_huge_amounts_do_not_error() -> None:
    big = "9" * 30 + ".00"
    lines = [f"Rs {big} debited from A/c XX1 on 05-0{month}-26 to NETFLIX. Ref {month}" for month in (1, 2)]
    text = "\n\n".join(lines)

    response = client.post("/analyze/sms", json={"text": text})

    assert response.status_code == 200
    assert response.json()["recurring"] == []


def test_analyze_statement_hostile_pdf_is_400_not_500() -> None:
    pdf = bytearray(_pdf(STATEMENT))
    idx = bytes(pdf).find(b"FlateDecode")
    if idx >= 0:
        pdf[idx] = ord("X")
    response = client.post(
        "/analyze/statement", content=bytes(pdf), headers={"Content-Type": "application/pdf"}
    )

    assert response.status_code == 400


def test_total_annual_cost_excludes_stopped_payments() -> None:
    text = (
        "Rs 199.00 debited from A/c XX1 on 05-01-26 to NETFLIX. Ref 1\n\n"
        "Rs 199.00 debited from A/c XX1 on 05-02-26 to NETFLIX. Ref 2\n\n"
        "Rs 10.00 debited from A/c XX1 on 05-03-26 to SHOP. Ref 3\n\n"
        "Rs 10.00 debited from A/c XX1 on 30-03-26 to SHOP. Ref 4\n\n"
        "Rs 5.00 debited from A/c XX1 on 01-04-26 to RANDOMSTORE. Ref 5"
    )

    response = client.post("/analyze/sms", json={"text": text})

    assert response.status_code == 200
    body = response.json()
    by_merchant = {p["merchant"]: p for p in body["recurring"]}
    assert by_merchant["Netflix"]["active"] is False
    assert by_merchant["Shop"]["active"] is True
    from decimal import Decimal

    assert Decimal(body["total_annual_cost"]) == Decimal("120.00")
