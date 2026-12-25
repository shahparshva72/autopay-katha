# Autopay Katha

Autopay Katha reads bank statement PDFs or debit SMS messages, finds recurring payments, shows what they cost each year, and tells users where to cancel each one — it never cancels anything itself.

## Architecture

```mermaid
flowchart LR
    A[Bank statement PDF\nor debit SMS] --> B[Local parsing\nand normalization]
    B --> C[Recurring-payment detection\nand guardrails]
    C --> D[FastAPI tools service]
    D --> E[Web and voice agent apps]
    E --> F[Cancel instructions\nand annual cost report]
    G[Sarvam AI] -. explanation and speech;\nvision and voice planned .-> E
```

## Repository layout

- `core/` — parsing, merchant normalization, recurring-payment detection, and guardrails; no model calls.
- `tools/` — FastAPI service (`/health`, `/analyze/*`, serves the web page) and the Sarvam client.
- `apps/` — agent configuration, web UI, and voice configuration.
- `eval/` — synthetic statement generator and scoring harness.
- `tests/` — pytest tests.

## Setup

```bash
make setup  # uv sync — install uv first if needed: https://docs.astral.sh/uv/
cp .env.example .env
# Add your Sarvam key to .env before running make smoke.
```

Run the API and web page (open <http://localhost:8000>):

```bash
make run
```

API:

- `POST /analyze/statement` — body is the raw statement PDF (`Content-Type: application/pdf`, max 10 MB). For a locked PDF, send its password percent-encoded in the `X-PDF-Password` header; it is never stored or logged.
- `POST /analyze/sms` — JSON `{"text": "<one or more debit SMS>"}`.
- `POST /explain` — JSON `{"language": "<e.g. hi-IN>", "payments": [...]}`; returns a spoken-style summary text and base64 mp3 audio in one of 11 languages. Requires a Sarvam key on the server.

Both return the debits found, each recurring payment (merchant, cadence, amount, annual cost, last charge, charges seen, and `cancellation` — steps and an official-page link for cancelling it), the total annual cost, and `mandate_steps` for checking the payment mandate itself. Interactive docs are at `/docs`.

Run tests:

```bash
make test
```

Run one minimal Sarvam request (uses credits):

```bash
make smoke
```

## Status

| Area | Status |
| --- | --- |
| FastAPI `/health` endpoint | Working, covered by pytest |
| `/analyze/statement` and `/analyze/sms` endpoints | Working, covered by pytest |
| Web UI (upload PDF or paste SMS, see recurring payments) | Working, served at `/` |
| Password-protected PDFs (RC4 and AES) | Working with the PDF password, covered by pytest |
| Scanned PDFs | Not supported yet (no debits found) |
| Repository scaffold | Working |
| Sarvam client and smoke command | Working |
| Text-PDF statement parsing | Working (local, `pypdf`), covered by pytest |
| Debit SMS parsing | Working (local regex), covered by pytest |
| Merchant normalization | Local rules for common subscriptions; Sarvam fallback planned |
| Recurring-payment detection | Weekly/monthly/quarterly/yearly with annual cost, covered by pytest |
| Stopped subscriptions | Reported as "(looks stopped, not in total)" and excluded from the total annual cost |
| Cancellation-location guidance | Working (13 merchants from official pages; others general advice) |
| `/explain` spoken summary | Working (English builtin; other languages via Sarvam chat patterns), covered by pytest |
| Sarvam text-to-speech | Working (`bulbul:v4-flash`, 11 languages) |
| Sarvam Vision integration | Planned |
| Voice Agents integration | Planned |
| Synthetic evaluation harness | Planned |

## Privacy

Statement PDFs and SMS are analyzed locally on this server; nothing leaves it during analysis. Only when you press Explain does `/explain` send the merchant names and amounts shown on screen to Sarvam text-to-speech to create the audio. The chat model that drafts non-English sentence patterns receives only fixed English sentence patterns — never user data. There is no Vision integration yet, so no screenshots or images go anywhere. Do not commit real bank statements, SMS exports, PDFs, databases, or API keys.

## Sarvam development rule

Before writing or changing code that calls Sarvam AI, read <https://docs.sarvam.ai/api/developer-tools/build-with-ai.md> and follow its “Instructions for AI agents”. Look up every endpoint, parameter, and model ID in the docs instead of relying on memory. Use the official `sarvamai` SDK and read the key from `SARVAM_API_KEY`.
