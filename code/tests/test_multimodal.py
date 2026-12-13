"""Mocked pytest suite for Phase 2C multimodal creative evidence and media analysis."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Sequence

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from agent import (
    AuthenticationError,
    LLMConfig,
    QuotaExhaustedError,
    RateLimitError,
    ToolCall,
    ToolRegistry,
)
from data_engine import MarketingDataEngine
from multimodal import (
    BaseMultimodalProvider,
    CAROUSEL_PROMPT_VERSION,
    CarouselAnalysis,
    CreativeEvidenceService,
    GeminiMultimodalProvider,
    IMAGE_PROMPT_VERSION,
    ImageAnalysis,
    MediaAnalysisCache,
    MediaAsset,
    MediaInventory,
    UnsupportedMediaError,
    VIDEO_PROMPT_VERSION,
    VideoAnalysis,
    VideoSegmentObservation,
)
from agent.schemas import TokenUsage


class _CountingMockMultimodalProvider(BaseMultimodalProvider):
    """Deterministic mocked multimodal provider tracking call counts."""

    def __init__(
        self,
        model_name: str = "mock-gemini-2.5-flash",
        model_version: str = "2025-05",
    ) -> None:
        self.provider_name = "mock-gemini"
        self.model_name = model_name
        self.model_version = model_version
        self.calls: list[tuple[str, str]] = []

    def analyze_image(
        self,
        asset: MediaAsset,
        full_path: Path,
        prompt_version: str = IMAGE_PROMPT_VERSION,
    ) -> tuple[ImageAnalysis, TokenUsage]:
        self.calls.append(("image", asset.file_path))
        return (
            ImageAnalysis(
                source_asset_path=asset.file_path,
                source_checksum_sha256=asset.checksum_sha256 or "missing",
                frame_index=asset.carousel_position,
                main_subjects=["product still"],
                scene_and_environment="Studio backdrop",
                product_visibility="Center frame, unobstructed",
                human_presence_and_activities=[],
                composition_and_hierarchy="Centered product above headline",
                dominant_visual_elements=["product", "text overlay"],
                visible_text_ocr=["Observed Text"],
                cta_text=None,
                brand_logo_visible=True,
                brand_logo_details="Top-center brand mark",
                visual_distractions=[],
                inferred_interpretations=["Clean studio layout emphasizes product."],
                unobservable_or_unknown=["Exact studio lighting setup"],
                uncertainty_or_quality_limitations=[],
                confidence="high",
                provider=self.provider_name,
                model=self.model_name,
                model_version=self.model_version,
                prompt_version=prompt_version,
            ),
            TokenUsage(
                provider=self.provider_name,
                model=self.model_name,
                input_tokens=150,
                output_tokens=60,
                total_tokens=210,
                model_calls=1,
            ),
        )

    def analyze_carousel(
        self,
        ad_id: str,
        assets: Sequence[MediaAsset],
        full_paths: Sequence[Path],
        prompt_version: str = CAROUSEL_PROMPT_VERSION,
    ) -> tuple[CarouselAnalysis, TokenUsage]:
        self.calls.append(("carousel", ad_id))
        frames = []
        for a in assets:
            frames.append(
                ImageAnalysis(
                    source_asset_path=a.file_path,
                    source_checksum_sha256=a.checksum_sha256 or "missing",
                    frame_index=a.carousel_position,
                    main_subjects=[f"frame {a.carousel_position}"],
                    scene_and_environment="Studio card",
                    product_visibility="Visible",
                    human_presence_and_activities=[],
                    composition_and_hierarchy="Sequential product card",
                    dominant_visual_elements=["product"],
                    visible_text_ocr=[],
                    brand_logo_visible=True,
                    inferred_interpretations=["Sequential angle showcase."],
                    unobservable_or_unknown=["Material texture thickness"],
                    confidence="medium",
                    provider=self.provider_name,
                    model=self.model_name,
                    model_version=self.model_version,
                    prompt_version=prompt_version,
                )
            )
        return (
            CarouselAnalysis(
                ad_id=ad_id,
                source_asset_paths=[a.file_path for a in assets],
                frame_count=len(assets),
                frames=frames,
                narrative_progression="Progresses from hero product view to detail angles.",
                repeated_frame_pairs=[],
                materially_different_frames=list(range(1, len(assets) + 1)),
                inferred_interpretations=["Multi-angle carousel builds product clarity."],
                unobservable_or_unknown=["Off-camera packaging"],
                confidence="medium",
                provider=self.provider_name,
                model=self.model_name,
                model_version=self.model_version,
                prompt_version=prompt_version,
            ),
            TokenUsage(
                provider=self.provider_name,
                model=self.model_name,
                input_tokens=300,
                output_tokens=120,
                total_tokens=420,
                model_calls=1,
            ),
        )

    def analyze_video(
        self,
        asset: MediaAsset,
        full_path: Path,
        prompt_version: str = VIDEO_PROMPT_VERSION,
    ) -> tuple[VideoAnalysis, TokenUsage]:
        self.calls.append(("video", asset.file_path))
        dur = asset.duration_ms or 5000
        mid = min(2000, max(1, dur - 1))
        seg = VideoSegmentObservation(
            source_asset_path=asset.file_path,
            source_checksum_sha256=asset.checksum_sha256 or "missing",
            start_ms=0,
            end_ms=mid,
            observation_type="opening_hook",
            direct_visual_observation="Opening doorway shot with branded bags",
            visible_text_ocr=[],
            product_visible=True,
            inferred_interpretation="Establishes delivery convenience early.",
            confidence="high",
        )
        return (
            VideoAnalysis(
                source_asset_path=asset.file_path,
                source_checksum_sha256=asset.checksum_sha256 or "missing",
                duration_ms=dur,
                opening_hook="Front-door delivery bags visible at 0ms.",
                main_visual_content="Product delivery and usage scene",
                product_visibility="Visible in opening and closing segments",
                scene_transitions_ms=[0, mid],
                text_overlays=[],
                cta_appearances=[],
                closing_scene="Closing product card",
                meaningful_scene_changes=["Transitions from doorway to indoor scene"],
                segments=[seg],
                audio_transcript_status="unavailable_uninspectable",
                audio_transcript_segments=[],
                inferred_interpretations=["Demonstrates core convenience benefit."],
                unobservable_or_unknown=["Exact spoken dialogue without verified audio inspection"],
                uncertainty_limitations=[],
                confidence="medium",
                provider=self.provider_name,
                model=self.model_name,
                model_version=self.model_version,
                prompt_version=prompt_version,
            ),
            TokenUsage(
                provider=self.provider_name,
                model=self.model_name,
                input_tokens=500,
                output_tokens=180,
                total_tokens=680,
                model_calls=1,
            ),
        )


def test_all_88_media_assets_inventoried_and_mapped_accurately() -> None:
    """Verify deterministic inventory covers all 88 media files and all 221 ads."""
    inv = MediaInventory.from_repo_root()
    unique_files = inv.unique_mapped_files()

    assert len(unique_files) == 88
    assert inv.unreferenced_disk_files() == []
    assert sum(1 for v in unique_files.values() if v["media_type"] == "image") == 60
    assert sum(1 for v in unique_files.values() if v["media_type"] == "video") == 28
    assert all(v["availability_status"] == "available" for v in unique_files.values())

    all_assets = inv.list_assets()
    distinct_ads = {a.ad_id for a in all_assets}
    assert len(distinct_ads) == 221
    assert sum(1 for a in all_assets if a.media_type == "none") == 8

    # Verify DB-driven mapping for carousels and Amazon videos
    chagee_assets = inv.get_assets_for_ad("ad_103")
    assert len(chagee_assets) == 3
    assert [a.carousel_position for a in chagee_assets] == [1, 2, 3]

    amazon_assets = inv.get_assets_for_ad("ad_81")
    assert len(amazon_assets) == 1
    assert amazon_assets[0].media_type == "video"
    assert amazon_assets[0].file_path == "media/amazon/grocery-feeding-a-household-1075967455322605.mp4"
    assert amazon_assets[0].duration_ms is not None and amazon_assets[0].duration_ms > 0


def test_carousel_ordering_and_repeated_frame_detection(tmp_path: Path) -> None:
    """Verify CarouselAnalysis preserves strict frame order, detects repeats, and rejects scrambled frames."""
    inv = MediaInventory.from_repo_root()
    provider = _CountingMockMultimodalProvider()
    cache = MediaAnalysisCache(tmp_path / "cache.json")
    svc = CreativeEvidenceService(inventory=inv, provider=provider, cache=cache)

    ev, usage = svc.get_creative_evidence("ad_103", analyze=True)
    assert ev.media_kind == "carousel"
    assert ev.carousel_analysis is not None
    assert [f.frame_index for f in ev.carousel_analysis.frames] == [1, 2, 3]
    assert usage is not None and usage.total_tokens == 420

    # Byte-identical duplicate carousel (ad_106 uses tiramisu-teas-2 files with identical SHA-256 bytes to ad_103!)
    ev_dup, usage_dup = svc.get_creative_evidence("ad_106", analyze=True)
    assert ev_dup.from_cache is True
    assert usage_dup is None
    assert len(provider.calls) == 1  # Provider NOT called a second time!
    # Source paths reflect ad_106's actual files rather than stale ad_103 paths
    assert ev_dup.carousel_analysis is not None
    assert ev_dup.carousel_analysis.ad_id == "ad_106"
    assert "tiramisu-teas-2" in ev_dup.carousel_analysis.source_asset_paths[0]

    # Deterministic repeated-frame detection inside a carousel (frame 1 == frame 2)
    assets_103 = inv.get_assets_for_ad("ad_103")
    repeated_assets = [
        assets_103[0].model_copy(update={"carousel_position": 1}),
        assets_103[0].model_copy(update={"carousel_position": 2}),
        assets_103[1].model_copy(update={"carousel_position": 3}),
    ]
    c_rep, _, _ = svc.image_analyzer.analyze_carousel("ad_rep_test", repeated_assets)
    assert (1, 2) in c_rep.repeated_frame_pairs

    # Scrambled carousel order must fail Pydantic validation
    bad_frames = list(reversed(ev.carousel_analysis.frames))
    with pytest.raises(ValidationError):
        CarouselAnalysis(
            ad_id="ad_103",
            source_asset_paths=ev.carousel_analysis.source_asset_paths,
            frame_count=3,
            frames=bad_frames,
            narrative_progression="Invalid order",
            provider="mock",
            model="m",
            model_version="v1",
            prompt_version="p1",
        )


def test_image_schema_and_no_fabricated_ocr_or_timestamps() -> None:
    """Verify ImageAnalysis and VideoAnalysis provenance, timestamp bounds, and audio guard."""
    with pytest.raises(ValidationError):
        VideoSegmentObservation(
            source_asset_path="media/a.mp4",
            source_checksum_sha256="abc",
            start_ms=3000,
            end_ms=2000,  # end <= start invalid
            observation_type="scene",
            direct_visual_observation="Scene",
        )

    with pytest.raises(ValidationError):
        VideoAnalysis(
            source_asset_path="media/a.mp4",
            source_checksum_sha256="abc",
            duration_ms=5000,
            opening_hook="Open",
            main_visual_content="Main",
            product_visibility="Visible",
            scene_transitions_ms=[0, 6000],  # exceeds duration_ms!
            closing_scene="Close",
            audio_transcript_status="unavailable_uninspectable",
            audio_transcript_segments=[],
            provider="mock",
            model="m",
            model_version="v1",
            prompt_version="p1",
        )

    # Fabricating audio_transcript_segments while status is unavailable must fail validation
    with pytest.raises(ValidationError):
        VideoAnalysis(
            source_asset_path="media/a.mp4",
            source_checksum_sha256="abc",
            duration_ms=5000,
            opening_hook="Open",
            main_visual_content="Main",
            product_visibility="Visible",
            closing_scene="Close",
            audio_transcript_status="unavailable_uninspectable",
            audio_transcript_segments=["Fabricated speech line"],
            provider="mock",
            model="m",
            model_version="v1",
            prompt_version="p1",
        )

    # Extra unknown fields forbidden on ImageAnalysis
    with pytest.raises(ValidationError):
        ImageAnalysis(
            source_asset_path="media/a.jpg",
            source_checksum_sha256="abc",
            scene_and_environment="Studio",
            product_visibility="Clear",
            composition_and_hierarchy="Centered",
            provider="mock",
            model="m",
            model_version="v1",
            prompt_version="p1",
            conversion_lift_pct=15.0,  # forbidden!
        )


def test_missing_unreadable_and_no_media_handling(tmp_path: Path) -> None:
    """Test missing file, corrupt JPEG, truncated MP4, and ad with no media."""
    ds = tmp_path / "dataset"
    (ds / "media").mkdir(parents=True)
    # Create corrupt jpg and truncated mp4
    (ds / "media" / "corrupt.jpg").write_bytes(b"not-a-real-jpeg")
    (ds / "media" / "bad.mp4").write_bytes(b"0000ftypmp42")
    # Create valid small jpg
    img = Image.new("RGB", (32, 32), color=(255, 0, 0))
    img.save(ds / "media" / "ok.jpg", format="JPEG")

    with sqlite3.connect(ds / "ads.sqlite") as conn:
        conn.execute(
            """
            CREATE TABLE ads (
                ad_id TEXT PRIMARY KEY NOT NULL,
                campaign_id TEXT NOT NULL,
                ad_copy TEXT,
                cta TEXT,
                media_path TEXT NOT NULL DEFAULT '',
                ad_source TEXT NOT NULL,
                brand TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            "INSERT INTO ads VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("ad_none", "c1", "Text only", "Shop", "", "campaign", "Brand"),
                ("ad_miss", "c1", "Missing", "Shop", "media/does_not_exist.jpg", "campaign", "Brand"),
                ("ad_bad_img", "c1", "Bad img", "Shop", "media/corrupt.jpg", "campaign", "Brand"),
                ("ad_bad_vid", "c1", "Bad vid", "Shop", "media/bad.mp4", "campaign", "Brand"),
                ("ad_ok", "c1", "Good", "Shop", "media/ok.jpg", "campaign", "Brand"),
            ],
        )

    from data_engine.config import DatasetPaths

    paths = DatasetPaths.from_dataset_dir(ds)
    inv = MediaInventory(paths)
    svc = CreativeEvidenceService(inventory=inv, provider=_CountingMockMultimodalProvider())

    ev_none, _ = svc.get_creative_evidence("ad_none")
    assert ev_none.media_kind == "none"
    assert ev_none.assets[0].availability_status == "no_media"

    ev_miss, _ = svc.get_creative_evidence("ad_miss")
    assert ev_miss.media_kind == "unavailable"
    assert ev_miss.assets[0].availability_status == "missing"
    assert ev_miss.errors[0].error_type == "media_missing"

    ev_bad_img, _ = svc.get_creative_evidence("ad_bad_img")
    assert ev_bad_img.media_kind == "unavailable"
    assert ev_bad_img.assets[0].availability_status == "unreadable"

    ev_bad_vid, _ = svc.get_creative_evidence("ad_bad_vid")
    assert ev_bad_vid.media_kind == "unavailable"
    assert ev_bad_vid.assets[0].availability_status == "unreadable"

    ev_ok, _ = svc.get_creative_evidence("ad_ok")
    assert ev_ok.media_kind == "image"
    assert ev_ok.image_analysis is not None


