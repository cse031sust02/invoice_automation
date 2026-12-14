"""Gemini provider. The only file that imports the Google SDK."""

import logging
import time
from collections.abc import Callable
from typing import Any

from integrations.llm.base import Document, RateLimited, Transcription, TranscriptionError
from integrations.llm.prompt import SYSTEM_PROMPT, USER_PROMPT
from integrations.llm.schema import RESPONSE_SCHEMA, parse_raw_invoice

log = logging.getLogger("integrations.llm")

RETRYABLE_CODES = {408, 500, 502, 503, 504}
RATE_LIMITED = 429


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        max_attempts: int = 3,
        backoff_seconds: float = 2.0,
        client: Any = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        from google import genai

        self.model = model
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.client = client or genai.Client(api_key=api_key)
        self.sleep = sleep

    def transcribe(self, document: Document) -> Transcription:
        from google.genai import types

        contents = [
            types.Part.from_bytes(data=document.data, mime_type=document.mime_type),
            USER_PROMPT,
        ]
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0,
            response_mime_type="application/json",
            response_json_schema=RESPONSE_SCHEMA,
        )

        started = time.monotonic()
        response = self._generate_with_retries(document, contents, config)
        duration_ms = int((time.monotonic() - started) * 1000)

        text = getattr(response, "text", None)
        if not text:
            raise TranscriptionError("the model returned an empty answer")
        usage = getattr(response, "usage_metadata", None)
        output_tokens = (getattr(usage, "candidates_token_count", 0) or 0) + (
            getattr(usage, "thoughts_token_count", 0) or 0
        )
        transcription = Transcription(
            invoice=parse_raw_invoice(text),
            provider=self.name,
            model=self.model,
            input_tokens=getattr(usage, "prompt_token_count", 0) or 0,
            output_tokens=output_tokens,
            duration_ms=duration_ms,
            response_text=text,
        )
        log.info(
            "Transcribed %s with %s in %d ms (%d in / %d out tokens)",
            document.filename,
            self.model,
            duration_ms,
            transcription.input_tokens,
            transcription.output_tokens,
        )
        return transcription

    def _generate_with_retries(self, document: Document, contents, config):
        from google.genai import errors

        for attempt in range(1, self.max_attempts + 1):
            try:
                return self.client.models.generate_content(
                    model=self.model, contents=contents, config=config
                )
            except errors.APIError as exc:
                if exc.code == RATE_LIMITED:
                    # Waiting a few seconds rarely helps; the worker pauses instead.
                    raise RateLimited(
                        f"Gemini usage limit reached: {exc.message or exc.status}",
                        retry_after=retry_delay_seconds(exc.details),
                    ) from exc
                retryable = exc.code in RETRYABLE_CODES
                reason = f"Gemini error {exc.code}: {exc.message or exc.status}"
            except OSError as exc:
                retryable = True
                reason = f"network error: {exc}"
            if not retryable or attempt == self.max_attempts:
                raise TranscriptionError(f"{reason} (attempt {attempt})")
            wait = self.backoff_seconds * 2 ** (attempt - 1)
            log.warning("%s on %s, retrying in %.1fs", reason, document.filename, wait)
            self.sleep(wait)
        raise AssertionError("unreachable")


def retry_delay_seconds(details: Any) -> int | None:
    """Google's RetryInfo, e.g. {"retryDelay": "37s"} → 37."""
    try:
        items = details["error"]["details"]
    except (KeyError, TypeError):
        return None
    for item in items or []:
        if str(item.get("@type", "")).endswith("RetryInfo"):
            delay = str(item.get("retryDelay", "")).rstrip("s")
            try:
                return max(1, round(float(delay)))
            except ValueError:
                return None
    return None
