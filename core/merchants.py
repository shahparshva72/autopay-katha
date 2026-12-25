"""Merchant descriptor normalization.

Rule-based and local: strips payment-rail noise (UPI, NACH, reference numbers)
from bank descriptors and maps well-known subscription merchants to one name.
"""

import re

KNOWN_MERCHANTS: dict[str, tuple[str, ...]] = {
    "Netflix": ("NETFLIX",),
    "Spotify": ("SPOTIFY",),
    "Amazon Prime": ("AMAZON PRIME", "AMAZONPRIME", "AMZNPRIME", "PRIME VIDEO", "PRIMEVIDEO"),
    "YouTube Premium": ("YOUTUBE", "YOUTUBEPREMIUM"),
    "JioHotstar": ("HOTSTAR", "JIOHOTSTAR"),
    "SonyLIV": ("SONYLIV",),
    "ZEE5": ("ZEE5",),
    "Apple": ("APPLE COM", "APPLE SERVICES", "APPLECOM", "ITUNES"),
    "Google One": ("GOOGLE ONE", "GOOGLEONE"),
    "Swiggy One": ("SWIGGY ONE", "SWIGGYONE"),
    "Zomato Gold": ("ZOMATO GOLD",),
    "Cult.fit": ("CULTFIT", "CULT FIT", "CUREFIT"),
    "Audible": ("AUDIBLE",),
    "LinkedIn Premium": ("LINKEDIN",),
    "Microsoft 365": ("MICROSOFT", "MSFT"),
    "ChatGPT Plus": ("OPENAI", "CHATGPT"),
}

_RAIL_TOKENS = {
    "UPI", "NACH", "ACH", "ECS", "DR", "CR", "POS", "SI", "MANDATE", "EMANDATE",
    "IMPS", "NEFT", "RTGS", "BIL", "ONL", "BILLPAY", "AUTOPAY", "AUTO", "PAY",
    "PAYMENT", "DEBIT", "TXN", "REF", "VPA", "TO", "VIA", "MB", "IB", "INR", "RS",
    "E", "THE", "PVT", "PRIVATE", "LTD", "LIMITED", "INDIA", "IN", "COM", "WWW",
}


def _collapse(descriptor: str) -> str:
    text = re.sub(r"@[A-Z0-9.]+", "", descriptor.upper())
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", text).split())


def _is_noise(token: str) -> bool:
    return token in _RAIL_TOKENS or sum(c.isdigit() for c in token) >= 3


def normalize_merchant_descriptor(descriptor: str) -> str:
    collapsed = _collapse(descriptor)
    for name, patterns in KNOWN_MERCHANTS.items():
        if any(re.search(r"\b" + re.escape(p) + r"(?:COM|INDIA|IN|BILL)*\d*\b", collapsed) for p in patterns):
            return name
    tokens = [t for t in collapsed.split() if not _is_noise(t)]
    if not tokens:
        return "Unknown"
    return " ".join(t.capitalize() for t in tokens[:3])
