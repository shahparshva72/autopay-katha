from core.cancellation import GENERAL_GUIDE, GUIDES, get_cancellation_guide
from core.merchants import KNOWN_MERCHANTS

UNOFFICIAL = {"JioHotstar", "Swiggy One", "Zomato Gold"}


def test_known_merchants_with_official_pages_have_verified_guides() -> None:
    for merchant in KNOWN_MERCHANTS:
        if merchant in UNOFFICIAL:
            continue
        guide = get_cancellation_guide(merchant)
        assert guide.verified, merchant
        assert guide.url is not None and guide.url.startswith("https://"), merchant
        assert guide.steps, merchant


def test_unofficial_merchants_get_general_guide() -> None:
    for merchant in UNOFFICIAL:
        assert get_cancellation_guide(merchant) is GENERAL_GUIDE
        assert get_cancellation_guide(merchant).verified is False
        assert get_cancellation_guide(merchant).url is None


def test_unknown_merchant_gets_general_guide() -> None:
    guide = get_cancellation_guide("No Such Merchant")
    assert guide is GENERAL_GUIDE
    assert guide.verified is False
    assert guide.url is None


def test_every_guide_key_is_a_known_merchant() -> None:
    for key in GUIDES:
        assert key in KNOWN_MERCHANTS, key
