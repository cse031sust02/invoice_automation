"""SPEC-013: the Ollama provider, with a fake server. No network, no model."""

import base64
import io
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from PIL import Image

from integrations.llm import Document, TranscriptionError, get_provider
from integrations.llm.images import MAX_SIDE, page_images
from integrations.llm.ollama import OllamaProvider
from integrations.llm.prompt import SYSTEM_PROMPT
from integrations.llm.schema import RESPONSE_SCHEMA

SAMPLES = Path(__file__).resolve().parents[4] / "samples" / "invoices"

ANSWER = {"invoice_number": "SATO-260205", "issue_date": "令和8年2月5日", "lines": []}


def jpeg(width: int, height: int, orientation: int | None = None) -> bytes:
    image = Image.new("RGB", (width, height), "white")
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def photo(data: bytes | None = None) -> Document:
    return Document("a.jpg", "image/jpeg", data or jpeg(100, 140))


def ok(**changes) -> dict:
    return {
        "message": {"content": json.dumps(ANSWER, ensure_ascii=False)},
        "done_reason": "stop",
        "prompt_eval_count": 1500,
        "eval_count": 300,
        **changes,
    }


def provider(response: dict, sent: list | None = None) -> OllamaProvider:
    def send(payload):
        if sent is not None:
            sent.append(payload)
        return response

    return OllamaProvider("qwen-test", "http://ollama:11434", num_ctx=8000, send=send)


def size_of(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


def test_request_carries_model_prompt_schema_and_options():
    sent = []
    document = photo()
    result = provider(ok(), sent).transcribe(document)

    payload = sent[0]
    assert payload["model"] == "qwen-test"
    assert payload["format"] == RESPONSE_SCHEMA
    assert payload["options"] == {"temperature": 0, "num_ctx": 8000}
    assert payload["think"] is False
    assert payload["stream"] is False
    system, user = payload["messages"]
    assert system["content"] == SYSTEM_PROMPT
    assert [base64.b64decode(i) for i in user["images"]] == [document.data]

    assert (result.provider, result.model) == ("ollama", "qwen-test")
    assert result.invoice.issue_date == "令和8年2月5日"
    assert (result.input_tokens, result.output_tokens) == (1500, 300)


def test_two_page_pdf_is_sent_as_two_images():
    sent = []
    provider(ok(), sent).transcribe(Document.from_path(SAMPLES / "invoice_02.pdf"))

    images = [base64.b64decode(i) for i in sent[0]["messages"][1]["images"]]
    assert len(images) == 2
    assert images[0] != images[1]
    assert all(max(size_of(i)) == pytest.approx(MAX_SIDE, abs=1) for i in images)


def test_large_photo_is_shrunk():
    [image] = page_images(photo(jpeg(3000, 4000)))
    assert size_of(image) == (1350, MAX_SIDE)


def test_rotated_photo_is_turned_upright():
    [image] = page_images(photo(jpeg(200, 100, orientation=6)))
    assert size_of(image) == (100, 200)


def test_damaged_file_fails():
    with pytest.raises(TranscriptionError, match="could not open"):
        page_images(Document("a.pdf", "application/pdf", b"not a pdf"))


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (ok(done_reason="length"), "cut off"),
        (ok(message={"content": ""}), "empty"),
        (ok(message={"content": "Here is the invoice"}), "not valid JSON"),
    ],
)
def test_bad_answers_fail(response, reason):
    with pytest.raises(TranscriptionError, match=reason):
        provider(response).transcribe(photo())


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (urllib.error.URLError(ConnectionRefusedError()), "cannot reach Ollama"),
        (urllib.error.URLError(TimeoutError()), "no answer in 1800s"),
        (TimeoutError(), "no answer in 1800s"),
        (
            urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b"model not found")),
            "ollama pull qwen-test",
        ),
    ],
)
def test_server_problems_fail_with_a_reason(monkeypatch, error, reason):
    def urlopen(request, timeout):
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(TranscriptionError, match=reason):
        OllamaProvider("qwen-test", "http://ollama:11434").transcribe(photo())


def test_factory_builds_ollama_from_settings(settings):
    settings.LLM_MODEL = "qwen-test"
    settings.OLLAMA_BASE_URL = "http://elsewhere:11434/"
    built = get_provider("ollama")
    assert (built.name, built.model, built.base_url) == (
        "ollama",
        "qwen-test",
        "http://elsewhere:11434",
    )


def test_factory_needs_a_model(settings):
    settings.LLM_MODEL = ""
    with pytest.raises(ImproperlyConfigured, match="LLM_MODEL"):
        get_provider("ollama")
