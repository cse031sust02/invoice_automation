from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    UNAUTHORIZED = "UNAUTHORIZED"
    PARTNER_NOT_FOUND = "PARTNER_NOT_FOUND"
    UNKNOWN_TAX_CODE = "UNKNOWN_TAX_CODE"
    DUE_DATE_BEFORE_ISSUE_DATE = "DUE_DATE_BEFORE_ISSUE_DATE"
    DUPLICATE_INVOICE = "DUPLICATE_INVOICE"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    UNKNOWN = "UNKNOWN"

    @classmethod
    def parse(cls, value: Any) -> "ErrorCode":
        try:
            return cls(value)
        except ValueError:
            return cls.UNKNOWN


class AccountingError(Exception):
    """Base class for every failure talking to the accounting API."""


class AccountingRejected(AccountingError):
    """The API answered and refused the request."""

    def __init__(
        self, code: ErrorCode, message: str, details: Any, http_status: int, raw_code=None
    ):
        self.code = code
        self.message = message
        self.details = details
        self.http_status = http_status
        self.raw_code = raw_code if raw_code is not None else str(code)
        super().__init__(f"{self.raw_code} ({http_status}): {message}")


class AccountingTimeout(AccountingError):
    """No answer. For a POST the outcome is unknown: check GET /invoices before retrying."""


class AccountingUnavailable(AccountingError):
    """The API could not be reached or answered with something other than its envelope."""
