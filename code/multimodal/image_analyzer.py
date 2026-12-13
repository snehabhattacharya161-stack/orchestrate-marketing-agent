"""Modular image and carousel creative analyzers with persistent caching."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from agent.schemas import TokenUsage

from .cache import (
    MediaAnalysisCache,
    build_carousel_checksum,
    compute_settings_hash,
)
from .provider import (
    BaseMultimodalProvider,
    CAROUSEL_PROMPT_VERSION,
    IMAGE_PROMPT_VERSION,
)
from .schemas import CarouselAnalysis, ImageAnalysis, MediaAsset


class ImageAnalyzer:
    """Analyzes single images and ordered multi-frame carousels via cache + provider."""

    def __init__(
        self,
        dataset_dir: Path,
        provider: BaseMultimodalProvider,
        cache: MediaAnalysisCache | None = None,
        image_prompt_version: str = IMAGE_PROMPT_VERSION,
        carousel_prompt_version: str = CAROUSEL_PROMPT_VERSION,
        settings: dict[str, Any] | None = None,
    ) -> None:
        self.dataset_dir = dataset_dir
        self.provider = provider
        self.cache = cache
        self.image_prompt_version = image_prompt_version
        self.carousel_prompt_version = carousel_prompt_version
        self.settings_hash = compute_settings_hash(settings)

    def analyze_single(
        self,
        asset: MediaAsset,
    ) -> tuple[ImageAnalysis, bool, TokenUsage | None]:
        """Analyze a single available image asset, returning (analysis, from_cache, usage)."""
        if asset.availability_status != "available" or not asset.checksum_sha256:
            raise ValueError(
                f"Cannot analyze unavailable image asset '{asset.file_path}': {asset.validation_error}"
            )

        if self.cache is not None:
            cached = self.cache.get(
                checksum_sha256=asset.checksum_sha256,
                media_type="image",
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                model_version=self.provider.model_version,
                prompt_version=self.image_prompt_version,
                settings_hash=self.settings_hash,
            )
            if cached is not None:
                payload = dict(cached.payload_json)
                # Ensure source_asset_path reflects the requesting asset if byte-identical duplicate
                payload["source_asset_path"] = asset.file_path
                payload["frame_index"] = asset.carousel_position
                return ImageAnalysis.model_validate(payload), True, None

        full_path = self.dataset_dir / asset.file_path
        analysis, usage = self.provider.analyze_image(
            asset=asset,
            full_path=full_path,
            prompt_version=self.image_prompt_version,
        )

        if self.cache is not None:
            self.cache.put(
                checksum_sha256=asset.checksum_sha256,
                media_type="image",
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                model_version=self.provider.model_version,
                prompt_version=self.image_prompt_version,
                settings_hash=self.settings_hash,
                payload_json=analysis.model_dump(),
            )
        return analysis, False, usage

    def analyze_carousel(
        self,
        ad_id: str,
        assets: Sequence[MediaAsset],
    ) -> tuple[CarouselAnalysis, bool, TokenUsage | None]:
        """Analyze ordered frames of a carousel, preserving frame sequence and duplicate detection."""
        ordered = sorted(assets, key=lambda a: a.carousel_position or 0)
        if len(ordered) < 2:
            raise ValueError(f"Carousel requires at least 2 frames for ad_id={ad_id}.")
        for a in ordered:
            if a.availability_status != "available" or not a.checksum_sha256:
                raise ValueError(
                    f"Unavailable carousel frame '{a.file_path}' for ad_id={ad_id}: {a.validation_error}"
                )

        frame_checksums = [a.checksum_sha256 for a in ordered if a.checksum_sha256]
        combined_checksum = build_carousel_checksum(frame_checksums)

        # Detect byte-identical repeated frame pairs deterministically
        deterministic_repeats: list[tuple[int, int]] = []
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                if ordered[i].checksum_sha256 == ordered[j].checksum_sha256:
                    deterministic_repeats.append(
                        (ordered[i].carousel_position or (i + 1), ordered[j].carousel_position or (j + 1))
                    )

        if self.cache is not None:
            cached = self.cache.get(
                checksum_sha256=combined_checksum,
                media_type="carousel",
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                model_version=self.provider.model_version,
                prompt_version=self.carousel_prompt_version,
                settings_hash=self.settings_hash,
            )
            if cached is not None:
                payload = dict(cached.payload_json)
                payload["ad_id"] = ad_id
                payload["source_asset_paths"] = [a.file_path for a in ordered]
                for idx, frame_dict in enumerate(payload.get("frames", [])):
                    frame_dict["source_asset_path"] = ordered[idx].file_path
                return CarouselAnalysis.model_validate(payload), True, None

        full_paths = [self.dataset_dir / a.file_path for a in ordered]
        analysis, usage = self.provider.analyze_carousel(
            ad_id=ad_id,
            assets=ordered,
            full_paths=full_paths,
            prompt_version=self.carousel_prompt_version,
        )

        # Merge deterministic byte-identical repeats if any were missed
        merged_repeats = sorted(
            set(analysis.repeated_frame_pairs) | set(deterministic_repeats)
        )
        if merged_repeats != analysis.repeated_frame_pairs:
            analysis = analysis.model_copy(update={"repeated_frame_pairs": merged_repeats})

        if self.cache is not None:
            self.cache.put(
                checksum_sha256=combined_checksum,
                media_type="carousel",
                provider=self.provider.provider_name,
                model=self.provider.model_name,
                model_version=self.provider.model_version,
                prompt_version=self.carousel_prompt_version,
                settings_hash=self.settings_hash,
                payload_json=analysis.model_dump(),
            )
        return analysis, False, usage
