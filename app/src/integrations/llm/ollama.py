"""Ollama provider: a model running on this machine. No key, no usage limit."""

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from integrations.llm.base import Document, Transcription, TranscriptionError
from integrations.llm.images import page_images
from integrations.llm.prompt import SYSTEM_PROMPT, USER_PROMPT
from integrations.llm.schema import RESPONSE_SCHEMA, parse_raw_invoice

log = logging.getLogger("integrations.llm")


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str,
        timeout: float = 1800,
        num_ctx: int = 16384,
        send: Callable[[dict], dict] | None = None,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.send = send or self._post

    def transcribe(self, document: Document) -> Transcription:
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,  # copying text needs no reasoning, and it is slow on a CPU
            "format": RESPONSE_SCHEMA,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": USER_PROMPT,
                    "images": [
                        base64.b64encode(image).decode("ascii") for image in page_images(document)
                    ],
                },
            ],
        }

        started = time.monotonic()
        response = self.send(payload)
        duration_ms = int((time.monotonic() - started) * 1000)

        if response.get("done_reason") == "length":
            raise TranscriptionError(
                "the answer was cut off; raise OLLAMA_NUM_CTX and read the file again"
            )
        text = (response.get("message") or {}).get("content")
        if not text:
            raise TranscriptionError("the model returned an empty answer")
        transcription = Transcription(
            invoice=parse_raw_invoice(text),
            provider=self.name,
            model=self.model,
            input_tokens=response.get("prompt_eval_count") or 0,
            output_tokens=response.get("eval_count") or 0,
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

    def _post(self, payload: dict) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200]
            hint = f" Run: ollama pull {self.model}" if exc.code == 404 else ""
            raise TranscriptionError(f"Ollama error {exc.code}: {detail}{hint}") from exc
        except OSError as exc:  # refused, unreachable or timed out
            if isinstance(getattr(exc, "reason", exc), TimeoutError):
                raise TranscriptionError(
                    f"Ollama gave no answer in {self.timeout:.0f}s; "
                    "raise OLLAMA_TIMEOUT or use a smaller model"
                ) from exc
            raise TranscriptionError(
                f"cannot reach Ollama at {self.base_url}; is it running? ({exc})"
            ) from exc
        except ValueError as exc:
            raise TranscriptionError("Ollama's answer is not valid JSON") from exc
