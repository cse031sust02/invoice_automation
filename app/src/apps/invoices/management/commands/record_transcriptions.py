from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from integrations.llm import Document, TranscriptionError, get_provider
from integrations.llm.base import MIME_TYPES
from integrations.llm.replay import ReplayProvider


class Command(BaseCommand):
    help = "Transcribe every invoice in a folder with a real provider and save replay recordings."

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--force", action="store_true", help="Re-record existing files.")

    def handle(self, *args, folder, force=False, **options):
        provider = get_provider()
        if provider.name == "replay":
            raise CommandError("Set LLM_PROVIDER to a real provider (for example gemini).")
        replay = ReplayProvider(settings.LLM_RECORDINGS_DIR)

        files = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in MIME_TYPES)
        if not files:
            raise CommandError(f"No invoice files in {folder}")

        failed = 0
        for path in files:
            document = Document.from_path(path)
            if replay.path_for(document).exists() and not force:
                self.stdout.write(f"skip   {path.name} (already recorded)")
                continue
            try:
                result = provider.transcribe(document)
            except TranscriptionError as exc:
                failed += 1
                self.stderr.write(f"FAIL   {path.name}: {exc}")
                continue
            replay.save(document, result)
            self.stdout.write(
                f"saved  {path.name}: {len(result.invoice.lines)} lines, "
                f"{result.input_tokens}/{result.output_tokens} tokens, {result.duration_ms} ms"
            )
        if failed:
            raise CommandError(f"{failed} file(s) failed")
