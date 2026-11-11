from fastapi import APIRouter

from app.api import (
    routes_attempts,
    routes_catalog,
    routes_exercises,
    routes_health,
    routes_progress,
    routes_sessions,
)

api_router = APIRouter()
api_router.include_router(routes_health.router)
api_router.include_router(routes_catalog.router)
api_router.include_router(routes_exercises.router)
api_router.include_router(routes_attempts.router)
api_router.include_router(routes_progress.router)
api_router.include_router(routes_sessions.router)
