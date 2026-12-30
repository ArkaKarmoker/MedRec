from fastapi import APIRouter

from app.api.v1 import admin, auth, chat, health, media, medicines, reviews, sessions

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(sessions.router)
api_router.include_router(chat.router)
api_router.include_router(medicines.router)
api_router.include_router(reviews.router)
api_router.include_router(media.router)
api_router.include_router(admin.router)
