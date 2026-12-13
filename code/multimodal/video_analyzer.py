"""Modular video creative analyzer with duration/timestamp validation and caching."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.schemas import TokenUsage

from .cache import MediaAnalysisCache, compute_settings_hash
from .provider import BaseMultimodalProvider, VIDEO_PROMPT_VERSION
from .schemas import MediaAsset, VideoAnalysis


class VideoAnalyzer:
    """Analyzes MP4 video assets with millisecond timestamp bounds and caching."""

    def __init__(
        self,
        dataset_dir: Path,
        provider: BaseMultimodalProvider,
        cache: MediaAnalysisCache | None = None,
        video_prompt_version: str = VIDEO_PROMPT_VERSION,
        settings: dict[str, Any] | None = None,
    ) -> None:
        self.dataset_dir = dataset_dir
        self.provider = provider
        self.cache = cache
        self.video_prompt_version = video_prompt_version
        self.settings_hash = compute_settings_hash(settings)

    def analyze_video(
        self,
        asset: MediaAsset,
    ) -> tuple[VideoAnalysis, bool, TokenUsage | None]:
        """Analyze one available video asset, returning (VideoAnalysis, from_cache, usage)."""
        if (
            asset.availability_status != "available"
            or not asset.checksum_sha256
            or asset.duration_ms is None
        ):
            raise ValueError(
                f"Cannot analyze unavailable video asset '{asset.file_path}': {asset.validation_error}"
            )

        if self.cache is not None:
            cached = self.cache.get(
                checksum_sha256=asset.checksum_sha256,
                media_type="video",
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                model_version=self.provider.model_version,
                prompt_version=self.video_prompt_version,
                settings_hash=self.settings_hash,
            )
            if cached is not None:
                payload = dict(cached.payload_json)
                payload["source_asset_path"] = asset.file_path
                return VideoAnalysis.model_validate(payload), True, None

        full_path = self.dataset_dir / asset.file_path
        analysis, usage = self.provider.analyze_video(
            asset=asset,
            full_path=full_path,
            prompt_version=self.video_prompt_version,
        )

        # Enforce container-level audio unavailability if no 'soun' track exists
        if asset.has_audio_track is False and analysis.audio_transcript_status == "available":
            analysis = analysis.model_copy(
                update={
                    "audio_transcript_status": "unavailable_no_audio_track",
                    "audio_transcript_segments": [],
                }
            )

        if self.cache is not None:
            self.cache.put(
                checksum_sha256=asset.checksum_sha256,
                media_type="video",
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                model_version=self.provider.model_version,
                prompt_version=self.video_prompt_version,
                settings_hash=self.settings_hash,
                payload_json=analysis.model_dump(),
            )
        return analysis, False, usage
