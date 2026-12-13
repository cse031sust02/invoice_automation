"""SPEC-004: LLM provider interface, Gemini (with a fake SDK client) and replay."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.exceptions import ImproperlyConfigured
from google.genai import errors

from integrations.llm import Document, RawInvoice, TranscriptionError, get_provider
from integrations.llm.base import MIME_TYPES
from integrations.llm.gemini import GeminiProvider
from integrations.llm.prompt import SYSTEM_PROMPT
from integrations.llm.replay import DEFAULT_RECORDINGS_DIR, ReplayProvider
from integrations.llm.schema import RESPONSE_SCHEMA, parse_raw_invoice

SAMPLES_DIR = Path(__file__).resolve().parents[4] / "samples" / "invoices"

VALID_ANSWER = {
    "supplier_name": "有限会社佐藤商店",
    "supplier_registration_no": "T2020002000202",
    "invoice_number": "SATO-260205",
    "issue_date": "令和8年2月5日",
    "due_date": "令和8年3月31日",
    "subtotal": "113,700",
    "tax_total": "11,370",
    "total": "¥125,070",
    "lines": [
        {
            "description": "値引き",
            "quantity": None,
            "unit": None,
            "unit_price": None,
            "amount": "△30,000",
            "tax_rate": "10%",
        }
    ],
    "tax_breakdown": [{"rate": "10%", "taxable_amount": "113,700", "tax": "11,370"}],
    "handwritten_marks": [{"text": "3/15", "near_field": "due_date", "description": "new date"}],
}


def document(data: bytes = b"%PDF-fake", name: str = "invoice.pdf") -> Document:
    return Document(filename=name, mime_type="application/pdf", data=data)


def sample_documents() -> dict[str, Document]:
    return {p.name: Document.from_path(p) for p in sorted(SAMPLES_DIR.iterdir())}


# --- Parsing ---


def test_parse_keeps_printed_strings():
    invoice = parse_raw_invoice(json.dumps(VALID_ANSWER, ensure_ascii=False))
    assert invoice.issue_date == "令和8年2月5日"
    assert invoice.total == "¥125,070"
    assert invoice.lines[0].amount == "△30,000"
    assert invoice.lines[0].quantity is None
    assert invoice.tax_breakdown[0].rate == "10%"
    assert invoice.handwritten_marks[0].near_field == "due_date"


def test_parse_unknown_near_field_becomes_other():
    answer = VALID_ANSWER | {"handwritten_marks": [{"text": "x", "near_field": "bank"}]}
    assert parse_raw_invoice(answer).handwritten_marks[0].near_field == "other"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ("not json", "not valid JSON"),
        ("[1, 2]", "not a JSON object"),
        ({k: v for k, v in VALID_ANSWER.items() if k != "lines"}, "lines must be a list"),
        (VALID_ANSWER | {"total": 125070}, "total must be text"),
        (VALID_ANSWER | {"lines": [{"amount": 100}]}, "lines[0].amount must be text"),
    ],
)
def test_parse_rejects_bad_answers(answer, reason):
    with pytest.raises(TranscriptionError, match=reason.replace("[", r"\[").replace("]", r"\]")):
        parse_raw_invoice(answer)


def test_schema_has_only_text_values():
    props = RESPONSE_SCHEMA["properties"]
    assert props["total"]["type"] == ["string", "null"]
    assert props["lines"]["items"]["properties"]["amount"]["type"] == ["string", "null"]
    assert "confidence" not in json.dumps(RESPONSE_SCHEMA)


# --- Replay ---


def test_replay_returns_saved_answer(tmp_path):
    replay = ReplayProvider(tmp_path)
    doc = document()
    saved = SimpleNamespace(
        provider="gemini",
        model="m",
        input_tokens=10,
        output_tokens=20,
        duration_ms=5,
        response_text=json.dumps(VALID_ANSWER, ensure_ascii=False),
    )
    replay.save(doc, saved)
    result = replay.transcribe(doc)
    assert isinstance(result.invoice, RawInvoice)
    assert result.invoice.invoice_number == "SATO-260205"
    assert (result.provider, result.model, result.input_tokens) == ("replay", "replay:m", 10)


def test_replay_unknown_file_fails(tmp_path):
    with pytest.raises(TranscriptionError, match="no recording"):
        ReplayProvider(tmp_path).transcribe(document(b"unknown"))


# --- Gemini with a fake SDK client ---


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def ok_response(answer=VALID_ANSWER):
    usage = SimpleNamespace(
        prompt_token_count=1500, candidates_token_count=300, thoughts_token_count=700
    )
    return SimpleNamespace(text=json.dumps(answer, ensure_ascii=False), usage_metadata=usage)


def gemini(outcomes) -> tuple[GeminiProvider, FakeModels, list[float]]:
    models = FakeModels(outcomes)
    sleeps: list[float] = []
    provider = GeminiProvider(
        api_key="test",
        model="gemini-test",
        client=SimpleNamespace(models=models),
        sleep=sleeps.append,
    )
    return provider, models, sleeps


def test_gemini_sends_prompt_schema_and_file():
    provider, models, _ = gemini([ok_response()])
    result = provider.transcribe(document(b"%PDF-1.7 data"))

    call = models.calls[0]
    assert call.model == "gemini-test"
    file_part = call.contents[0]
    assert file_part.inline_data.mime_type == "application/pdf"
    assert file_part.inline_data.data == b"%PDF-1.7 data"
    assert call.config.system_instruction == SYSTEM_PROMPT
    assert call.config.response_json_schema == RESPONSE_SCHEMA
    assert call.config.response_mime_type == "application/json"
    assert call.config.temperature == 0

    assert result.provider == "gemini"
    assert result.invoice.issue_date == "令和8年2月5日"
    assert (result.input_tokens, result.output_tokens) == (1500, 1000)


@pytest.mark.parametrize("code", [429, 503])
def test_gemini_retries_transient_errors(code):
    error = errors.APIError(code, {"error": {"message": "busy", "status": "UNAVAILABLE"}})
    provider, models, sleeps = gemini([error, ok_response()])
    assert provider.transcribe(document()).invoice.invoice_number == "SATO-260205"
    assert len(models.calls) == 2
    assert sleeps == [2.0]


def test_gemini_does_not_retry_bad_request():
    error = errors.APIError(400, {"error": {"message": "bad", "status": "INVALID_ARGUMENT"}})
    provider, models, _ = gemini([error])
    with pytest.raises(TranscriptionError, match="400"):
        provider.transcribe(document())
    assert len(models.calls) == 1


def test_gemini_gives_up_after_three_attempts():
    error = errors.APIError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    provider, models, sleeps = gemini([error, error, error])
    with pytest.raises(TranscriptionError, match="429"):
        provider.transcribe(document())
    assert len(models.calls) == 3
    assert sleeps == [2.0, 4.0]


def test_gemini_invalid_answer_is_transcription_error():
    provider, _, _ = gemini([SimpleNamespace(text="{oops", usage_metadata=None)])
    with pytest.raises(TranscriptionError, match="not valid JSON"):
        provider.transcribe(document())


# --- Factory ---


def test_factory_builds_configured_provider(settings):
    settings.LLM_PROVIDER = "replay"
    assert get_provider().name == "replay"
    settings.LLM_PROVIDER, settings.GEMINI_API_KEY, settings.LLM_MODEL = "gemini", "k", "m"
    assert get_provider().name == "gemini"


def test_factory_refuses_gemini_without_key(settings):
    settings.LLM_PROVIDER, settings.GEMINI_API_KEY, settings.LLM_MODEL = "gemini", "", "m"
    with pytest.raises(ImproperlyConfigured, match="GEMINI_API_KEY"):
        get_provider()


def test_factory_refuses_unknown_provider(settings):
    settings.LLM_PROVIDER = "magic"
    with pytest.raises(ImproperlyConfigured, match="Unknown LLM_PROVIDER"):
        get_provider()


# --- Recordings of the 12 samples ---


def test_every_sample_has_a_recording_that_parses():
    docs = sample_documents()
    assert len(docs) == 12
    assert all(Path(name).suffix in MIME_TYPES for name in docs)
    replay = ReplayProvider(DEFAULT_RECORDINGS_DIR)
    for name, doc in docs.items():
        result = replay.transcribe(doc)
        assert result.invoice.lines, name


def test_recordings_keep_raw_printed_values():
    replay = ReplayProvider(DEFAULT_RECORDINGS_DIR)
    docs = sample_documents()
    read = {name: replay.transcribe(doc).invoice for name, doc in docs.items()}

    assert read["invoice_11.jpg"].issue_date.startswith("令和")
    assert any(line.amount and "△" in line.amount for line in read["invoice_12.jpg"].lines)
    assert len(read["invoice_02.pdf"].lines) == 26
    # Invoice 08: the due date was changed by hand. The printed date stays in the field and
    # the change is reported as a handwritten correction.
    assert read["invoice_08.jpg"].due_date == "2026年2月25日"
    assert any("変更" in mark.text for mark in read["invoice_08.jpg"].handwritten_marks)


def test_recordings_contain_no_api_key():
    for path in DEFAULT_RECORDINGS_DIR.glob("*.json"):
        assert "api_key" not in path.read_text(encoding="utf-8").lower()
