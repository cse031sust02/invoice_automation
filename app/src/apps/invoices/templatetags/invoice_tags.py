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
