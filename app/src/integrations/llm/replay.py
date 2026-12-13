"""Replay provider: saved answers, keyed by the file's SHA-256. No network."""

import json
from datetime import UTC, datetime
from pathlib import Path

from integrations.llm.base import Document, Transcription, TranscriptionError
from integrations.llm.schema import parse_raw_invoice

DEFAULT_RECORDINGS_DIR = Path(__file__).resolve().parent / "recordings"


class ReplayProvider:
    name = "replay"

    def __init__(self, recordings_dir: Path | str = DEFAULT_RECORDINGS_DIR):
        self.recordings_dir = Path(recordings_dir)

    def path_for(self, document: Document) -> Path:
        return self.recordings_dir / f"{document.sha256}.json"

    def transcribe(self, document: Document) -> Transcription:
        path = self.path_for(document)
        if not path.exists():
            raise TranscriptionError(f"no recording for {document.filename}")
        recording = json.loads(path.read_text(encoding="utf-8"))
        return Transcription(
            invoice=parse_raw_invoice(recording["response"]),
            provider=self.name,
            model=f"replay:{recording.get('model', '')}",
            input_tokens=recording.get("input_tokens", 0),
            output_tokens=recording.get("output_tokens", 0),
            duration_ms=0,
            response_text=json.dumps(recording["response"], ensure_ascii=False),
        )

    def save(self, document: Document, transcription: Transcription) -> Path:
        """Store a real provider's answer so it can be replayed."""
        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        recording = {
            "filename": document.filename,
            "sha256": document.sha256,
            "provider": transcription.provider,
            "model": transcription.model,
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "input_tokens": transcription.input_tokens,
            "output_tokens": transcription.output_tokens,
            "duration_ms": transcription.duration_ms,
            "response": json.loads(transcription.response_text),
        }
        path = self.path_for(document)
        path.write_text(json.dumps(recording, ensure_ascii=False, indent=2) + "\n", "utf-8")
        return path
