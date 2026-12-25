"""Product guardrails.

Autopay Katha may explain where a user can cancel a payment, but it must never
cancel or attempt to cancel a payment on the user's behalf.
"""


def assert_read_only_action(action: str) -> None:
    if action.strip().lower() in {"cancel", "cancellation", "unsubscribe"}:
        raise ValueError("Autopay Katha never performs cancellation actions")
