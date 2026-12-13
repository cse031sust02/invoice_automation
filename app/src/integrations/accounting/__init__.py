"""Client for the accounting system's API. The only code that talks to it."""

from integrations.accounting.client import AccountingClient, get_client
from integrations.accounting.errors import (
    AccountingError,
    AccountingRejected,
    AccountingTimeout,
    AccountingUnavailable,
    ErrorCode,
)
from integrations.accounting.types import (
    InvoiceLine,
    InvoicePayload,
    Partner,
    RegisteredInvoice,
    TaxCode,
)

__all__ = [
    "AccountingClient",
    "AccountingError",
    "AccountingRejected",
    "AccountingTimeout",
    "AccountingUnavailable",
    "ErrorCode",
    "InvoiceLine",
    "InvoicePayload",
    "Partner",
    "RegisteredInvoice",
    "TaxCode",
    "get_client",
]
