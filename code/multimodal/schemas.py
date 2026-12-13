"""Pydantic v2 schemas for Phase 2C multimodal creative inventory and evidence."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MediaAsset(BaseModel):
    """Deterministic metadata record for one mapped media file (or no-media ad)."""

    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(min_length=1)
    ad_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    ad_source: Literal["campaign", "peer"]
    media_type: Literal["image", "video", "none"]
    file_path: str = ""
    carousel_position: int | None = Field(default=None, ge=1)
    carousel_total: int | None = Field(default=None, ge=1)
    checksum_sha256: str | None = None
    file_size_bytes: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    duration_ms: int | None = Field(default=None, ge=1)
    has_audio_track: bool | None = None
    availability_status: Literal["available", "no_media", "missing", "unreadable"]
    validation_error: str | None = None
    shared_with_ad_ids: list[str] = Field(default_factory=list)
    identical_bytes_paths: list[str] = Field(default_factory=list)


class ImageAnalysis(BaseModel):
    """Structured creative analysis for a single image or carousel frame."""

    model_config = ConfigDict(extra="forbid")

    source_asset_path: str = Field(min_length=1)
    source_checksum_sha256: str = Field(min_length=1)
    frame_index: int | None = Field(default=None, ge=1)

    # 1. Direct visual observations
    main_subjects: list[str] = Field(default_factory=list)
    scene_and_environment: str = Field(min_length=1)
    product_visibility: str = Field(min_length=1)
    human_presence_and_activities: list[str] = Field(default_factory=list)
    composition_and_hierarchy: str = Field(min_length=1)
    dominant_visual_elements: list[str] = Field(default_factory=list)
    visible_text_ocr: list[str] = Field(default_factory=list)
    cta_text: str | None = None
    brand_logo_visible: bool | None = None
    brand_logo_details: str | None = None
    visual_distractions: list[str] = Field(default_factory=list)

    # 2. Model interpretations (kept strictly distinct from direct observations)
    inferred_interpretations: list[str] = Field(default_factory=list)

    # 3. Unknown / unobservable & uncertainty
    unobservable_or_unknown: list[str] = Field(default_factory=list)
    uncertainty_or_quality_limitations: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low", "unknown"] = "medium"

    # Provenance
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)


class CarouselAnalysis(BaseModel):
    """Structured analysis across ordered frames of a multi-image carousel ad."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    source_asset_paths: list[str] = Field(min_length=2)
    frame_count: int = Field(ge=2)
    frames: list[ImageAnalysis] = Field(min_length=2)
    narrative_progression: str = Field(min_length=1)
    repeated_frame_pairs: list[tuple[int, int]] = Field(default_factory=list)
    materially_different_frames: list[int] = Field(default_factory=list)
    inferred_interpretations: list[str] = Field(default_factory=list)
    unobservable_or_unknown: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low", "unknown"] = "medium"
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_frame_ordering(self) -> "CarouselAnalysis":
        if len(self.frames) != self.frame_count or len(self.source_asset_paths) != self.frame_count:
            raise ValueError("CarouselAnalysis frames and source_asset_paths must match frame_count.")
        expected_indices = list(range(1, self.frame_count + 1))
        actual_indices = [f.frame_index for f in self.frames]
        if actual_indices != expected_indices:
            raise ValueError(
                f"Carousel frame indices must be strictly ordered {expected_indices}, got {actual_indices}."
            )
        return self


class VideoSegmentObservation(BaseModel):
    """Timestamped video segment observation in milliseconds."""

    model_config = ConfigDict(extra="forbid")

    source_asset_path: str = Field(min_length=1)
    source_checksum_sha256: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    observation_type: Literal[
        "opening_hook",
        "scene",
        "cta_appearance",
        "text_overlay",
        "closing_scene",
        "transition",
    ]
    direct_visual_observation: str = Field(min_length=1)
    visible_text_ocr: list[str] = Field(default_factory=list)
    cta_text: str | None = None
    product_visible: bool | None = None
    inferred_interpretation: str | None = None
    uncertainty_notes: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low", "unknown"] = "medium"

    @model_validator(mode="after")
    def _validate_bounds(self) -> "VideoSegmentObservation":
        if self.end_ms <= self.start_ms:
            raise ValueError(
                f"VideoSegmentObservation end_ms ({self.end_ms}) must be > start_ms ({self.start_ms})."
            )
        return self