def test_duplicate_assets_and_cache_hits_and_invalidation(tmp_path: Path) -> None:
    """Verify duplicate assets hit cache and changing model/prompt/settings invalidates cache."""
    inv = MediaInventory.from_repo_root()
    cache_file = tmp_path / "media_cache.json"
    cache = MediaAnalysisCache(cache_file)

    # 1. Analyze ad_28 (shares image media/att/bring-your-phone-still-...jpg with ad_31!)
    p1 = _CountingMockMultimodalProvider(model_name="gemini-2.5-flash", model_version="2025-05")
    svc1 = CreativeEvidenceService(inventory=inv, provider=p1, cache=cache, settings={"detail": "high"})

    ev28, u28 = svc1.get_creative_evidence("ad_28", analyze=True)
    assert ev28.from_cache is False
    assert u28 is not None
    assert len(p1.calls) == 1

    # Shared media asset on ad_31 hits cache -> 0 new provider calls
    ev31, u31 = svc1.get_creative_evidence("ad_31", analyze=True)
    assert ev31.from_cache is True
    assert u31 is None
    assert len(p1.calls) == 1

    # Distinct file path with identical bytes (IKEA ad_01 vs ad_02 preview) shares checksum -> cache hit!
    ikea_assets = inv.list_assets(campaign_id="campaign_01")
    dup_pair = [a for a in ikea_assets if a.identical_bytes_paths]
    assert len(dup_pair) == 2
    ev_i1, _ = svc1.get_creative_evidence(dup_pair[0].ad_id, analyze=True)
    ev_i2, _ = svc1.get_creative_evidence(dup_pair[1].ad_id, analyze=True)
    assert ev_i1.from_cache is False
    assert ev_i2.from_cache is True

    # 2. Reload cache from disk and verify persistence hit
    reloaded_cache = MediaAnalysisCache(cache_file)
    p_reload = _CountingMockMultimodalProvider(model_name="gemini-2.5-flash", model_version="2025-05")
    svc_reload = CreativeEvidenceService(inventory=inv, provider=p_reload, cache=reloaded_cache, settings={"detail": "high"})
    ev28_reload, _ = svc_reload.get_creative_evidence("ad_28", analyze=True)
    assert ev28_reload.from_cache is True
    assert len(p_reload.calls) == 0

    # 3. Changing model_version, prompt_version, or settings invalidates cache
    svc_new_prompt = CreativeEvidenceService(
        inventory=inv,
        provider=p_reload,
        cache=reloaded_cache,
        image_prompt_version="img_v2.0",
        settings={"detail": "high"},
    )
    ev28_new_p, _ = svc_new_prompt.get_creative_evidence("ad_28", analyze=True)
    assert ev28_new_p.from_cache is False
    assert ev28_new_p.image_analysis.prompt_version == "img_v2.0"

    svc_new_settings = CreativeEvidenceService(
        inventory=inv,
        provider=p_reload,
        cache=reloaded_cache,
        image_prompt_version="img_v2.0",
        settings={"detail": "low"},
    )
    ev28_new_s, _ = svc_new_settings.get_creative_evidence("ad_28", analyze=True)
    assert ev28_new_s.from_cache is False

    p_new_model = _CountingMockMultimodalProvider(model_name="gemini-2.5-pro", model_version="2025-05")
    svc_new_model = CreativeEvidenceService(
        inventory=inv,
        provider=p_new_model,
        cache=reloaded_cache,
        image_prompt_version="img_v2.0",
        settings={"detail": "low"},
    )
    ev28_new_m, _ = svc_new_model.get_creative_evidence("ad_28", analyze=True)
    assert ev28_new_m.from_cache is False


