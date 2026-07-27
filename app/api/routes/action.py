from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import require_action_key
from app.db.session import get_db
from app.models.collection import Collection
from app.models.user import User
from app.schemas.library import DiscoveryRequest, SearchRequest
from app.services.cache import cache_key, get_cached_json, set_cached_json
from app.services.search import semantic_search
from app.services.youtube import YouTubeClient

router = APIRouter(
    prefix="/action", tags=["chatgpt-action"], dependencies=[Depends(require_action_key)]
)


async def resolve_user(db: AsyncSession) -> User:
    email = get_settings().action_user_email.strip().lower()
    if not email:
        raise HTTPException(status_code=503, detail="Action owner is not configured")
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Configured action user does not exist")
    return user


@router.post("/discover")
async def action_discover(payload: DiscoveryRequest, request: Request):
    settings = get_settings()
    key = cache_key("discovery", payload.query.strip().casefold(), payload.max_results)
    cached = await get_cached_json(request.app.state.redis, "discovery", key)
    if cached is not None:
        return cached
    rows = await YouTubeClient.from_settings().discover(payload.query, payload.max_results)
    await set_cached_json(
        request.app.state.redis, "discovery", key, rows, settings.discovery_cache_seconds
    )
    return rows


@router.post("/search")
async def action_search(
    payload: SearchRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    user = await resolve_user(db)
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
async def action_collections(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: AsyncSession = Depends(get_db),
):
    user = await resolve_user(db)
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
        {"id": r.id, "title": r.title, "status": r.status, "video_count": r.video_count}
        for r in rows
    ]
