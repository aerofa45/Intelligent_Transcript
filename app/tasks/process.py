import asyncio
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.metrics import TRANSCRIPT_OUTCOMES
from app.db.session import SessionLocal
from app.models.collection import Collection
from app.models.job import ProcessingJob
from app.models.segment import TranscriptSegment
from app.models.video import Video
from app.services.embeddings import embed_texts
from app.services.transcription import fetch_transcript
from app.tasks.celery_app import celery_app

_worker_loop: asyncio.AbstractEventLoop | None = None


class TranscriptRateLimited(Exception):
    def __init__(self, delay_seconds: int):
        self.delay_seconds = delay_seconds
        super().__init__("YouTube transcript access is temporarily blocked")


def _is_unavailable_transcript(error: str) -> bool:
    value = error.casefold()
    return any(
        marker in value
        for marker in (
            "subtitles are disabled",
            "no transcripts were found",
            "no transcript was found",
            "video is unavailable",
            "age-restricted",
        )
    )


def _is_youtube_block(error: str) -> bool:
    value = error.casefold()
    return any(
        marker in value
        for marker in (
            "youtube is blocking",
            "requestblocked",
            "ipblocked",
            "too many requests",
            "status code 429",
            "http 429",
        )
    )


def _retry_delay(attempt: int) -> int:
    settings = get_settings()
    return min(
        settings.transcript_retry_base_seconds * (2 ** max(attempt - 1, 0)),
        settings.transcript_retry_max_seconds,
    )


def _pacing_delay(requests_this_run: int) -> float:
    settings = get_settings()
    is_batch_break = (
        settings.transcript_batch_size > 0
        and requests_this_run > 0
        and requests_this_run % settings.transcript_batch_size == 0
    )
    minimum = (
        settings.transcript_batch_break_min_seconds
        if is_batch_break
        else settings.transcript_delay_min_seconds
    )
    maximum = (
        settings.transcript_batch_break_max_seconds
        if is_batch_break
        else settings.transcript_delay_max_seconds
    )
    return random.uniform(min(minimum, maximum), max(minimum, maximum))


async def _process_video(video_id: str, skip_unavailable: bool) -> str:
    async with SessionLocal() as db:
        video = await db.get(Video, video_id)
        if not video:
            return "failed"
        if video.transcript_status == "completed":
            return "completed"
        if video.transcript_status == "skipped" and skip_unavailable:
            return "skipped"
        video.transcript_status = "processing"
        await db.commit()
    try:
        language, chunks = await asyncio.to_thread(fetch_transcript, video.youtube_video_id)
        embeddings = await embed_texts([c.text for c in chunks])
        async with SessionLocal() as db:
            video = await db.get(Video, video_id)
            await db.execute(
                delete(TranscriptSegment).where(TranscriptSegment.video_id == video_id)
            )
            for i, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
                db.add(
                    TranscriptSegment(
                        video_id=video_id,
                        sequence=i,
                        start_seconds=chunk.start,
                        end_seconds=chunk.end,
                        text=chunk.text,
                        embedding=embedding,
                    )
                )
            video.transcript_language = language
            video.transcript_status = "completed"
            video.error_message = None
            await db.commit()
        TRANSCRIPT_OUTCOMES.labels("completed").inc()
        return "completed"
    except Exception as exc:
        error = str(exc)
        if _is_youtube_block(error):
            outcome = "blocked"
        elif skip_unavailable and _is_unavailable_transcript(error):
            outcome = "skipped"
        else:
            outcome = "failed"
        async with SessionLocal() as db:
            video = await db.get(Video, video_id)
            if video:
                video.transcript_status = "retry_wait" if outcome == "blocked" else outcome
                video.error_message = error[:2000]
                await db.commit()
        TRANSCRIPT_OUTCOMES.labels(outcome).inc()
        return outcome


