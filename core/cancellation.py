"""Where a user can cancel a recurring payment.

Information only: nothing here performs a cancellation. Steps are written from
each provider's official page (the guide's `url`), checked on 2026-12-25.
Merchants without a readable official page get general advice with verified=False.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CancellationGuide:
    steps: tuple[str, ...]
    url: str | None = None
    verified: bool = True


_APP_STORE = "If Apple or Google Play bills you, cancel in that store's subscriptions instead."

GUIDES: dict[str, CancellationGuide] = {
    "Netflix": CancellationGuide(
        (
            "Sign in at netflix.com/cancelplan, select Cancel, then Finish Cancellation.",
            "If there is no cancel option, cancel with the partner that bills you (see your Account page).",
        ),
        "https://help.netflix.com/en/node/407",
    ),
    "Spotify": CancellationGuide(
        (
            "On your Spotify account page, open Manage your plan and select Cancel subscription.",
            "If a partner such as your phone provider bills you, cancel with that partner.",
        ),
        "https://support.spotify.com/us/article/cancel-premium/",
    ),
    "Amazon Prime": CancellationGuide(
        (
            "Open your Amazon Prime membership page, select End membership and follow the instructions.",
            "If you joined through Google Play, manage it in Google Play subscriptions.",
        ),
        "https://www.amazon.in/gp/help/customer/display.html?nodeId=GTJQ7QZY7QL2HK4Y",
    ),
    "YouTube Premium": CancellationGuide(
        ("Go to youtube.com/paid_memberships, click Manage membership, then Deactivate, and confirm.", _APP_STORE),
        "https://support.google.com/youtube/answer/6308278",
    ),
    "SonyLIV": CancellationGuide(
        (
            "If you paid by card, UPI or wallet, open My Purchases on SonyLIV and click Cancel.",
            _APP_STORE,
        ),
        "https://help.sonyliv.com/categories/cat-subscription/articles/how-can-i-cancel-my-subscription",
    ),
    "ZEE5": CancellationGuide(
        (
            "On the ZEE5 website: Profile > Control Center > Account Management > My Subscription > Cancel Renewal.",
            _APP_STORE,
        ),
        "https://helpcenter.zee5.com/portal/en/kb/articles/how-do-i-cancel-auto-renewal-of-my-subscription",
    ),
    "Apple": CancellationGuide(
        (
            "On your iPhone or iPad, open Settings, tap your name, then Subscriptions.",
            "Tap the subscription, then Cancel Subscription.",
        ),
        "https://support.apple.com/en-us/118428",
    ),
    "Google One": CancellationGuide(
        ("Open Google One, go to Settings and select Cancel membership.", _APP_STORE),
        "https://support.google.com/googleone/answer/9056360",
    ),
    "Cult.fit": CancellationGuide(
        (
            "For a monthly subscription, cancel it to stop next month's charge.",
            "For help, use Profile > Support in the cult.fit app or website.",
            "If Apple bills you, turn off auto-renewal in your App Store subscriptions.",
        ),
        "https://support.cult.fit/support/solutions/articles/25000017566-how-can-i-get-a-refund-for-my-cultpass-",
    ),
    "Audible": CancellationGuide(
        (
            "Turn off recurring payments in your Audible.in account settings, or contact Audible support.",
            "If you joined through the Android app, check Google Play subscriptions.",
        ),
        "https://www.audible.in/legal/recurring-payment-terms",
    ),
    "LinkedIn Premium": CancellationGuide(
        (
            "Click Me > Premium features > Manage subscription, then cancel under Purchases.",
            "Cancel at least one day before your billing date.",
            "If you bought it through Apple, cancel from the LinkedIn app on your Apple device.",
        ),
        "https://www.linkedin.com/help/linkedin/answer/a545578",
    ),
    "Microsoft 365": CancellationGuide(
        (
            "Sign in at account.microsoft.com/services/microsoft365 and select Cancel subscription.",
            "If an app store or retailer bills you, cancel with them.",
        ),
        "https://support.microsoft.com/en-us/accounts-billing/subscriptions/cancel-a-microsoft-365-subscription",
    ),
    "ChatGPT Plus": CancellationGuide(
        ("On chatgpt.com, open Settings > Billing and select Cancel under Cancel plan.", _APP_STORE),
        "https://help.openai.com/en/articles/7232927-canceling-your-chatgpt-subscription",
    ),
}

GENERAL_GUIDE = CancellationGuide(
    (
        "Check the membership or subscription settings in the provider's app or website, or contact its support.",
        _APP_STORE,
    ),
    verified=False,
)

# NPCI UPI AutoPay and the RBI Digital Payments E-mandate Framework, 2026.
MANDATE_STEPS: tuple[str, ...] = (
    "UPI AutoPay: open the AutoPay or mandates section of your UPI app to pause or revoke it.",
    "Card e-mandate: your card issuer must let you withdraw it at any time.",
    "Stopping a mandate stops that payment route. It may not end your plan or dues with the provider.",
)


def get_cancellation_guide(merchant: str) -> CancellationGuide:
    return GUIDES.get(merchant, GENERAL_GUIDE)
