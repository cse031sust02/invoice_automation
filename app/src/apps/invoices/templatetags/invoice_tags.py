import json

from django import template

from apps.invoices.models import Status

register = template.Library()

CHIP_CLASS = {
    Status.READY: "ok",
    Status.REGISTERED: "ok",
    Status.NEEDS_REVIEW: "rev",
    Status.CANNOT_REGISTER: "blk",
    Status.READ_FAILED: "blk",
    Status.REJECTED: "muted",
}


@register.filter
def yen(value) -> str:
    if value is None or value == "":
        return "—"
    return f"¥{int(value):,}"


@register.filter
def chip(status: str) -> str:
    return CHIP_CLASS.get(status, "busy")


@register.filter
def preview_kind(filename: str) -> str:
    return "pdf" if filename.lower().endswith(".pdf") else "image"


@register.inclusion_tag("invoices/_file_link.html")
def file_link(invoice):
    """A file name that previews the invoice on hover and opens it on click."""
    return {"invoice": invoice, "kind": preview_kind(invoice.original_filename)}


@register.filter
def json_attr(value) -> str:
    """JSON for a data-* attribute; the template's autoescaping makes it attribute-safe."""
    return json.dumps(value, ensure_ascii=False)


@register.filter
def signed_yen(value) -> str:
    """+¥1 / −¥1, for differences."""
    if value is None or value == "":
        return "—"
    value = int(value)
    return f"{'+' if value > 0 else '−' if value < 0 else ''}¥{abs(value):,}"


@register.filter
def json_pretty(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


@register.filter
def get(mapping, key):
    """{{ dict|get:key }}: a lookup with a variable key."""
    return (mapping or {}).get(key)


@register.filter
def index(sequence, i):
    try:
        return sequence[i]
    except (IndexError, TypeError):
        return None


@register.filter
def tax_rate(code) -> str:
    return {"T10": "10%", "T08": "8%"}.get(code, code or "—")
