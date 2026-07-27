from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import require_action_key
from app.db.session import get_db
from app.models.collection import Collection
from app.models.user import User
from app.schemas.library import DiscoveryRequest, SearchRequest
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
async def action_discover(payload: DiscoveryRequest):
    return await YouTubeClient.from_settings().discover(payload.query, payload.max_results)


@router.post("/search")
async def action_search(payload: SearchRequest, db: AsyncSession = Depends(get_db)):
    user = await resolve_user(db)
    return await semantic_search(db, user.id, payload.query, payload.collection_id, payload.limit)


@router.get("/collections")
async def action_collections(db: AsyncSession = Depends(get_db)):
    user = await resolve_user(db)
    rows = (
        (await db.execute(select(Collection).where(Collection.owner_id == user.id))).scalars().all()
    )
    return [
        {"id": r.id, "title": r.title, "status": r.status, "video_count": r.video_count}
        for r in rows
    ]
