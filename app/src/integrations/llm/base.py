import hashlib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Protocol

from integrations.llm.schema import RawInvoice

MIME_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class TranscriptionError(Exception):
    """The file could not be transcribed. The invoice becomes Read failed."""


class RateLimited(TranscriptionError):
    """The provider's usage limit was reached. Temporary: try again after `retry_after`."""

    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


@dataclass(frozen=True)
class Document:
    filename: str
    mime_type: str
    data: bytes

    @cached_property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @classmethod
    def from_path(cls, path: Path | str) -> "Document":
        path = Path(path)
        mime_type = MIME_TYPES.get(path.suffix.lower())
        if mime_type is None:
            raise ValueError(f"Unsupported file type: {path.name}")
        return cls(filename=path.name, mime_type=mime_type, data=path.read_bytes())


@dataclass(frozen=True)
class Transcription:
    invoice: RawInvoice
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    duration_ms: int
    response_text: str


class LLMProvider(Protocol):
    name: str

    def transcribe(self, document: Document) -> Transcription: ...
