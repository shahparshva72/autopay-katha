import base64
import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

import tools.main
from core.explain import ENGLISH, PATTERNS, SpokenPayment, build_text, parse_patterns, rupees
from tools.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_explain_state():
    tools.main._credit_guard._times.clear()
    tools.main._pattern_cache.clear()
    tools.main._audio_cache.clear()
    yield
    tools.main._credit_guard._times.clear()
    tools.main._pattern_cache.clear()
    tools.main._audio_cache.clear()


def good_reply() -> str:
    data = {}
    for key, required in PATTERNS.items():
        sentence = "una frase"
        for placeholder in sorted(required):
            sentence += " {" + placeholder + "}"
        data[key] = sentence
    return json.dumps(data, ensure_ascii=False)


def test_parse_patterns_accepts_good_reply_with_code_fences() -> None:
    reply = "```json\n" + good_reply() + "\n```"
    assert parse_patterns(reply) is not None


def test_parse_patterns_rejects_bad_replies() -> None:
    good = json.loads(good_reply())

    missing = dict(good)
    missing["item"] = "sin placeholders"
    assert parse_patterns(json.dumps(missing)) is None

    duplicated = dict(good)
    duplicated["stopped"] = "{merchant} y {merchant}"
    assert parse_patterns(json.dumps(duplicated)) is None

    extra_placeholder = dict(good)
    extra_placeholder["stopped"] = "{merchant} {count}"
    assert parse_patterns(json.dumps(extra_placeholder)) is None

    digits = dict(good)
    digits["none"] = "hay 2 pagos"
    assert parse_patterns(json.dumps(digits)) is None

    devanagari = dict(good)
    devanagari["none"] = "२३०"
    assert parse_patterns(json.dumps(devanagari)) is None

    spec = dict(good)
    spec["intro"] = "{count:>999999999} {total_year} {total_month}"
    assert parse_patterns(json.dumps(spec)) is None

    attribute = dict(good)
    attribute["item"] = "{merchant.__class__} {amount} {cadence} {annual}"
    assert parse_patterns(json.dumps(attribute)) is None

    extra_key = dict(good)
    extra_key["bonus"] = "mas"
    assert parse_patterns(json.dumps(extra_key)) is None

    assert parse_patterns("this is not json") is None
    assert parse_patterns("[1, 2, 3]") is None


def test_rupees_formatting() -> None:
    assert rupees(Decimal("1234567.5")) == "₹12,34,567.50"
    assert rupees(Decimal("199")) == "₹199"


def payment(active: bool = True, merchant: str = "Netflix") -> SpokenPayment:
    return SpokenPayment(merchant, "monthly", Decimal("199"), Decimal("2388"), active)


def test_build_text_excludes_stopped_from_total() -> None:
    payments = [payment(), payment(active=False, merchant="ZEE5")]
    text = build_text(ENGLISH, payments)
    assert "₹2,388 a year" in text
    assert "₹4,776" not in text
    assert "ZEE5 looks stopped" in text


def test_build_text_stays_within_limit() -> None:
    payments = [payment(merchant=f"Shop{i}") for i in range(30)] + [payment(active=False, merchant=f"Old{i}") for i in range(10)]
    text = build_text(ENGLISH, payments)
    assert len(text) <= 2500
    assert "The rest are listed on the screen." in text


PAYLOAD = {
    "language": "en-IN",
    "payments": [
        {"merchant": "Netflix", "cadence": "monthly", "amount": "199", "annual_cost": "2388", "active": True},
        {"merchant": "ZEE5", "cadence": "monthly", "amount": "299", "annual_cost": "3588", "active": False},
    ],
}


def mock_speak(monkeypatch) -> None:
    monkeypatch.setattr(tools.main, "speak", lambda text, code, speaker: base64.b64encode(b"mp3").decode())


