import pytest

import app.tasks.process as process_module
from app.tasks.process import (
    TranscriptCircuitOpen,
    _is_unavailable_transcript,
    _is_youtube_block,
    _pacing_delay,
    _retry_delay,
)


def test_disabled_subtitles_are_skippable():
    assert _is_unavailable_transcript("Subtitles are disabled for this video")


def test_temporary_youtube_block_is_not_skipped():
    assert not _is_unavailable_transcript("YouTube is blocking requests from your IP")


def test_temporary_youtube_block_is_retryable():
    assert _is_youtube_block("YouTube is blocking requests from your IP")


def test_retry_delay_uses_exponential_backoff(monkeypatch):
    monkeypatch.setenv("TRANSCRIPT_RETRY_BASE_SECONDS", "30")
    monkeypatch.setenv("TRANSCRIPT_RETRY_MAX_SECONDS", "90")
    from app.core.config import get_settings

    get_settings.cache_clear()
    assert [_retry_delay(attempt) for attempt in range(1, 5)] == [30, 60, 90, 90]
    get_settings.cache_clear()


class BlockedRedis:
    async def eval(self, *args):
        return -65_000

    async def aclose(self):
        return None


async def test_global_gate_stops_requests_while_circuit_is_open(monkeypatch):
    async def fake_redis_client():
        return BlockedRedis()

    monkeypatch.setattr(process_module, "_redis_client", fake_redis_client)
    with pytest.raises(TranscriptCircuitOpen) as exc:
        await process_module._reserve_transcript_request()
    assert exc.value.delay_seconds == 65


def test_pacing_uses_longer_break_after_batch(monkeypatch):
    monkeypatch.setenv("TRANSCRIPT_DELAY_MIN_SECONDS", "15")
    monkeypatch.setenv("TRANSCRIPT_DELAY_MAX_SECONDS", "35")
    monkeypatch.setenv("TRANSCRIPT_BATCH_SIZE", "10")
    monkeypatch.setenv("TRANSCRIPT_BATCH_BREAK_MIN_SECONDS", "90")
    monkeypatch.setenv("TRANSCRIPT_BATCH_BREAK_MAX_SECONDS", "180")
    from app.core.config import get_settings

    get_settings.cache_clear()
    assert 15 <= _pacing_delay(9) <= 35
    assert 90 <= _pacing_delay(10) <= 180
    get_settings.cache_clear()