class VideoAnalysis(BaseModel):
    """Structured temporal video analysis preserving millisecond timestamps."""

    model_config = ConfigDict(extra="forbid")

    source_asset_path: str = Field(min_length=1)
    source_checksum_sha256: str = Field(min_length=1)
    duration_ms: int = Field(gt=0)
    opening_hook: str = Field(min_length=1)
    main_visual_content: str = Field(min_length=1)
    product_visibility: str = Field(min_length=1)
    scene_transitions_ms: list[int] = Field(default_factory=list)
    text_overlays: list[VideoSegmentObservation] = Field(default_factory=list)
    cta_appearances: list[VideoSegmentObservation] = Field(default_factory=list)
    closing_scene: str = Field(min_length=1)
    meaningful_scene_changes: list[str] = Field(default_factory=list)
    segments: list[VideoSegmentObservation] = Field(default_factory=list)
    audio_transcript_status: Literal[
        "available",
        "unavailable_no_audio_track",
        "unavailable_uninspectable",
    ] = "unavailable_uninspectable"
    audio_transcript_segments: list[str] = Field(default_factory=list)
    inferred_interpretations: list[str] = Field(default_factory=list)
    unobservable_or_unknown: list[str] = Field(default_factory=list)
    uncertainty_limitations: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low", "unknown"] = "medium"
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_timestamps_within_duration(self) -> "VideoAnalysis":
        for t in self.scene_transitions_ms:
            if t < 0 or t > self.duration_ms:
                raise ValueError(
                    f"scene_transition_ms {t} out of bounds [0, {self.duration_ms}]."
                )
        for seg_list in (self.text_overlays, self.cta_appearances, self.segments):
            for seg in seg_list:
                if seg.end_ms > self.duration_ms:
                    raise ValueError(
                        f"Video segment end_ms {seg.end_ms} exceeds video duration_ms {self.duration_ms}."
                    )
        if self.audio_transcript_status != "available" and self.audio_transcript_segments:
            raise ValueError(
                "audio_transcript_segments must be empty when audio_transcript_status is unavailable."
            )
        return self


class MediaAnalysisError(BaseModel):
    """Structured error recorded when media is missing, unreadable, or fails analysis."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str | None = None
    file_path: str = ""
    error_type: str = Field(min_length=1)
    message: str = Field(min_length=1)
    retryable: bool = False


class MediaAnalysisCacheEntry(BaseModel):
    """Persistent cache entry keyed by checksum, provider, model, prompt, and settings."""

    model_config = ConfigDict(extra="forbid")

    cache_key: str = Field(min_length=1)
    checksum_sha256: str = Field(min_length=1)
    media_type: Literal["image", "carousel", "video"]
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    settings_hash: str = Field(min_length=1)
    created_at_utc: str = Field(min_length=1)
    payload_json: dict[str, Any]


class CreativeEvidence(BaseModel):
    """Complete creative evidence package for one ad_id (never claims conversion performance)."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    ad_source: Literal["campaign", "peer"]
    ad_copy: str | None = None
    cta: str | None = None
    media_kind: Literal["none", "image", "carousel", "video", "unavailable"]
    assets: list[MediaAsset] = Field(default_factory=list)
    image_analysis: ImageAnalysis | None = None
    carousel_analysis: CarouselAnalysis | None = None
    video_analysis: VideoAnalysis | None = None
    errors: list[MediaAnalysisError] = Field(default_factory=list)
    from_cache: bool = False
    evidence_note: str = (
        "Creative observations describe visual/text/audio content only and do not establish conversion or financial performance."
    )
