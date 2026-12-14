from django import forms
from django.conf import settings

from apps.invoices.services.intake import is_supported

MAGIC_BYTES = {
    ".pdf": (b"%PDF",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if not data:
            raise forms.ValidationError("Choose at least one invoice file.")
        files = data if isinstance(data, list | tuple) else [data]
        return [super(MultipleFileField, self).clean(f, initial) for f in files]


class UploadForm(forms.Form):
    files = MultipleFileField(required=False)

    def clean_files(self) -> list[tuple[str, bytes]]:
        files = self.cleaned_data["files"]
        if len(files) > settings.UPLOAD_MAX_FILES:
            raise forms.ValidationError(
                f"Upload at most {settings.UPLOAD_MAX_FILES} files at a time."
            )
        max_mb = settings.UPLOAD_MAX_BYTES // (1024 * 1024)
        result, errors = [], []
        for upload in files:
            name = upload.name
            if not is_supported(name):
                errors.append(f"{name}: only PDF, JPG and PNG files are accepted.")
                continue
            if upload.size > settings.UPLOAD_MAX_BYTES:
                errors.append(f"{name}: larger than {max_mb} MB.")
                continue
            content = upload.read()
            suffix = "." + name.rsplit(".", 1)[-1].lower()
            if not content.startswith(MAGIC_BYTES[suffix]):
                errors.append(f"{name}: the file content is not a {suffix[1:].upper()}.")
                continue
            result.append((name, content))
        if errors:
            raise forms.ValidationError(errors)
        return result


# --- Fix an invoice (SPEC-009) ---

TAX_CODES = [("T10", "10%"), ("T08", "8%")]
REGISTRATION_NO = r"^T\d{13}$"


def _blank_to_none(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


class YenField(forms.IntegerField):
    """Whole yen only: '1,200' and '¥1200' are accepted, '1200.5' is refused."""

    default_error_messages = {"invalid": "Enter a whole yen amount, without decimals."}

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "numeric", "class": "num"}))
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        if isinstance(value, str):
            value = value.replace(",", "").replace("¥", "").replace("￥", "").strip()
        return super().to_python(value)


class InvoiceForm(forms.Form):
    supplier_name = forms.CharField(required=False, max_length=200, label="Supplier")
    registration_no = forms.RegexField(
        REGISTRATION_NO,
        required=False,
        label="Registration no.",
        error_messages={"invalid": "T followed by 13 digits, e.g. T1234567890123."},
    )
    invoice_number = forms.CharField(required=False, max_length=60)
    issue_date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    due_date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    subtotal = YenField(required=False)
    tax_total = YenField(required=False)
    total = YenField(required=False)
    t10_taxable = YenField(required=False)
    t10_tax = YenField(required=False)
    t08_taxable = YenField(required=False)
    t08_tax = YenField(required=False)
    # Answers to what the checks asked. Recorded with the clerk's name.
    handwriting_checked = forms.BooleanField(required=False)
    supplier_code = forms.CharField(required=False, max_length=20)

    def clean_supplier_name(self):
        return _blank_to_none(self.cleaned_data["supplier_name"])

    def clean_registration_no(self):
        return _blank_to_none(self.cleaned_data["registration_no"])

    def clean_invoice_number(self):
        return _blank_to_none(self.cleaned_data["invoice_number"])

    @staticmethod
    def initial_from(data: dict, reviews: dict) -> dict:
        initial = {key: data.get(key) for key in HEADER_INITIAL}
        for code in ("T10", "T08"):
            row = (data.get("tax_breakdown") or {}).get(code) or {}
            initial[f"{code.lower()}_taxable"] = row.get("taxable_amount")
            initial[f"{code.lower()}_tax"] = row.get("tax")
        initial["handwriting_checked"] = bool(reviews.get("handwriting_checked_by"))
        initial["supplier_code"] = (reviews.get("supplier_chosen") or {}).get("code", "")
        return initial

    def tax_breakdown(self) -> dict:
        breakdown = {}
        for code in ("T10", "T08"):
            taxable = self.cleaned_data.get(f"{code.lower()}_taxable")
            tax = self.cleaned_data.get(f"{code.lower()}_tax")
            if taxable is not None or tax is not None:
                breakdown[code] = {"taxable_amount": taxable, "tax": tax}
        return breakdown


HEADER_INITIAL = (
    "supplier_name",
    "registration_no",
    "invoice_number",
    "issue_date",
    "due_date",
    "subtotal",
    "tax_total",
    "total",
)


class LineForm(forms.Form):
    description = forms.CharField(max_length=200)
    quantity = forms.IntegerField(
        required=False,
        min_value=0,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "class": "num"}),
    )
    unit = forms.CharField(required=False, max_length=20)
    unit_price = YenField(required=False)
    amount = YenField(error_messages={"required": "Enter the line amount."})
    tax_code = forms.ChoiceField(
        choices=TAX_CODES, error_messages={"invalid_choice": "Choose 10%% or 8%%."}
    )

    def clean_unit(self):
        return (self.cleaned_data["unit"] or "").strip()


class BaseLineFormSet(forms.BaseFormSet):
    def lines(self) -> list[dict]:
        return [
            form.cleaned_data
            for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE")
        ]


LineFormSet = forms.formset_factory(
    LineForm,
    formset=BaseLineFormSet,
    extra=0,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


def fix_forms(data: dict | None = None, invoice=None) -> tuple[InvoiceForm, BaseLineFormSet]:
    """Bound to POST data, or filled from the invoice."""
    if data is not None:
        return InvoiceForm(data), LineFormSet(data, prefix="lines")
    stored = invoice.data or {}
    lines = [{**line, "tax_code": line.get("tax_code") or ""} for line in stored.get("lines", [])]
    return (
        InvoiceForm(initial=InvoiceForm.initial_from(stored, invoice.reviews or {})),
        LineFormSet(initial=lines, prefix="lines"),
    )


def fix_values(form: InvoiceForm, formset: BaseLineFormSet) -> dict:
    """The confirmed values in the shape `services.review` stores."""
    values = {key: form.cleaned_data.get(key) for key in HEADER_INITIAL}
    values["lines"] = [
        {
            "description": line["description"],
            "quantity": line.get("quantity"),
            "unit": line.get("unit") or "",
            "unit_price": line.get("unit_price"),
            "amount": line["amount"],
            "tax_code": line["tax_code"],
        }
        for line in formset.lines()
    ]
    values["tax_breakdown"] = form.tax_breakdown()
    return values
