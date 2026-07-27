import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.session import get_db
from app.models.collection import Collection
from app.models.job import ProcessingJob
from app.models.segment import TranscriptSegment
from app.models.user import User
from app.models.video import Video
from app.schemas.library import (
    Candidate,
    ConfirmImportRequest,
    ConfirmPlaylistRequest,
    DiscoveryRequest,
    SearchHit,
    SearchRequest,
)
from app.services.cache import cache_key, get_cached_json, set_cached_json
from app.services.search import semantic_search
from app.services.youtube import YouTubeClient
from app.tasks.process import process_collection

router = APIRouter(prefix="/library", tags=["library"])


def _timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


@router.post("/discover", response_model=list[Candidate])
async def discover(
    payload: DiscoveryRequest,
    request: Request,
    user: User = Depends(get_current_user),
):
    settings = get_settings()
    key = cache_key("discovery", payload.query.strip().casefold(), payload.max_results)
    cached = await get_cached_json(request.app.state.redis, "discovery", key)
    if cached is not None:
        return cached
    try:
        rows = await YouTubeClient.from_settings().discover(payload.query, payload.max_results)
        await set_cached_json(
            request.app.state.redis, "discovery", key, rows, settings.discovery_cache_seconds
        )
        return rows
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        detail = (
            "YouTube API key was rejected or its quota is exhausted"
            if status in {401, 403}
            else "YouTube search is temporarily unavailable"
        )
        raise HTTPException(status_code=503, detail=detail) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to reach YouTube search") from exc


