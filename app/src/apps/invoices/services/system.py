from apps.invoices import selectors
from integrations.accounting import get_client


def system_status() -> dict[str, str]:
    """State of the database and the accounting API, for the health endpoint."""
    database_ok = selectors.database_is_up()
    accounting_ok = get_client().health()
    return {
        "status": "ok" if database_ok else "error",
        "database": "ok" if database_ok else "error",
        "accounting_api": "ok" if accounting_ok else "down",
    }
