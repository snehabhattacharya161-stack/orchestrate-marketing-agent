"""Reusable FastAPI dependency providers initialized once per application lifecycle."""

from __future__ import annotations

from fastapi import Request

from .config import BackendSettings
from .services import DecisionBackendService


def create_backend_service(settings: BackendSettings | None = None) -> DecisionBackendService:
    """Create a singleton DecisionBackendService instance from settings."""
    cfg = settings or BackendSettings()
    return DecisionBackendService(cfg)


def get_backend_service(request: Request) -> DecisionBackendService:
    """Retrieve the initialized DecisionBackendService from FastAPI app.state."""
    svc = getattr(request.app.state, "backend_service", None)
    if svc is None:
        svc = create_backend_service()
        request.app.state.backend_service = svc
    return svc
