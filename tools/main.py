from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from pypdf.errors import DependencyError, PdfReadError

from core.detection import detect_recurring_payments
from core.models import RecurringPayment, Transaction
from core.parsing import EncryptedPdfError, parse_debit_sms, parse_statement_pdf

WEB_INDEX = Path(__file__).resolve().parent.parent / "apps" / "web" / "index.html"
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_SMS_CHARS = 200_000

app = FastAPI(title="Autopay Katha Tools")


class SmsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SMS_CHARS)


class AnalysisResponse(BaseModel):
    debits_found: int
    first_debit_on: date | None
    last_debit_on: date | None
    recurring: list[RecurringPayment]
    total_annual_cost: Decimal


def _analyze(transactions: list[Transaction]) -> AnalysisResponse:
    recurring = detect_recurring_payments(transactions)
    dates = [t.occurred_on for t in transactions]
    return AnalysisResponse(
        debits_found=len(transactions),
        first_debit_on=min(dates, default=None),
        last_debit_on=max(dates, default=None),
        recurring=recurring,
        total_annual_cost=sum((p.annual_cost for p in recurring), Decimal("0.00")),
    )


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB_INDEX)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/analyze/sms")
def analyze_sms(request: SmsRequest) -> AnalysisResponse:
    return _analyze(parse_debit_sms(request.text))


@app.post(
    "/analyze/statement",
    openapi_extra={"requestBody": {"required": True, "content": {"application/pdf": {}}}},
)
async def analyze_statement(request: Request) -> AnalysisResponse:
    """Body is the raw PDF bytes (Content-Type: application/pdf)."""
    pdf = bytearray()
    async for chunk in request.stream():
        pdf += chunk
        if len(pdf) > MAX_PDF_BYTES:
            raise HTTPException(413, f"PDF is larger than {MAX_PDF_BYTES // (1024 * 1024)} MB")
    if not pdf.startswith(b"%PDF"):
        raise HTTPException(400, "Upload a PDF file")
    try:
        transactions = await run_in_threadpool(parse_statement_pdf, bytes(pdf))
    except EncryptedPdfError:
        raise HTTPException(400, "Password-protected PDFs aren't supported yet; upload an unlocked copy")
    except (PdfReadError, DependencyError):
        raise HTTPException(400, "Couldn't read this PDF")
    return _analyze(transactions)