def test_gemini_multimodal_provider_errors_retries_and_duration_guard() -> None:
    """Test GeminiMultimodalProvider HTTP errors, retries, unsupported media, and duration mismatch."""
    inv = MediaInventory.from_repo_root()
    img_asset = inv.get_assets_for_ad("ad_28")[0]
    vid_asset = inv.get_assets_for_ad("ad_81")[0]
    img_path = inv.paths.dataset_dir / img_asset.file_path
    vid_path = inv.paths.dataset_dir / vid_asset.file_path
    secret = "AIzaSyMultimodalMockKey"

    # 1. Valid mocked Gemini response with transient 429 retry
    attempts = {"n": 0}
    valid_img_json = ImageAnalysis(
        source_asset_path=img_asset.file_path,
        source_checksum_sha256=img_asset.checksum_sha256,
        main_subjects=["phone"],
        scene_and_environment="Clean backdrop",
        product_visibility="Visible",
        composition_and_hierarchy="Centered",
        visible_text_ocr=["Bring four phones"],
        provider="google-gemini",
        model="gemini-2.5-flash",
        model_version="2025-05",
        prompt_version=IMAGE_PROMPT_VERSION,
    ).model_dump_json()

    def retry_img_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == secret
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, json={"error": {"message": "Rate limit exceeded"}})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": valid_img_json}]}}],
                "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 90, "totalTokenCount": 490},
            },
        )

    prov = GeminiMultimodalProvider(
        config=LLMConfig(api_key=secret, max_retries=1, retry_backoff_seconds=0.0),
        transport=httpx.MockTransport(retry_img_handler),
    )
    prov.client._sleep = lambda _: None
    res, usage = prov.analyze_image(img_asset, img_path)
    assert attempts["n"] == 2
    assert res.visible_text_ocr == ["Bring four phones"]
    assert usage.total_tokens == 490

    # 2. Auth error (401)
    prov_auth = GeminiMultimodalProvider(
        config=LLMConfig(api_key=secret, max_retries=1),
        transport=httpx.MockTransport(lambda _: httpx.Response(401, json={"error": {"message": "Bad key"}})),
    )
    with pytest.raises(AuthenticationError):
        prov_auth.analyze_image(img_asset, img_path)

    # 3. Quota exhaustion
    prov_quota = GeminiMultimodalProvider(
        config=LLMConfig(api_key=secret, max_retries=1),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(429, json={"error": {"message": "You exceeded your current quota, please check billing."}})
        ),
    )
    with pytest.raises(QuotaExhaustedError):
        prov_quota.analyze_image(img_asset, img_path)

    # 4. Rate limit exhausted
    prov_rl = GeminiMultimodalProvider(
        config=LLMConfig(api_key=secret, max_retries=0),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(429, json={"error": {"message": "Too many requests"}})
        ),
    )
    with pytest.raises(RateLimitError):
        prov_rl.analyze_image(img_asset, img_path)

    # 5. Unsupported extension fails cleanly
    with pytest.raises(UnsupportedMediaError):
        prov.analyze_image(img_asset, Path("nonexistent.bmp"))

    # 6. Provider fabricating mismatched duration_ms fails validation cleanly
    bad_vid_json = VideoAnalysis(
        source_asset_path=vid_asset.file_path,
        source_checksum_sha256=vid_asset.checksum_sha256,
        duration_ms=999999,  # contradicts container duration_ms!
        opening_hook="Open",
        main_visual_content="Main",
        product_visibility="Visible",
        closing_scene="Close",
        provider="google-gemini",
        model="gemini-2.5-flash",
        model_version="2025-05",
        prompt_version=VIDEO_PROMPT_VERSION,
    ).model_dump_json()
    prov_bad_dur = GeminiMultimodalProvider(
        config=LLMConfig(api_key=secret, max_retries=0),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": bad_vid_json}]}}]},
            )
        ),
    )
    svc_err = CreativeEvidenceService(inventory=inv, provider=prov_bad_dur)
    ev_vid_err, _ = svc_err.get_creative_evidence("ad_81", analyze=True)
    assert len(ev_vid_err.errors) == 1
    assert ev_vid_err.errors[0].error_type == "MalformedResponseError"
    assert ev_vid_err.video_analysis is None


