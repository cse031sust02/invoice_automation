from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from integrations.llm.base import LLMProvider


def get_provider(name: str | None = None) -> LLMProvider:
    name = (name or settings.LLM_PROVIDER).strip().lower()
    if name == "replay":
        from integrations.llm.replay import ReplayProvider

        return ReplayProvider(settings.LLM_RECORDINGS_DIR)
    if name == "gemini":
        if not settings.GEMINI_API_KEY:
            raise ImproperlyConfigured("LLM_PROVIDER=gemini needs GEMINI_API_KEY in .env.")
        if not settings.LLM_MODEL:
            raise ImproperlyConfigured("LLM_PROVIDER=gemini needs LLM_MODEL in .env.")
        from integrations.llm.gemini import GeminiProvider

        return GeminiProvider(api_key=settings.GEMINI_API_KEY, model=settings.LLM_MODEL)
    if name == "ollama":
        if not settings.LLM_MODEL:
            raise ImproperlyConfigured("LLM_PROVIDER=ollama needs LLM_MODEL in .env.")
        from integrations.llm.ollama import OllamaProvider

        return OllamaProvider(
            model=settings.LLM_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            timeout=settings.OLLAMA_TIMEOUT,
            num_ctx=settings.OLLAMA_NUM_CTX,
        )
    raise ImproperlyConfigured(
        f"Unknown LLM_PROVIDER: {name!r} (use 'gemini', 'ollama' or 'replay')."
    )
