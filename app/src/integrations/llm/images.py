"""Invoice files as images, for models that cannot read a PDF."""

import io

from integrations.llm.base import Document, TranscriptionError

# Long side in pixels. A4 at about 155 dpi: small print stays readable.
MAX_SIDE = 1800


def page_images(document: Document) -> list[bytes]:
    """One PNG or JPEG per page, in page order."""
    try:
        if document.mime_type == "application/pdf":
            return _pdf_pages(document.data)
        return [_photo(document.data)]
    except Exception as exc:  # the libraries raise many types for a damaged file
        raise TranscriptionError(f"could not open the file as an image: {exc}") from exc


def _pdf_pages(data: bytes) -> list[bytes]:
    import pypdfium2

    pdf = pypdfium2.PdfDocument(data)
    try:
        pages = []
        for page in pdf:
            scale = MAX_SIDE / max(page.get_size())
            pages.append(_png(page.render(scale=scale).to_pil()))
        return pages
    finally:
        pdf.close()


def _photo(data: bytes) -> bytes:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as image:
        rotated = image.getexif().get(0x0112, 1) != 1  # EXIF orientation
        if not rotated and max(image.size) <= MAX_SIDE:
            return data
        upright = ImageOps.exif_transpose(image)
        upright.thumbnail((MAX_SIDE, MAX_SIDE))
        return _png(upright)


def _png(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