def test_tool_registry_multimodal_integration(tmp_path: Path) -> None:
    """Verify all 4 Phase 2C creative tools work via ToolRegistry without claiming conversion proof."""
    engine = MarketingDataEngine.from_repo_root()
    inv = MediaInventory.from_repo_root()
    cache = MediaAnalysisCache(tmp_path / "tool_cache.json")
    provider = _CountingMockMultimodalProvider()
    svc = CreativeEvidenceService(inventory=inv, provider=provider, cache=cache)
    registry = ToolRegistry(engine, creative_service=svc)

    r_inv = registry.execute(
        ToolCall(call_id="m1", name="get_media_asset_inventory", arguments={"campaign_id": "campaign_18"})
    )
    assert r_inv.ok is True
    assert r_inv.output["count"] >= 7

    r_img = registry.execute(
        ToolCall(call_id="m2", name="get_image_or_carousel_observations", arguments={"ad_id": "ad_28"})
    )
    assert r_img.ok is True
    assert r_img.output["media_kind"] == "image"
    assert "do not establish conversion" in r_img.output["evidence_note"]

    r_vid = registry.execute(
        ToolCall(call_id="m3", name="get_video_observations", arguments={"ad_id": "ad_81"})
    )
    assert r_vid.ok is True
    assert r_vid.output["media_kind"] == "video"
    assert r_vid.output["video_analysis"]["segments"][0]["start_ms"] == 0

    r_full = registry.execute(
        ToolCall(call_id="m4", name="get_creative_evidence", arguments={"ad_id": "ad_103"})
    )
    assert r_full.ok is True
    assert r_full.output["media_kind"] == "carousel"
    assert r_full.output["carousel_analysis"]["frame_count"] == 3
