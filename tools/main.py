import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError
from pypdf.errors import DependencyError, PdfReadError

from core.cancellation import MANDATE_STEPS
from core.detection import detect_recurring_payments
from core.models import RecurringPayment, Transaction
from core.parsing import EncryptedPdfError, parse_debit_sms, parse_statement_pdf

WEB_INDEX = Path(__file__).resolve().parent.parent / "apps" / "web" / "index.html"
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_SMS_CHARS = 200_000
MAX_PDF_PASSWORD_CHARS = 1024
MAX_SMS_BYTES = 1024 * 1024

logger = logging.getLogger(__name__)

app = FastAPI(title="Autopay Katha Tools")


class SmsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SMS_CHARS)


class AnalysisResponse(BaseModel):
    debits_found: int
    first_debit_on: date | None
    last_debit_on: date | None
    recurring: list[RecurringPayment]
    total_annual_cost: Decimal
    mandate_steps: list[str]


def _analyze(transactions: list[Transaction]) -> AnalysisResponse:
    recurring = detect_recurring_payments(transactions)
    dates = [t.occurred_on for t in transactions]
    return AnalysisResponse(
        debits_found=len(transactions),
        first_debit_on=min(dates, default=None),
        last_debit_on=max(dates, default=None),
        recurring=recurring,
        total_annual_cost=sum((p.annual_cost for p in recurring if p.active), Decimal("0.00")),
        mandate_steps=list(MANDATE_STEPS),
    )


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB_INDEX)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


async def _read_body(request: Request, max_bytes: int, too_large: str) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > max_bytes:
            raise HTTPException(413, too_large)
    return bytes(body)


@app.post(
    "/analyze/sms",
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": SmsRequest.model_json_schema()}}}
    },
)
async def analyze_sms(request: Request) -> AnalysisResponse:
    body = await _read_body(request, MAX_SMS_BYTES, "SMS text is too long")
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, "Body must be UTF-8") from None
    try:
        sms = SmsRequest.model_validate_json(body)
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_url=False, include_context=False)) from error
    return await run_in_threadpool(lambda: _analyze(parse_debit_sms(sms.text)))


@app.post(
    "/analyze/statement",
    openapi_extra={"requestBody": {"required": True, "content": {"application/pdf": {}}}},
)
async def analyze_statement(
    request: Request,
    pdf_password: str = Header("", alias="X-PDF-Password"),
) -> AnalysisResponse:
    """Body is the raw PDF bytes (Content-Type: application/pdf).

    For a locked PDF, send its password percent-encoded (UTF-8) in the X-PDF-Password header.
    The password is only used to open the file; it is never stored or logged.
    """
    if len(pdf_password) > MAX_PDF_PASSWORD_CHARS:
        raise HTTPException(400, "PDF password is too long")
    pdf = await _read_body(request, MAX_PDF_BYTES, f"PDF is larger than {MAX_PDF_BYTES // (1024 * 1024)} MB")
    if not pdf.startswith(b"%PDF"):
        raise HTTPException(400, "Upload a PDF file")
    try:
        transactions = await run_in_threadpool(parse_statement_pdf, pdf, unquote(pdf_password))
    except EncryptedPdfError:
        if pdf_password:
            raise HTTPException(400, "Wrong PDF password")
        raise HTTPException(400, "This PDF is password-protected; enter its password and try again")
    except (PdfReadError, DependencyError):
        raise HTTPException(400, "Couldn't read this PDF")
    except Exception as error:
        logger.warning("PDF parsing failed with %s", type(error).__name__)
        raise HTTPException(400, "Couldn't read this PDF") from None
    return await run_in_threadpool(_analyze, transactions)
