"""High-level CreativeEvidenceService coordinating inventory, caching, and analyzers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.exceptions import AgentError
from agent.schemas import TokenUsage

from .cache import MediaAnalysisCache
from .image_analyzer import ImageAnalyzer
from .inventory import MediaInventory
from .provider import (
    BaseMultimodalProvider,
    CAROUSEL_PROMPT_VERSION,
    IMAGE_PROMPT_VERSION,
    VIDEO_PROMPT_VERSION,
)
from .schemas import CreativeEvidence, MediaAnalysisError, MediaAsset
from .video_analyzer import VideoAnalyzer


class CreativeEvidenceService:
    """Retrieves deterministic media inventory and cached/analyzed CreativeEvidence per ad_id."""

    def __init__(
        self,
        inventory: MediaInventory,
        provider: BaseMultimodalProvider | None = None,
        cache: MediaAnalysisCache | None = None,
        image_prompt_version: str = IMAGE_PROMPT_VERSION,
        carousel_prompt_version: str = CAROUSEL_PROMPT_VERSION,
        video_prompt_version: str = VIDEO_PROMPT_VERSION,
        settings: dict[str, Any] | None = None,
    ) -> None:
        self.inventory = inventory
        self.provider = provider
        self.cache = cache
        self.image_analyzer = (
            ImageAnalyzer(
                dataset_dir=inventory.paths.dataset_dir,
                provider=provider,
                cache=cache,
                image_prompt_version=image_prompt_version,
                carousel_prompt_version=carousel_prompt_version,
                settings=settings,
            )
            if provider is not None
            else None
        )
        self.video_analyzer = (
            VideoAnalyzer(
                dataset_dir=inventory.paths.dataset_dir,
                provider=provider,
                cache=cache,
                video_prompt_version=video_prompt_version,
                settings=settings,
            )
            if provider is not None
            else None
        )

    @classmethod
    def from_repo_root(
        cls,
        repo_root: Path | str | None = None,
        provider: BaseMultimodalProvider | None = None,
        cache_file: Path | str | None = None,
    ) -> "CreativeEvidenceService":
        """Create CreativeEvidenceService using repository-relative paths."""
        inv = MediaInventory.from_repo_root(repo_root)
        cache = MediaAnalysisCache(cache_file) if cache_file is not None else None
        return cls(inventory=inv, provider=provider, cache=cache)

    def get_asset_inventory(
        self,
        ad_id: str | None = None,
        campaign_id: str | None = None,
    ) -> list[MediaAsset]:
        """Return deterministic MediaAsset records optionally filtered by ad_id or campaign_id."""
        return self.inventory.list_assets(ad_id=ad_id, campaign_id=campaign_id)

    def get_creative_evidence(
        self,
        ad_id: str,
        analyze: bool = True,
    ) -> tuple[CreativeEvidence, TokenUsage | None]:
        """Retrieve CreativeEvidence for an ad_id, handling no-media, missing, and error cases."""
        ad = self.inventory.get_ad(ad_id)
        assets = self.inventory.get_assets_for_ad(ad_id)

        if len(assets) == 1 and assets[0].media_type == "none":
            return (
                CreativeEvidence(
                    ad_id=ad.ad_id,
                    campaign_id=ad.campaign_id,
                    brand=ad.brand,
                    ad_source=ad.ad_source,  # type: ignore[arg-type]
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    media_kind="none",
                    assets=assets,
                ),
                None,
            )

        unavailable = [a for a in assets if a.availability_status != "available"]
        if unavailable:
            errors = [
                MediaAnalysisError(
                    ad_id=ad.ad_id,
                    file_path=a.file_path,
                    error_type=f"media_{a.availability_status}",
                    message=a.validation_error or f"Media {a.availability_status}",
                    retryable=False,
                )
                for a in unavailable
            ]
            return (
                CreativeEvidence(
                    ad_id=ad.ad_id,
                    campaign_id=ad.campaign_id,
                    brand=ad.brand,
                    ad_source=ad.ad_source,  # type: ignore[arg-type]
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    media_kind="unavailable",
                    assets=assets,
                    errors=errors,
                ),
                None,
            )

        if len(assets) > 1:
            media_kind = "carousel"
        elif assets[0].media_type == "video":
            media_kind = "video"
        else:
            media_kind = "image"

        if not analyze or self.provider is None:
            return (
                CreativeEvidence(
                    ad_id=ad.ad_id,
                    campaign_id=ad.campaign_id,
                    brand=ad.brand,
                    ad_source=ad.ad_source,  # type: ignore[arg-type]
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    media_kind=media_kind,  # type: ignore[arg-type]
                    assets=assets,
                ),
                None,
            )

        try:
            if media_kind == "carousel":
                assert self.image_analyzer is not None
                carousel_res, from_cache, usage = self.image_analyzer.analyze_carousel(
                    ad.ad_id,
                    assets,
                )
                return (
                    CreativeEvidence(
                        ad_id=ad.ad_id,
                        campaign_id=ad.campaign_id,
                        brand=ad.brand,
                        ad_source=ad.ad_source,  # type: ignore[arg-type]
                        ad_copy=ad.ad_copy,
                        cta=ad.cta,
                        media_kind="carousel",
                        assets=assets,
                        carousel_analysis=carousel_res,
                        from_cache=from_cache,
                    ),
                    usage,
                )
            if media_kind == "video":
                assert self.video_analyzer is not None
                vid_res, from_cache, usage = self.video_analyzer.analyze_video(assets[0])
                return (
                    CreativeEvidence(
                        ad_id=ad.ad_id,
                        campaign_id=ad.campaign_id,
                        brand=ad.brand,
                        ad_source=ad.ad_source,  # type: ignore[arg-type]
                        ad_copy=ad.ad_copy,
                        cta=ad.cta,
                        media_kind="video",
                        assets=assets,
                        video_analysis=vid_res,
                        from_cache=from_cache,
                    ),
                    usage,
                )
            assert self.image_analyzer is not None
            img_res, from_cache, usage = self.image_analyzer.analyze_single(assets[0])
            return (
                CreativeEvidence(
                    ad_id=ad.ad_id,
                    campaign_id=ad.campaign_id,
                    brand=ad.brand,
                    ad_source=ad.ad_source,  # type: ignore[arg-type]
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    media_kind="image",
                    assets=assets,
                    image_analysis=img_res,
                    from_cache=from_cache,
                ),
                usage,
            )
        except (AgentError, ValueError) as exc:
            return (
                CreativeEvidence(
                    ad_id=ad.ad_id,
                    campaign_id=ad.campaign_id,
                    brand=ad.brand,
                    ad_source=ad.ad_source,  # type: ignore[arg-type]
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    media_kind=media_kind,  # type: ignore[arg-type]
                    assets=assets,
                    errors=[
                        MediaAnalysisError(
                            ad_id=ad.ad_id,
                            file_path=assets[0].file_path,
                            error_type=type(exc).__name__,
                            message=str(exc),
                            retryable=False,
                        )
                    ],
                ),
                None,
            )

    def run_controlled_smoke_test(
        self,
        image_ad_id: str,
        video_ad_id: str,
    ) -> dict[str, Any]:
        """Controlled live smoke test strictly capped to 1 image ad and 1 video ad."""
        if self.provider is None:
            raise ValueError("Controlled smoke test requires a configured multimodal provider.")
        img_assets = self.inventory.get_assets_for_ad(image_ad_id)
        vid_assets = self.inventory.get_assets_for_ad(video_ad_id)
        if len(img_assets) != 1 or img_assets[0].media_type != "image":
            raise ValueError(f"{image_ad_id} must map to exactly 1 single-image asset.")
        if len(vid_assets) != 1 or vid_assets[0].media_type != "video":
            raise ValueError(f"{video_ad_id} must map to exactly 1 video asset.")

        img_ev, img_usage = self.get_creative_evidence(image_ad_id, analyze=True)
        vid_ev, vid_usage = self.get_creative_evidence(video_ad_id, analyze=True)
        return {
            "image_evidence": img_ev.model_dump(),
            "image_usage": img_usage.model_dump() if img_usage else None,
            "video_evidence": vid_ev.model_dump(),
            "video_usage": vid_usage.model_dump() if vid_usage else None,
        }
