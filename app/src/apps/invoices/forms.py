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
