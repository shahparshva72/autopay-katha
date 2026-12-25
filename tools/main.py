import logging
import threading
import time
from collections import OrderedDict, deque
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pypdf.errors import DependencyError, PdfReadError

from core.cancellation import MANDATE_STEPS
from core.detection import detect_recurring_payments
from core.explain import BUILTIN, ENGLISH, LANGUAGES, SpokenPayment, build_text, parse_patterns, pattern_prompt
from core.models import RecurringPayment, Transaction
from core.parsing import EncryptedPdfError, parse_debit_sms, parse_statement_pdf
from tools.sarvam_client import chat_text, speak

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


MAX_EXPLAIN_BYTES = 64 * 1024
MAX_EXPLAIN_AMOUNT = Decimal("100000000000")
MERCHANT_PATTERN = r"^[A-Za-z0-9 .&+'-]{1,60}$"
CREDIT_WINDOW_SECONDS = 600
CREDIT_MAX_CALLS = 30
AUDIO_CACHE_SIZE = 32


class ExplainPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merchant: str = Field(pattern=MERCHANT_PATTERN)
    cadence: Literal["weekly", "monthly", "quarterly", "yearly"]
    amount: Decimal = Field(gt=0, le=MAX_EXPLAIN_AMOUNT, allow_inf_nan=False)
    annual_cost: Decimal = Field(gt=0, le=MAX_EXPLAIN_AMOUNT, allow_inf_nan=False)
    active: bool


class ExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str
    payments: list[ExplainPayment] = Field(max_length=100)

    @field_validator("language")
    @classmethod
    def _known_language(cls, value: str) -> str:
        if value not in LANGUAGES:
            raise ValueError("unsupported language")
        return value


class ExplainResponse(BaseModel):
    language: str
    text: str
    audio: str
    wording: str


class _CreditGuard:
    """In-process sliding window over Sarvam API calls."""

    def __init__(self) -> None:
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> bool:
        with self._lock:
            now = time.monotonic()
            while self._times and now - self._times[0] > CREDIT_WINDOW_SECONDS:
                self._times.popleft()
            if len(self._times) >= CREDIT_MAX_CALLS:
                return False
            self._times.append(now)
            return True


_credit_guard = _CreditGuard()
_pattern_cache: dict[str, dict[str, str]] = {}
_pattern_lock = threading.Lock()
_audio_cache: OrderedDict[tuple[str, str], str] = OrderedDict()
_audio_lock = threading.Lock()


def _cached_audio(key: tuple[str, str]) -> str | None:
    with _audio_lock:
        audio = _audio_cache.get(key)
        if audio is not None:
            _audio_cache.move_to_end(key)
        return audio


def _store_audio(key: tuple[str, str], audio: str) -> None:
    with _audio_lock:
        _audio_cache[key] = audio
        _audio_cache.move_to_end(key)
        while len(_audio_cache) > AUDIO_CACHE_SIZE:
            _audio_cache.popitem(last=False)


def _patterns_for(code: str) -> tuple[dict[str, str], str]:
    if code == "en-IN":
        return ENGLISH, "builtin"
    with _pattern_lock:
        cached = _pattern_cache.get(code)
    if cached is not None:
        return cached, "sarvam"
    patterns = None
    try:
        if not _credit_guard.acquire():
            raise HTTPException(429, "Too many requests; try again in a few minutes")
        patterns = parse_patterns(chat_text(pattern_prompt(code), 1500))
    except HTTPException:
        raise
    except RuntimeError:
        raise HTTPException(503, "Sarvam is not configured on this server") from None
    except Exception as error:
        logger.warning(
            "pattern chat failed with %s status=%s", type(error).__name__, getattr(error, "status_code", None)
        )
    if patterns is not None:
        with _pattern_lock:
            _pattern_cache[code] = patterns
        return patterns, "sarvam"
    if code in BUILTIN:
        return BUILTIN[code], "builtin"
    raise HTTPException(502, "Couldn't write the summary in that language")


def _explain(request: ExplainRequest) -> ExplainResponse:
    code = request.language
    payments = [
        SpokenPayment(
            merchant=p.merchant, cadence=p.cadence, amount=p.amount, annual_cost=p.annual_cost, active=p.active
        )
        for p in request.payments
    ]
    patterns, wording = _patterns_for(code)
    text = build_text(patterns, payments)
    key = (code, text)
    audio = _cached_audio(key)
    if audio is None:
        if not _credit_guard.acquire():
            raise HTTPException(429, "Too many requests; try again in a few minutes")
        try:
            audio = speak(text, code, LANGUAGES[code].speaker)
        except RuntimeError:
            raise HTTPException(503, "Sarvam is not configured on this server") from None
        except Exception as error:
            status_code = getattr(error, "status_code", None)
            logger.warning("speech failed with %s status=%s", type(error).__name__, status_code)
            if status_code == 402:
                raise HTTPException(502, "Sarvam credits are used up") from None
            raise HTTPException(502, "Couldn't create audio right now") from None
        _store_audio(key, audio)
    return ExplainResponse(language=code, text=text, audio=audio, wording=wording)


@app.post("/explain")
async def explain(request: Request) -> ExplainResponse:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(415, "Send JSON with Content-Type: application/json")
    body = await _read_body(request, MAX_EXPLAIN_BYTES, "Request is too large")
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, "Body must be UTF-8") from None
    try:
        parsed = ExplainRequest.model_validate_json(body)
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_url=False, include_context=False)) from error
    return await run_in_threadpool(_explain, parsed)
