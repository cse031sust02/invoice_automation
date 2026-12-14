"""Pause reading when the AI provider's usage limit is reached."""

from datetime import datetime, timedelta

from django.utils import timezone

from apps.invoices.models import ReaderPause

FIRST_WAIT = 60  # seconds, when the provider gives no delay
MAX_WAIT = 15 * 60


def _row() -> ReaderPause:
    return ReaderPause.objects.get_or_create(pk=1)[0]


def active_pause(now: datetime | None = None) -> ReaderPause | None:
    pause = ReaderPause.objects.filter(pk=1).first()
    now = now or timezone.now()
    if pause and pause.paused_until and pause.paused_until > now:
        return pause
    return None


def pause_reader(retry_after: int | None) -> ReaderPause:
    """Wait the provider's delay in full. Without one: 60 s doubling, at most 15 min."""
    pause = _row()
    pause.consecutive += 1
    if retry_after:
        wait = max(retry_after, 1)  # the provider knows when the quota resets
    else:
        wait = min(FIRST_WAIT * 2 ** (pause.consecutive - 1), MAX_WAIT)
    pause.paused_until = timezone.now() + timedelta(seconds=wait)
    local = timezone.localtime(pause.paused_until)
    when = f"{local:%H:%M}" if wait < 12 * 3600 else f"{local:%Y-%m-%d %H:%M}"
    pause.reason = f"AI usage limit reached. Trying again at {when}."
    pause.save()
    return pause


def clear_pause() -> None:
    ReaderPause.objects.filter(pk=1).exclude(consecutive=0, paused_until=None).update(
        consecutive=0, paused_until=None, reason=""
    )
