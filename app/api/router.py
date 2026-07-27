from fastapi import APIRouter

from app.api.routes import action, auth, library

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(library.router)
api_router.include_router(action.router)
