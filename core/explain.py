"""Spoken summary of recurring payments.

A chat model may write sentence patterns with {placeholders}; it never sees the
user's data. Patterns are checked here and filled in locally, so merchant names
and amounts cannot be altered by the model. No model calls in this module.
"""

import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from string import Formatter


@dataclass(frozen=True)
class Language:
    name: str
    speaker: str


LANGUAGES: dict[str, Language] = {
    "hi-IN": Language("Hindi", "simran_hi_assistant"),
    "en-IN": Language("English", "simran_en_customer"),
    "bn-IN": Language("Bengali", "roopa_bn_conversational"),
    "ta-IN": Language("Tamil", "nila_ta_customer"),
    "te-IN": Language("Telugu", "bindu_te_customer"),
    "mr-IN": Language("Marathi", "ishita_mr_conversational"),
    "gu-IN": Language("Gujarati", "pooja_gu_customer"),
    "kn-IN": Language("Kannada", "sahana_kn_customer"),
    "ml-IN": Language("Malayalam", "anagha_ml_companion"),
    "pa-IN": Language("Punjabi", "anand_pa_customer"),
    "od-IN": Language("Odia", "ashis_or_customer"),
}
MAX_SPOKEN_ACTIVE = 8
MAX_SPOKEN_STOPPED = 3
MAX_TEXT_CHARS = 2500

# pattern name -> placeholders it must contain, each exactly once
PATTERNS: dict[str, frozenset[str]] = {
    "intro": frozenset({"count", "total_year", "total_month"}),
    "item": frozenset({"merchant", "amount", "cadence", "annual"}),
    "stopped": frozenset({"merchant"}),
    "more": frozenset(),
    "none": frozenset(),
    "outro": frozenset(),
    "weekly": frozenset(),
    "monthly": frozenset(),
    "quarterly": frozenset(),
    "yearly": frozenset(),
}

ENGLISH: dict[str, str] = {
    "intro": "Active recurring payments: {count}. Together they cost {total_year} a year, about {total_month} a month.",
    "item": "{merchant}: {amount}, {cadence}. That is {annual} a year.",
    "stopped": "{merchant} looks stopped, so it is not in the total.",
    "more": "The rest are listed on the screen.",
    "none": "No active recurring payments were found.",
    "outro": "To cancel one, open How to cancel on the screen. Autopay Katha never cancels anything for you.",
    "weekly": "every week",
    "monthly": "every month",
    "quarterly": "every three months",
    "yearly": "every year",
}

HINDI: dict[str, str] = {
    "intro": (
        "चालू बार-बार होने वाले भुगतान: {count}. इन पर साल में {total_year}, "
        "यानी महीने में लगभग {total_month} खर्च होते हैं."
    ),
    "item": "{merchant}: {amount}, {cadence}. साल का {annual}.",
    "stopped": "{merchant} बंद हुआ लगता है, इसलिए कुल में नहीं जोड़ा गया.",
    "more": "बाकी भुगतान स्क्रीन पर दिए गए हैं.",
    "none": "कोई चालू बार-बार होने वाला भुगतान नहीं मिला.",
    "outro": "रद्द करने के लिए स्क्रीन पर How to cancel खोलें. Autopay Katha आपकी तरफ़ से कुछ भी रद्द नहीं करता.",
    "weekly": "हर हफ़्ते",
    "monthly": "हर महीने",
    "quarterly": "हर तीन महीने",
    "yearly": "हर साल",
}

BUILTIN: dict[str, dict[str, str]] = {"en-IN": ENGLISH, "hi-IN": HINDI}


def pattern_prompt(language_code: str) -> str:
    return (
        "Translate the string values of this JSON object into simple, natural, spoken "
        f"{LANGUAGES[language_code].name}, "
        "written in its native script. The sentences are read aloud to a person checking their subscriptions.\n"
        "Rules:\n"
        "- Return only the JSON object, with exactly the same keys.\n"
        "- Copy every placeholder in curly braces, such as {merchant}, unchanged and exactly once. "
        "You may move it within its sentence.\n"
        "- Do not add any digits, amounts, names, advice or new sentences.\n"
        "- Keep the words How to cancel and Autopay Katha in English.\n"
        "- The keys weekly, monthly, quarterly and yearly are short phrases meaning how often a payment happens.\n\n"
        + json.dumps(ENGLISH, ensure_ascii=False)
    )


def parse_patterns(reply: str) -> dict[str, str] | None:
    """Return the model's patterns only if every one is safe to fill in."""
    start, end = reply.find("{"), reply.rfind("}")
    try:
        data = json.loads(reply[start : end + 1])
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != set(PATTERNS):
        return None
    for key, required in PATTERNS.items():
        value = data[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 250 or any(c.isnumeric() for c in value):
            return None
        try:
            fields = [
                (name, spec, conversion) for _, name, spec, conversion in Formatter().parse(value) if name is not None
            ]
        except ValueError:
            return None
        if sorted(name for name, _, _ in fields) != sorted(required) or any(spec or conv for _, spec, conv in fields):
            return None
    return data


@dataclass(frozen=True)
class SpokenPayment:
    merchant: str
    cadence: str
    amount: Decimal
    annual_cost: Decimal
    active: bool


def rupees(value: Decimal) -> str:
    """Indian digit grouping; paise only when present."""
    whole, paise = f"{value.quantize(Decimal('0.01'), ROUND_HALF_UP):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return "₹" + (f"{head},{tail}" if head else tail) + ("" if paise == "00" else f".{paise}")


def build_text(patterns: dict[str, str], payments: list[SpokenPayment]) -> str:
    active = sorted((p for p in payments if p.active), key=lambda p: p.annual_cost, reverse=True)
    stopped = [p for p in payments if not p.active]
    total = sum((p.annual_cost for p in active), Decimal("0"))
    if active:
        month = (total / 12).quantize(Decimal("1"), ROUND_HALF_UP)
        sentences = [patterns["intro"].format(count=len(active), total_year=rupees(total), total_month=rupees(month))]
    else:
        sentences = [patterns["none"]]
    sentences += [
        patterns["item"].format(
            merchant=p.merchant, amount=rupees(p.amount), cadence=patterns[p.cadence], annual=rupees(p.annual_cost)
        )
        for p in active[:MAX_SPOKEN_ACTIVE]
    ]
    sentences += [patterns["stopped"].format(merchant=p.merchant) for p in stopped[:MAX_SPOKEN_STOPPED]]
    if len(active) > MAX_SPOKEN_ACTIVE or len(stopped) > MAX_SPOKEN_STOPPED:
        sentences.append(patterns["more"])
    outro = patterns["outro"]
    body = " ".join(sentences)[: MAX_TEXT_CHARS - len(outro) - 1]
    return f"{body} {outro}"
