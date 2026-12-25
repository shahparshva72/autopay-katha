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


@pytest.mark.parametrize(
    ("descriptor", "expected"),
    [
        ("MICROSOFTWARE SHOP", "Microsoftware Shop"),
        ("APPLECOMPUTERS", "Applecomputers"),
        ("ZOMATO GOLDEN TEMPLE", "Zomato Golden Temple"),
        ("CULTFITNESS", "Cultfitness"),
        ("GOOGLEONEX", "Googleonex"),
        ("SONYLIVESHOW", "Sonyliveshow"),
    ],
)
def test_does_not_map_prefix_collisions(descriptor: str, expected: str) -> None:
    assert normalize_merchant_descriptor(descriptor) == expected


@pytest.mark.parametrize(
    "descriptor",
    ["NETFLIXCOM", "NETFLIX123", "APPLECOMBILL", "APPLE.COM/BILL", "JIOHOTSTAR", "NETFLIX@icici"],
)
def test_still_maps_legitimate_suffixed_descriptors(descriptor: str) -> None:
    assert normalize_merchant_descriptor(descriptor) in {
        "Netflix", "Apple", "JioHotstar",
    }


def test_suffix_regex_is_not_catastrophic() -> None:
    import time

    descriptor = "NETFLIX" + "COM" * 33000
    start = time.perf_counter()
    normalize_merchant_descriptor(descriptor)
    assert time.perf_counter() - start < 1.0