async def _run_collection(job_id: str) -> dict:
    try:
        async with SessionLocal() as db:
            job = await db.get(ProcessingJob, job_id)
            if not job:
                raise ValueError("Job not found")
            if job.status in {"completed", "completed_with_errors"}:
                return {"completed": job.completed, "failed": job.failed}
            job.status = "running"
            job.error_message = None
            job.next_retry_at = None
            skip_unavailable = job.skip_unavailable
            collection = await db.get(Collection, job.collection_id)
            if not collection:
                raise ValueError("Collection not found")
            collection.status = "processing"
            videos = (
                (
                    await db.execute(
                        select(Video)
                        .where(Video.collection_id == job.collection_id)
                        .order_by(Video.position)
                    )
                )
                .scalars()
                .all()
            )
            job.total = len(videos)
            job.completed = sum(video.transcript_status == "completed" for video in videos)
            job.failed = sum(video.transcript_status == "failed" for video in videos)
            await db.commit()
        requests_this_run = 0
        for video in videos:
            if video.transcript_status == "completed":
                continue
            if video.transcript_status == "skipped" and skip_unavailable:
                continue
            previous_status = video.transcript_status
            outcome = await _process_video(video.id, skip_unavailable)
            async with SessionLocal() as db:
                job = await db.get(ProcessingJob, job_id)
                if not job:
                    raise ValueError("Job disappeared")
                if previous_status == "failed" and outcome != "failed":
                    job.failed = max(0, job.failed - 1)
                if outcome == "completed":
                    job.completed += 1
                elif outcome == "failed" and previous_status != "failed":
                    job.failed += 1
                job.current_position = video.position
                if outcome == "blocked":
                    job.retry_count += 1
                    delay = _retry_delay(job.retry_count)
                    job.status = "retrying"
                    job.error_message = "YouTube blocked transcript access; retry scheduled"
                    job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
                    collection = await db.get(Collection, job.collection_id)
                    if collection:
                        collection.status = "retrying"
                    await db.commit()
                    raise TranscriptRateLimited(delay)
                await db.commit()
            requests_this_run += 1
            await asyncio.sleep(_pacing_delay(requests_this_run))
        async with SessionLocal() as db:
            job = await db.get(ProcessingJob, job_id)
            if not job:
                raise ValueError("Job disappeared")
            collection = await db.get(Collection, job.collection_id)
            job.status = "completed" if job.failed == 0 else "completed_with_errors"
            job.next_retry_at = None
            if collection:
                collection.status = job.status
            await db.commit()
            return {"completed": job.completed, "failed": job.failed}
    except TranscriptRateLimited:
        raise
    except Exception as exc:
        async with SessionLocal() as db:
            job = await db.get(ProcessingJob, job_id)
            if job:
                job.status = "failed"
                job.error_message = str(exc)[:2000]
                collection = await db.get(Collection, job.collection_id)
                if collection:
                    collection.status = "failed"
                await db.commit()
        raise


async def _mark_retry_exhausted(job_id: str) -> dict:
    async with SessionLocal() as db:
        job = await db.get(ProcessingJob, job_id)
        if not job:
            return {"status": "missing"}
        job.status = "failed"
        job.next_retry_at = None
        job.error_message = "YouTube remained blocked after all scheduled retries"
        collection = await db.get(Collection, job.collection_id)
        if collection:
            collection.status = "failed"
        await db.commit()
        return {"status": "failed", "completed": job.completed, "failed": job.failed}


@celery_app.task(bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=5)
def process_collection(self, job_id: str):
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
    try:
        return _worker_loop.run_until_complete(_run_collection(job_id))
    except TranscriptRateLimited as exc:
        settings = get_settings()
        if self.request.retries >= settings.transcript_retry_max_attempts:
            return _worker_loop.run_until_complete(_mark_retry_exhausted(job_id))
        raise self.retry(
            exc=exc,
            countdown=exc.delay_seconds,
            max_retries=settings.transcript_retry_max_attempts,
        ) from exc