def test_explain_success_english(monkeypatch) -> None:
    mock_speak(monkeypatch)
    response = client.post("/explain", json=PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert body["language"] == "en-IN"
    assert body["wording"] == "builtin"
    assert "Netflix" in body["text"]
    assert "ZEE5 looks stopped" in body["text"]
    assert base64.b64decode(body["audio"]) == b"mp3"


def test_explain_requires_json_content_type() -> None:
    response = client.post("/explain", content=json.dumps(PAYLOAD), headers={"Content-Type": "text/plain"})
    assert response.status_code == 415


def test_explain_rejects_bad_merchant() -> None:
    bad = json.loads(json.dumps(PAYLOAD))
    bad["payments"][0]["merchant"] = "evil<script>"
    assert client.post("/explain", json=bad).status_code == 422
    bad["payments"][0]["merchant"] = "x" * 61
    assert client.post("/explain", json=bad).status_code == 422
    bad["payments"][0]["merchant"] = "Netflix"
    bad["payments"][0]["amount"] = "-5"
    assert client.post("/explain", json=bad).status_code == 422
    bad["payments"][0]["amount"] = "199"
    bad["payments"][0]["unexpected"] = 1
    assert client.post("/explain", json=bad).status_code == 422
    bad = json.loads(json.dumps(PAYLOAD))
    bad["language"] = "xx-IN"
    assert client.post("/explain", json=bad).status_code == 422


def test_explain_chat_failure_falls_back_for_hindi(monkeypatch) -> None:
    mock_speak(monkeypatch)

    def failing_chat(prompt, max_tokens):
        raise ValueError("api down")

    monkeypatch.setattr(tools.main, "chat_text", failing_chat)
    payload = dict(PAYLOAD, language="hi-IN")
    response = client.post("/explain", json=payload)
    assert response.status_code == 200
    assert response.json()["wording"] == "builtin"


def test_explain_chat_failure_is_502_for_tamil(monkeypatch) -> None:
    mock_speak(monkeypatch)
    monkeypatch.setattr(tools.main, "chat_text", lambda *a: "garbage, no json")
    payload = dict(PAYLOAD, language="ta-IN")
    response = client.post("/explain", json=payload)
    assert response.status_code == 502
    assert "summary in that language" in response.json()["detail"]


def test_explain_503_when_key_missing(monkeypatch) -> None:
    def no_key(text, code, speaker):
        raise RuntimeError("SARVAM_API_KEY is not set")

    monkeypatch.setattr(tools.main, "speak", no_key)
    response = client.post("/explain", json=PAYLOAD)
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


def test_explain_402_message(monkeypatch) -> None:
    class CreditsError(Exception):
        status_code = 402

    def credits_out(text, code, speaker):
        raise CreditsError("payment required")

    monkeypatch.setattr(tools.main, "speak", credits_out)
    response = client.post("/explain", json=PAYLOAD)
    assert response.status_code == 502
    assert response.json()["detail"] == "Sarvam credits are used up"


def test_explain_rate_limit(monkeypatch) -> None:
    mock_speak(monkeypatch)
    monkeypatch.setattr(tools.main, "CREDIT_MAX_CALLS", 1)
    first = client.post("/explain", json=PAYLOAD)
    assert first.status_code == 200
    different = json.loads(json.dumps(PAYLOAD))
    different["payments"][0]["merchant"] = "Spotify"
    response = client.post("/explain", json=different)
    assert response.status_code == 429
    assert "Too many requests" in response.json()["detail"]


def test_explain_cache_hit_does_not_call_again(monkeypatch) -> None:
    calls = []

    def counting_speak(text, code, speaker):
        calls.append(text)
        return base64.b64encode(b"mp3").decode()

    monkeypatch.setattr(tools.main, "speak", counting_speak)
    assert client.post("/explain", json=PAYLOAD).status_code == 200
    assert client.post("/explain", json=PAYLOAD).status_code == 200
    assert len(calls) == 1


def test_explain_successful_chat_is_cached(monkeypatch) -> None:
    mock_speak(monkeypatch)
    chat_calls = []

    def fake_chat(prompt, max_tokens):
        chat_calls.append(prompt)
        return good_reply()

    monkeypatch.setattr(tools.main, "chat_text", fake_chat)
    payload = dict(PAYLOAD, language="ta-IN")
    first = client.post("/explain", json=payload)
    assert first.status_code == 200
    assert first.json()["wording"] == "sarvam"
    different = json.loads(json.dumps(payload))
    different["payments"][0]["merchant"] = "Spotify"
    assert client.post("/explain", json=different).status_code == 200
    assert len(chat_calls) == 1


def test_chat_is_never_given_user_data(monkeypatch) -> None:
    mock_speak(monkeypatch)
    prompts = []

    def fake_chat(prompt, max_tokens):
        prompts.append(prompt)
        return good_reply()

    monkeypatch.setattr(tools.main, "chat_text", fake_chat)
    payload = json.loads(json.dumps(PAYLOAD))
    payload["language"] = "ta-IN"
    payload["payments"][0]["merchant"] = "Ramesh Kumar"
    payload["payments"][0]["amount"] = "98765"
    assert client.post("/explain", json=payload).status_code == 200
    joined = " ".join(prompts)
    assert "Ramesh" not in joined
    assert "98765" not in joined
