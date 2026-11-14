from fastapi import APIRouter

from app.api import (
    routes_attempts,
    routes_catalog,
    routes_exercises,
    routes_health,
    routes_lessons,
    routes_listening_speaking,
    routes_mock_exams,
    routes_profiles,
    routes_progress,
    routes_rephrasing,
    routes_sessions,
    routes_stats,
    routes_transcription,
    routes_vocabulary,
    routes_writing,
)

api_router = APIRouter()
api_router.include_router(routes_health.router)
api_router.include_router(routes_profiles.router)
api_router.include_router(routes_catalog.router)
api_router.include_router(routes_exercises.router)
api_router.include_router(routes_attempts.router)
api_router.include_router(routes_progress.router)
api_router.include_router(routes_sessions.router)
api_router.include_router(routes_stats.router)
api_router.include_router(routes_writing.router)
api_router.include_router(routes_listening_speaking.router)
api_router.include_router(routes_transcription.router)
api_router.include_router(routes_mock_exams.router)
api_router.include_router(routes_vocabulary.router)
api_router.include_router(routes_rephrasing.router)
api_router.include_router(routes_lessons.router)
