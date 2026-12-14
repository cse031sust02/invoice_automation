import json

from django.core.management.base import BaseCommand, CommandError

from integrations.llm import Document, TranscriptionError, get_provider


class Command(BaseCommand):
    help = "Transcribe one invoice file with the configured LLM provider and print the raw JSON."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--provider", help="Override LLM_PROVIDER (gemini, ollama or replay).")

    def handle(self, *args, file, provider=None, **options):
        try:
            document = Document.from_path(file)
            result = get_provider(provider).transcribe(document)
        except (OSError, ValueError, TranscriptionError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result.invoice.to_dict(), ensure_ascii=False, indent=2))
        self.stderr.write(
            f"{result.provider}/{result.model}: {len(result.invoice.lines)} lines, "
            f"{result.input_tokens} in / {result.output_tokens} out tokens, {result.duration_ms} ms"
        )
