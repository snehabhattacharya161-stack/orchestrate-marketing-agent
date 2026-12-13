"""FastAPI application entrypoint for the HackerRank Orchestrate December 2026 backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from .api.routes import router as api_router
from .core.config import BackendSettings
from .core.dependencies import create_backend_service
from .core.schemas import ErrorResponse
from .core.services import BackendDomainError


logger = logging.getLogger("orchestrate.backend")


def create_app(
    settings: BackendSettings | None = None,
    *,
    backend_service=None,
) -> FastAPI:
    """Create and configure the FastAPI app with CORS, compression, size limits, and security headers."""
    cfg = settings or BackendSettings()
    log_level_num = getattr(logging, cfg.log_level, logging.INFO)
    logger.setLevel(log_level_num)
    if not logger.handlers and not logging.getLogger().handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
        logger.addHandler(handler)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if getattr(application.state, "backend_service", None) is None:
            application.state.backend_service = (
                backend_service if backend_service is not None else create_backend_service(cfg)
            )
        logger.info(
            "Backend initialized (version=%s, env=%s).",
            cfg.app_version,
            cfg.environment,
        )
        try:
            yield
        finally:
            svc = getattr(application.state, "backend_service", None)
            if svc is not None and hasattr(svc, "close"):
                svc.close()
            logger.info("Backend shutdown complete.")

    application = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description=(
            "FastAPI backend integrating RequestInterpreter, CaseDossierAssembler, "
            "DecisionService, IndependentDecisionValidator, and OutputComposer."
        ),
        docs_url=None if cfg.disable_docs else "/docs",
        redoc_url=None if cfg.disable_docs else "/redoc",
        openapi_url=None if cfg.disable_docs else "/openapi.json",
        lifespan=lifespan,
    )

    if backend_service is not None:
        application.state.backend_service = backend_service

    application.add_middleware(GZipMiddleware, minimum_size=cfg.gzip_minimum_size)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @application.middleware("http")
    async def enforce_security_and_request_limits(request: Request, call_next):
        content_len = request.headers.get("content-length")
        if content_len is not None:
            try:
                if int(content_len) > cfg.max_request_bytes:
                    err = ErrorResponse(
                        error_code="payload_too_large",
                        message=f"Request body exceeds maximum allowed size of {cfg.max_request_bytes} bytes.",
                    )
                    return JSONResponse(status_code=413, content=err.model_dump())
            except ValueError:
                err = ErrorResponse(
                    error_code="invalid_content_length",
                    message="Malformed Content-Length header.",
                )
                return JSONResponse(status_code=400, content=err.model_dump())

        if request.method in ("POST", "PUT", "PATCH"):
            ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
            if ctype and ctype != "application/json":
                err = ErrorResponse(
                    error_code="unsupported_media_type",
                    message="Only application/json request bodies are supported.",
                )
                return JSONResponse(status_code=415, content=err.model_dump())
            body = await request.body()
            if len(body) > cfg.max_request_bytes:
                err = ErrorResponse(
                    error_code="payload_too_large",
                    message=f"Request body exceeds maximum allowed size of {cfg.max_request_bytes} bytes.",
                )
                return JSONResponse(status_code=413, content=err.model_dump())

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    @application.exception_handler(BackendDomainError)
    async def handle_domain_error(_request: Request, exc: BackendDomainError):
        payload = ErrorResponse(
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @application.exception_handler(RequestValidationError)
    async def handle_request_validation_error(_request: Request, exc: RequestValidationError):
        details = []
        for item in exc.errors()[:10]:
            loc = ".".join(str(part) for part in item.get("loc", ()))
            details.append(f"{loc}: {item.get('msg', 'invalid value')}")
        payload = ErrorResponse(
            error_code="request_validation_error",
            message="Request validation failed.",
            details=details,
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @application.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception):
        logger.error("Unhandled backend error: %s", type(exc).__name__)
        payload = ErrorResponse(
            error_code="internal_server_error",
            message="An internal processing error occurred.",
        )
        return JSONResponse(status_code=500, content=payload.model_dump())

    application.include_router(api_router)
    return application


app = create_app()
