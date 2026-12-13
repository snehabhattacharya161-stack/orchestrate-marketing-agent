"""Backend configuration resolved relative to repository root without exposing secrets."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def resolve_repo_root() -> Path:
    """Resolve the repository root containing `code/` and `dataset/`."""
    env_root = os.environ.get("ORCHESTRATE_REPO_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parents[3]


def ensure_code_on_path(code_dir: Path) -> None:
    """Ensure `code/` is importable for reusing Phase 1-2D modules."""
    code_str = str(code_dir)
    if code_str not in sys.path:
        sys.path.insert(0, code_str)


@dataclass(frozen=True)
class BackendSettings:
    """Immutable runtime settings for the FastAPI application."""

    app_name: str = "HackerRank Orchestrate Marketing Decision API"
    app_version: str = "1.0.0"
    environment: str = field(
        default_factory=lambda: os.environ.get("BACKEND_ENV", "development").strip().lower() or "development"
    )
    host: str = field(default_factory=lambda: os.environ.get("BACKEND_HOST", "127.0.0.1").strip() or "127.0.0.1")
    port: int = field(
        default_factory=lambda: int((os.environ.get("PORT") or os.environ.get("BACKEND_PORT") or "8000").strip())
    )
    log_level: str = field(
        default_factory=lambda: os.environ.get("BACKEND_LOG_LEVEL", "INFO").strip().upper() or "INFO"
    )
    disable_docs: bool = field(
        default_factory=lambda: os.environ.get("BACKEND_DISABLE_DOCS", "").strip().lower() in ("1", "true", "yes")
    )
    repo_root: Path = field(default_factory=resolve_repo_root)
    max_request_bytes: int = field(
        default_factory=lambda: max(1024, min(1_048_576, int(os.environ.get("BACKEND_MAX_REQUEST_BYTES", "65536"))))
    )
    gzip_minimum_size: int = 1024
    max_detail_cache_entries: int = 550
    allow_live_media: bool = False
    cors_origins: tuple[str, ...] = field(default_factory=lambda: _parse_cors_origins())

    def __post_init__(self) -> None:
        if self.environment == "production" and "*" in self.cors_origins:
            raise ValueError("Wildcard CORS origin '*' is forbidden when BACKEND_ENV=production.")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def code_dir(self) -> Path:
        return self.repo_root / "code"

    @property
    def dataset_dir(self) -> Path:
        return self.repo_root / "dataset"

    @property
    def output_csv_path(self) -> Path:
        env_out = os.environ.get("ORCHESTRATE_OUTPUT_CSV")
        if env_out:
            candidate = Path(env_out)
            if not candidate.is_absolute():
                candidate = (self.repo_root / candidate).resolve()
            if not candidate.is_relative_to(self.repo_root.resolve()):
                raise ValueError("ORCHESTRATE_OUTPUT_CSV must remain within the repository root.")
            return candidate
        return (self.repo_root / "output.csv").resolve()

    @property
    def creative_cache_path(self) -> Path:
        return (self.code_dir / ".cache" / "creative_cache.json").resolve()


def _parse_cors_origins() -> tuple[str, ...]:
    raw = os.environ.get("BACKEND_CORS_ORIGINS", "").strip()
    if not raw:
        return DEFAULT_CORS_ORIGINS
    origins = tuple(
        "*" if o.strip() == "*" else o.strip().rstrip("/")
        for o in raw.split(",")
        if o.strip()
    )
    return origins or DEFAULT_CORS_ORIGINS
