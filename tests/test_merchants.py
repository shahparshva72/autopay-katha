import pytest

from core.merchants import normalize_merchant_descriptor


@pytest.mark.parametrize(
    ("descriptor", "expected"),
    [
        ("NACH/ECS - SPOTIFY", "Spotify"),
        ("UPI/512345678901/netflix@ybl/Netflix Entertainment", "Netflix"),
        ("ACH D- TP ACH AMAZON PRIME-1234567", "Amazon Prime"),
        ("POS 4123XXXX1234 ZEE5 SUBSCRIPTION", "ZEE5"),
        ("apple.com/bill", "Apple"),
        ("BIL/ONL/000123/Tata Play Ltd", "Tata Play"),
        ("PINEAPPLE CAFE", "Pineapple Cafe"),
        ("123/456", "Unknown"),
    ],
)
def test_normalize_merchant_descriptor(descriptor: str, expected: str) -> None:
    assert normalize_merchant_descriptor(descriptor) == expected
