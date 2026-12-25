from fastapi.testclient import TestClient
from fpdf import FPDF
from fpdf.enums import EncryptionMethod

import tools.main
from tools.main import app

client = TestClient(app)

SMS = """Rs 199.00 debited from A/c XX1234 on 05-01-26 to NETFLIX. Ref 123
Rs 199.00 debited from A/c XX1234 on 05-02-26 to NETFLIX. Ref 456
Rs 119.00 debited from A/c XX1234 on 06-01-26 to SPOTIFY. Ref 789"""

STATEMENT = """Opening Balance 1,50,000.00
05/01/2026 NACH-DR-NETFLIX 199.00 1,49,801.00
05/02/2026 NACH-DR-NETFLIX 199.00 1,49,602.00
05/03/2026 NACH-DR-NETFLIX 199.00 1,49,403.00"""


def _pdf(lines: str, user_password: str | None = None) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in lines.splitlines():
        pdf.cell(text=line, new_x="LMARGIN", new_y="NEXT")
    if user_password:
        pdf.set_encryption(owner_password="owner", user_password=user_password, encryption_method=EncryptionMethod.RC4)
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
            }
        ],
        "total_annual_cost": "2388.00",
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


def test_analyze_statement_rejects_password_protected_pdf() -> None:
    response = client.post(
        "/analyze/statement", content=_pdf(STATEMENT, user_password="secret"), headers={"Content-Type": "application/pdf"}
    )

    assert response.status_code == 400
    assert "Password-protected" in response.json()["detail"]


def test_analyze_statement_rejects_large_pdf(monkeypatch) -> None:
    monkeypatch.setattr(tools.main, "MAX_PDF_BYTES", 100)

    response = client.post(
        "/analyze/statement", content=_pdf(STATEMENT), headers={"Content-Type": "application/pdf"}
    )

    assert response.status_code == 413


def test_analyze_statement_rejects_aes_encrypted_pdf_as_password_protected(monkeypatch) -> None:
    import pypdf
    from pypdf.errors import DependencyError

    def aes_reader(*args, **kwargs):
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")

    monkeypatch.setattr(pypdf, "PdfReader", aes_reader)

    response = client.post("/analyze/statement", content=_pdf(STATEMENT), headers={"Content-Type": "application/pdf"})

    assert response.status_code == 400
    assert "Password-protected" in response.json()["detail"]


def test_analyze_sms_rejects_large_body(monkeypatch) -> None:
    monkeypatch.setattr(tools.main, "MAX_SMS_BYTES", 100)

    response = client.post("/analyze/sms", json={"text": SMS})

    assert response.status_code == 413


def test_analyze_sms_rejects_invalid_json() -> None:
    response = client.post("/analyze/sms", content=b"not json", headers={"Content-Type": "application/json"})

    assert response.status_code == 422
