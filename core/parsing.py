"""Input parsing boundary.

Implementations must parse text locally before any merchant descriptors, dates,
or amounts are sent to Sarvam-powered features.
"""


def parse_statement_pdf() -> None:
    raise NotImplementedError("PDF parsing is planned but not implemented")


def parse_debit_sms() -> None:
    raise NotImplementedError("SMS parsing is planned but not implemented")
