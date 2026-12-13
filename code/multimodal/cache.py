"""Persistent, checksum- and config-aware cache for multimodal creative analyses."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from .schemas import MediaAnalysisCacheEntry


def compute_settings_hash(settings: dict[str, Any] | None = None) -> str:
    """Compute a deterministic hash for relevant multimodal analysis settings."""
    canonical = json.dumps(settings or {}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def build_cache_key(
    checksum_sha256: str,
    media_type: Literal["image", "carousel", "video"],
    provider: str,
    model: str,
    model_version: str,
    prompt_version: str,
    settings_hash: str,
) -> str:
    """Build deterministic cache key accounting for asset checksum and full config."""
    key_material = json.dumps(
        {
            "checksum_sha256": checksum_sha256,
            "media_type": media_type,
            "provider": provider,
            "model": model,
            "model_version": model_version,
            "prompt_version": prompt_version,
            "settings_hash": settings_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(key_material.encode("utf-8")).hexdigest()


def build_carousel_checksum(frame_checksums: list[str]) -> str:
    """Compute an order-sensitive combined checksum for a sequence of carousel frames."""
    joined = "|".join(frame_checksums)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


class MediaAnalysisCache:
    """JSON-backed persistent cache keyed by asset checksum, model, prompt, and settings."""

    def __init__(self, cache_file: Path | str) -> None:
        self.cache_file = Path(cache_file)
        self._entries: dict[str, MediaAnalysisCacheEntry] = {}
        self._load()

    def _load(self) -> None:
        if not self.cache_file.is_file():
            return
        raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key, entry_dict in raw.items():
                self._entries[key] = MediaAnalysisCacheEntry.model_validate(entry_dict)

    def _flush(self) -> None:
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        serializable = {
            k: entry.model_dump() for k, entry in sorted(self._entries.items())
        }
        self.cache_file.write_text(
            json.dumps(serializable, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def get(
        self,
        checksum_sha256: str,
        media_type: Literal["image", "carousel", "video"],
        provider: str,
        model: str,
        model_version: str,
        prompt_version: str,
        settings_hash: str,
    ) -> MediaAnalysisCacheEntry | None:
        """Retrieve a valid cache entry matching exact checksum and analysis parameters."""
        cache_key = build_cache_key(
            checksum_sha256=checksum_sha256,
            media_type=media_type,
            provider=provider,
            model=model,
            model_version=model_version,
            prompt_version=prompt_version,
            settings_hash=settings_hash,
        )
        entry = self._entries.get(cache_key)
        if entry is None:
            return None
        # Double-verify metadata fields to guard against hash collisions
        if (
            entry.checksum_sha256 != checksum_sha256
            or entry.media_type != media_type
            or entry.provider != provider
            or entry.model != model
            or entry.model_version != model_version
            or entry.prompt_version != prompt_version
            or entry.settings_hash != settings_hash
        ):
            return None
        return entry

    def put(
        self,
        checksum_sha256: str,
        media_type: Literal["image", "carousel", "video"],
        provider: str,
        model: str,
        model_version: str,
        prompt_version: str,
        settings_hash: str,
        payload_json: dict[str, Any],
    ) -> MediaAnalysisCacheEntry:
        """Persist a new cache entry and write atomically to disk."""
        cache_key = build_cache_key(
            checksum_sha256=checksum_sha256,
            media_type=media_type,
            provider=provider,
            model=model,
            model_version=model_version,
            prompt_version=prompt_version,
            settings_hash=settings_hash,
        )
        entry = MediaAnalysisCacheEntry(
            cache_key=cache_key,
            checksum_sha256=checksum_sha256,
            media_type=media_type,
            provider=provider,
            model=model,
            model_version=model_version,
            prompt_version=prompt_version,
            settings_hash=settings_hash,
            created_at_utc=datetime.now(timezone.utc).isoformat(),
            payload_json=payload_json,
        )
        self._entries[cache_key] = entry
        self._flush()
        return entry