async def _queue_import(
    payload: ConfirmImportRequest,
    user: User,
    db: AsyncSession,
) -> dict:
    yt = YouTubeClient.from_settings()
    try:
        metadata = await yt.lookup(payload.kind, payload.youtube_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.expected_title.strip().casefold() != metadata["title"].strip().casefold():
        raise HTTPException(status_code=409, detail="Title changed; review and confirm again")

    existing = (
        await db.execute(
            select(Collection).where(
                Collection.owner_id == user.id,
                Collection.source_kind == payload.kind,
                Collection.source_id == payload.youtube_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        active_job = (
            await db.execute(
                select(ProcessingJob).where(
                    ProcessingJob.collection_id == existing.id,
                    ProcessingJob.status.in_(["queued", "running", "retrying"]),
                )
            )
        ).scalar_one_or_none()
        if active_job:
            return {
                "collection_id": existing.id,
                "job_id": active_job.id,
                "videos": active_job.total,
                "status": active_job.status,
            }
        collection = existing
        collection.title = metadata["title"]
        collection.description = metadata["description"]
        collection.channel_title = metadata["channel_title"]
    else:
        collection = Collection(
            owner_id=user.id,
            title=metadata["title"],
            description=metadata["description"],
            youtube_playlist_id=payload.youtube_id if payload.kind == "playlist" else None,
            source_kind=payload.kind,
            source_id=payload.youtube_id,
            channel_title=metadata["channel_title"],
            status="queued",
        )
        db.add(collection)
        await db.flush()

    if payload.kind == "playlist":
        items = await yt.playlist_items(payload.youtube_id, get_settings().max_playlist_videos)
    else:
        items = [
            {
                "youtube_video_id": payload.youtube_id,
                "title": metadata["title"],
                "description": metadata["description"],
                "position": 0,
                "thumbnail_url": metadata["thumbnail_url"],
            }
        ]

    current = {
        video.youtube_video_id: video
        for video in (
            await db.execute(select(Video).where(Video.collection_id == collection.id))
        ).scalars()
    }
    for item in items:
        video = current.get(item["youtube_video_id"])
        if video:
            video.title = item["title"]
            video.description = item["description"]
            video.position = item["position"]
            video.thumbnail_url = item["thumbnail_url"]
        else:
            db.add(Video(collection_id=collection.id, **item))
    collection.video_count = len(items)
    collection.status = "queued"
    job = ProcessingJob(
        collection_id=collection.id,
        total=len(items),
        status="queued",
        skip_unavailable=payload.skip_unavailable,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    try:
        task = process_collection.delay(job.id)
        job.celery_task_id = task.id
        await db.commit()
    except Exception as exc:
        job.status = "failed"
        job.error_message = "Unable to queue background work"
        collection.status = "failed"
        await db.commit()
        raise HTTPException(status_code=503, detail="Background worker is unavailable") from exc
    return {
        "collection_id": collection.id,
        "job_id": job.id,
        "videos": len(items),
        "status": "queued",
    }


@router.post("/confirm", status_code=202)
async def confirm_import(
    payload: ConfirmImportRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _queue_import(payload, user, db)


@router.post("/confirm-playlist", status_code=202, deprecated=True)
async def confirm_playlist(
    payload: ConfirmPlaylistRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not payload.expected_title:
        raise HTTPException(status_code=422, detail="expected_title is required for confirmation")
    return await _queue_import(
        ConfirmImportRequest(
            kind="playlist",
            youtube_id=payload.youtube_playlist_id,
            expected_title=payload.expected_title,
            skip_unavailable=True,
        ),
        user,
        db,
    )


@router.get("/jobs/{job_id}")
async def job_status(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    collection = await db.get(Collection, job.collection_id)
    if not collection or collection.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found")
    failures = (
        await db.execute(
            select(Video.title, Video.error_message).where(
                Video.collection_id == collection.id,
                Video.transcript_status == "failed",
            )
        )
    ).all()
    skipped = (
        await db.execute(
            select(Video.id).where(
                Video.collection_id == collection.id,
                Video.transcript_status == "skipped",
            )
        )
    ).all()
    return {
        "id": job.id,
        "collection_id": collection.id,
        "collection_title": collection.title,
        "status": job.status,
        "total": job.total,
        "completed": job.completed,
        "failed": job.failed,
        "skipped": len(skipped),
        "current_position": job.current_position,
        "retry_count": job.retry_count,
        "next_retry_at": job.next_retry_at,
        "error": job.error_message,
        "failures": [{"title": row.title, "error": row.error_message} for row in failures],
    }


@router.post("/search", response_model=list[SearchHit])
async def search(
    payload: SearchRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    key = cache_key(
        "search",
        user.id,
        payload.query.strip().casefold(),
        payload.collection_id,
        payload.limit,
    )
    cached = await get_cached_json(request.app.state.redis, "search", key)
    if cached is not None:
        return cached
    rows = await semantic_search(db, user.id, payload.query, payload.collection_id, payload.limit)
    await set_cached_json(
        request.app.state.redis, "search", key, rows, settings.search_cache_seconds
    )
    return rows


@router.get("/collections")
async def list_collections(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        (
            await db.execute(
                select(Collection)
                .where(Collection.owner_id == user.id)
                .order_by(Collection.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": item.id,
            "title": item.title,
            "channel_title": item.channel_title,
            "video_count": item.video_count,
            "source_kind": item.source_kind,
            "status": item.status,
        }
        for item in rows
    ]


@router.get("/collections/{collection_id}/videos")
async def list_videos(
    collection_id: str,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    collection = await db.get(Collection, collection_id)
    if not collection or collection.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Collection not found")
    videos = (
        (
            await db.execute(
                select(Video)
                .where(Video.collection_id == collection.id)
                .order_by(Video.position)
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": video.id,
            "title": video.title,
            "youtube_video_id": video.youtube_video_id,
            "position": video.position,
            "transcript_status": video.transcript_status,
            "error": video.error_message,
        }
        for video in videos
    ]


@router.get("/collections/{collection_id}/transcript.txt")
async def download_collection_transcript(
    collection_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    collection = await db.get(Collection, collection_id)
    if not collection or collection.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Collection not found")

    rows = (
        await db.execute(
            select(Video, TranscriptSegment)
            .outerjoin(TranscriptSegment, TranscriptSegment.video_id == Video.id)
            .where(Video.collection_id == collection.id)
            .order_by(Video.position, TranscriptSegment.sequence)
        )
    ).all()
    lines = [collection.title, f"Channel: {collection.channel_title}", ""]
    current_video_id = None
    for video, segment in rows:
        if video.id != current_video_id:
            if current_video_id is not None:
                lines.append("")
            lines.extend([
                f"=== {video.position + 1}. {video.title} ===",
                f"URL: https://www.youtube.com/watch?v={video.youtube_video_id}",
                f"Status: {video.transcript_status}",
            ])
            if video.error_message:
                lines.append(f"Note: {video.error_message}")
            lines.append("")
            current_video_id = video.id
        if segment is not None:
            lines.append(f"[{_timestamp(segment.start_seconds)}] {segment.text}")

    filename = re.sub(r"[^A-Za-z0-9._-]+", "-", collection.title).strip("-.") or "transcript"
    return Response(
        content="\ufeff" + "\n".join(lines),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename[:100]}-transcript.txt"'},
    )
