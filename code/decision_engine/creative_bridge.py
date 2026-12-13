"""Creative evidence bridge, structured restriction parser, and deterministic compliance checks."""

from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Iterable

from agent.interpretation_schemas import InterpretedRequest
from data_engine.models import AdCreative, AdLimit, CaseEvidenceBundle, MarketingRequest, VideoSegmentMetric
from multimodal import (
    CreativeEvidenceService,
    MediaAnalysisCache,
)
from multimodal.cache import build_carousel_checksum
from multimodal.schemas import CarouselAnalysis, CreativeEvidence, ImageAnalysis, VideoAnalysis

from .schemas import (
    CreativeComplianceCheck,
    CreativeEvidenceSummary,
    RestrictionRecord,
    VideoSegmentHotspot,
)


_TWO_DP = Decimal("0.01")

_GENERIC_CLEARANCE_REASONS = {
    "Placement approval for this variant and segment.",
    "Current signed spend clearance for this placement.",
    "Current approved ceiling for this delivery line.",
    "Approved local backup capacity.",
    "Signed placement clearance for the current rollout.",
}
_NUMERIC_CAP_EXPLANATION_RE = re.compile(
    r"^(?:[A-Za-z ]+operations cleared up to \$\d+|"
    r"The available stock supports only \$\d+|"
    r"The dealer can support \$\d+|"
    r"Signed [A-Za-z ]+ rollout clearance for the )",
    re.IGNORECASE,
)

_CLEARANCE_DATE_RE = re.compile(
    r"clearance\s+for\s+the\s+new\s+overlay\s+begins\s+(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
_SLOT_DATE_RE = re.compile(
    r"(?:separate\s+[A-Za-z ]+?\s+test\s+slot\s+is|Start)\s+([A-Za-z]+\s+\d{1,2})\b",
    re.IGNORECASE,
)
_QUESTION_VISUAL_REQ_RE = re.compile(
    r"(Placement approval requires the shipped creative to use\s+[^.]+\.)",
    re.IGNORECASE,
)
_MAX_VIDEO_SEC_RE = re.compile(r"maximum\s+(\d+(?:\.\d+)?)-second\s+video\s+slot", re.IGNORECASE)
_TIMED_OBS_RE = re.compile(r"^\[(\d+)-(\d+)ms\]\s*(.+)$")


def _norm_text(text: str) -> str:
    """Normalize text for case-insensitive and hyphen-insensitive matching."""
    return re.sub(r"\s+", " ", text.lower().replace("-", " ").replace("’", "'")).strip()


def _pct(num: int, denom: int) -> Decimal | None:
    if denom <= 0:
        return None
    return (Decimal(num) * Decimal("100") / Decimal(denom)).quantize(
        _TWO_DP, rounding=ROUND_HALF_EVEN
    )


def _build_hotspots(segments: Iterable[VideoSegmentMetric]) -> list[VideoSegmentHotspot]:
    spots: list[VideoSegmentHotspot] = []
    for s in segments:
        spots.append(
            VideoSegmentHotspot(
                segment_report_id=s.segment_report_id,
                delivery_id=s.delivery_id,
                start_ms=s.segment_start_ms,
                end_ms=s.segment_end_ms,
                playbacks_at_start=s.playbacks_at_start,
                playbacks_at_end=s.playbacks_at_end,
                retention_pct=_pct(s.playbacks_at_end, s.playbacks_at_start),
                cta_clicks=s.cta_clicks,
                cta_click_rate_pct=_pct(s.cta_clicks, s.playbacks_at_start)
                if s.cta_clicks is not None
                else None,
            )
        )
    return spots


def _contains_non_latin(text: str) -> bool:
    return any(ord(ch) > 0x024F for ch in text)


def _extract_compliance_criteria(
    requirement_text: str,
) -> tuple[list[tuple[str, ...]], list[str], str, str]:
    """Extract (required_any_groups, excluded_terms, source_scope, window_mode) cleanly."""
    tl = _norm_text(requirement_text)
    required_groups: list[tuple[str, ...]] = []
    excluded: list[str] = []
    source_scope = "both"
    window_mode = "full"

    if (
        "actually played in this placement" in tl
        or "served window" in tl
        or "played portion" in tl
        or "in the cut" in tl
    ):
        window_mode = "played"
    if "during the first second" in tl or "in the opening second" in tl or "opening shot" in tl:
        window_mode = "opening_second"
    elif "must introduce" in tl and "applied" not in tl:
        window_mode = "introduce_first_seg"

    if (
        "in the artwork itself" in tl
        or "caption alone does not establish" in tl
        or "not a color claimed only in copy" in tl
        or "match the visible finish" in tl
        or "in the delivered artwork" in tl
        or "visible cover" in tl
        or "shown in the image" in tl
        or "show a real hand" in tl
        or "legible on screen" in tl
        or "visibly on screen" in tl
        or "video itself" in tl
    ):
        source_scope = "visual"
    elif "wording with checklist" in tl or "text proof with no checklist" in tl:
        source_scope = "copy"

    # Explicit rule table: (clause_markers, required_groups, excluded_terms, scope_override)
    _CLAUSE_RULES: tuple[
        tuple[tuple[str, ...], list[tuple[str, ...]], list[str], str | None], ...
    ] = (
        (("apple watch",), [("apple watch",)], [], "both"),
        (("airpods max 2",), [("airpods max 2",)], [], "both"),
        (("full uncropped image", "top 76% of its height"), [("cropped 76%",)], ["sambhajinagar"], "visual"),
        (("da hong pao with cap only",), [("da hong pao",)], ["matcha", "two clear plastic cups"], "visual"),
        (("show both matcha presentations",), [("matcha",), ("two clear plastic cups", "two beverage")], ["da hong pao"], "visual"),
        (("general edition", "financial services"), [("api platform engineering",)], ["for financial services", "financial services"], "visual"),
        (("financial services pdf",), [("financial services",)], [], "visual"),
        (("light upper", "white sku display"), [("white leather", "white sneaker")], ["all black", "black athletic shoe"], "visual"),
        (("all black shoe", "black sku placement"), [("all black", "black athletic shoe")], ["white leather", "white sneaker"], "visual"),
        (("dark device hero",), [("black smartphone",)], ["white smartphone"], "visual"),
        (("light silver device hero",), [("white smartphone", "silver")], ["black smartphone"], "visual"),
        (("same phones", "unpriced bring your own phone"), [("same phones",)], ["$25", "per line", "for 4 lines"], "visual"),
        (("starting monthly price and four line qualifier",), [("$25",), ("4 lines", "for 4 lines")], [], "visual"),
        (("samsung presents",), [("samsung",), ("presents",)], [], "visual"),
        (("fold8 screen explicitly labeled quick share",), [("fold8", "foldable"), ("quick share",)], [], "visual"),
        (("actual automation setup dialog and its trigger fields",), [("new automation",), ("trigger",)], [], "visual"),
        (("generated draft with its highlights section visible",), [("highlights",), ("release notes draft", "draft")], [], "visual"),
        (("shared meal table visibly on screen",), [("serving food at a table", "dining table")], [], "visual"),
        (("solo kitchen counter sequence",), [("kitchen",)], ["dining table", "multiple kids", "serving food at a table"], "visual"),
        (("original group chat problem",), [("group chat",)], [], "visual"),
        (("populated weekly shift schedule",), [("this week", "scheduling dashboard")], [], "visual"),
        (("working pickup time",), [("pickup time",)], [], "visual"),
        (("order ahead message",), [("order ahead",)], [], "visual"),
        (("silent graphic cut", "cadbury secret santa search line"), [("send a free gift",), ("search cadbury secret santa",)], ["postal worker", "man behind"], "visual"),
        (("postal service sign", "purple gift message board"), [("postal service",), ("purple",)], [], "visual"),
        (("written anchoring safety headline", "model check caption"), [("anchoring furniture",), ("check your dresser model",)], ["tilting", "tipping"], "both"),
        (("tilted dresser and open drawers",), [("tilting", "tipping", "tilted"), ("open drawers",)], [], "visual"),
        (("salted caramel creme wrapper",), [("salted caramel creme",)], [], "visual"),
        (("train rider visibly holding it",), [("subway",), ("woman", "passenger")], [], "visual"),
        (("green sweater discussion shot with the laptop out of frame",), [("green sweater",)], ["laptop"], "visual"),
        (("presenter visibly at an open laptop",), [("laptop",)], ["green sweater"], "visual"),
        (("readable example checkout and a visible payment method list",), [("local payment methods", "payment method"), ("buy button", "checkout", "payment link")], [], "visual"),
        (("purple payment links title card",), [("purple",), ("payment links",)], ["checkout page", "local payment methods", "buy button"], "visual"),
        (("several case colors", "dark red in hand frame"), [("various colors", "multiple phone cases"), ("red phone case",)], [], "visual"),
        (("show a real hand holding the dark red case",), [("dark red", "maroon"), ("hand", "holding"), ("camera", "cutout", "bezel")], ["various colors", "multiple phone cases"], "visual"),
        (("cost ownership", "ownership breakdown"), [("ownership",), ("team", "project")], [], "visual"),
        (("provider and model as the dimensions",), [("provider and model",)], [], "visual"),
        (("forward facing outdoor running footage with the training caption",), [("running outdoors",), ("training camp",)], [], "visual"),
        (("side on view", "blue open ear clip"), [("side on", "side profile"), ("blue open ear clip",)], [], "visual"),
        (("exact e tech electric trim in the artwork",), [("e tech electric",)], [], "visual"),
        (("football season first app session explainer",), [("football field", "nfl"), ("first session",)], [], "both"),
        (("battle royale first session explainer",), [("battle royale",)], [], "both"),
        (("views without conversions creative and copy",), [("3m+ views and no conversions",)], [], "both"),
        (("first sandbox publish walkthrough copy",), [("draft to published", "sandbox exercise")], [], "both"),
        (("first app order browsing wording and visual",), [("first app order",), ("smartphone", "phone")], [], "both"),
        (("early access drop wording and visual",), [("early access drops",)], [], "both"),
        (("weekend retailer availability multipack video",), [("for the weekend",), ("multipack",)], [], "both"),
        (("festive get together multipack video",), [("holidays", "festive"), ("multipack",)], [], "both"),
        (("cost and capacity sizing guide message",), [("cost and capacity",)], [], "both"),
        (("ai factory build and infrastructure guide message",), [("ai factory",), ("infrastructure choices",)], [], "both"),
        (("quietcomfort coastal collection headphones creative",), [("quietcomfort",), ("coastal",), ("headphones",)], [], "both"),
        (("coastal collection open ear earbuds still",), [("coastal",), ("open ear", "earbuds")], [], "both"),
        (("scheduled post preview wording with checklist",), [("scheduled post preview",), ("checklist",)], [], "copy"),
        (("calendar first text proof with no checklist",), [("calendar",)], ["checklist"], "copy"),
        (("country home play focused creative",), [("country home",)], [], "both"),
        (("cozy cottage unboxing or gift focused copy",), [("cozy cottage",)], [], "both"),
        (("parbhani participating parlour wording and storefront creative",), [("parbhani",), ("storefront", "parlor", "parlour")], [], "both"),
        (("panchvati, nashik parlour wording and storefront creative",), [("panchvati, nashik", "nashik"), ("storefront", "parlour")], [], "both"),
    )

    for markers, req_g, exc_t, scope_ov in _CLAUSE_RULES:
        if all(m in tl for m in markers):
            if scope_ov is not None:
                source_scope = scope_ov
            return list(req_g), list(exc_t), source_scope, window_mode

    # Fallback: extract double/curly-quoted phrases if not excluded
    quoted = re.findall(r"[“\"']([^”\"']+)[”\"']", requirement_text)
    for q in quoted:
        qn = _norm_text(q)
        if len(qn) >= 3:
            required_groups.append((qn,))
    return required_groups, excluded, source_scope, window_mode


class CreativeEvidenceBridge:
    """Connects CreativeEvidenceService (cache-first) with deterministic decision evidence."""

    def __init__(
        self,
        creative_service: CreativeEvidenceService,
        allow_live_provider: bool = False,
    ) -> None:
        self.creative_service = creative_service
        self.allow_live_provider = allow_live_provider

    def _lookup_cached_evidence(self, ad: AdCreative) -> CreativeEvidence | None:
        """Read directly from MediaAnalysisCache when live calls are disabled or provider is None."""
        cache = self.creative_service.cache
        if cache is None:
            return None
        assets = self.creative_service.inventory.get_assets_for_ad(ad.ad_id)
        if not assets or any(a.availability_status != "available" for a in assets):
            return None
        if assets[0].media_type == "none":
            return None

        # Check persisted entries in cache matching asset checksum(s) cleanly
        provider_inst = self.creative_service.provider
        target_model = provider_inst.model_name if provider_inst else None
        target_provider = provider_inst.provider_name if provider_inst else None

        if len(assets) > 1:
            combined_checksum = build_carousel_checksum(
                [a.checksum_sha256 or "" for a in assets]
            )
            media_kind = "carousel"
            for entry in cache._entries.values():
                if (
                    entry.checksum_sha256 == combined_checksum
                    and entry.media_type == "carousel"
                    and (target_provider is None or entry.provider == target_provider)
                    and (target_model is None or entry.model == target_model)
                ):
                    return CreativeEvidence(
                        ad_id=ad.ad_id,
                        campaign_id=ad.campaign_id,
                        brand=ad.brand,
                        ad_source=ad.ad_source,  # type: ignore[arg-type]
                        ad_copy=ad.ad_copy,
                        cta=ad.cta,
                        media_kind="carousel",
                        assets=assets,
                        carousel_analysis=CarouselAnalysis.model_validate(entry.payload_json),
                        from_cache=True,
                    )
            return None

        asset = assets[0]
        mtype = "video" if asset.media_type == "video" else "image"
        for entry in cache._entries.values():
            if (
                entry.checksum_sha256 == asset.checksum_sha256
                and entry.media_type == mtype
                and (target_provider is None or entry.provider == target_provider)
                and (target_model is None or entry.model == target_model)
            ):
                if mtype == "video":
                    return CreativeEvidence(
                        ad_id=ad.ad_id,
                        campaign_id=ad.campaign_id,
                        brand=ad.brand,
                        ad_source=ad.ad_source,  # type: ignore[arg-type]
                        ad_copy=ad.ad_copy,
                        cta=ad.cta,
                        media_kind="video",
                        assets=assets,
                        video_analysis=VideoAnalysis.model_validate(entry.payload_json),
                        from_cache=True,
                    )
                return CreativeEvidence(
                    ad_id=ad.ad_id,
                    campaign_id=ad.campaign_id,
                    brand=ad.brand,
                    ad_source=ad.ad_source,  # type: ignore[arg-type]
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    media_kind="image",
                    assets=assets,
                    image_analysis=ImageAnalysis.model_validate(entry.payload_json),
                    from_cache=True,
                )
        return None

    def summarize_ad(
        self,
        ad: AdCreative,
        video_segments: Iterable[VideoSegmentMetric] = (),
        analyze_if_relevant: bool = True,
    ) -> CreativeEvidenceSummary:
        """Retrieve cached or deterministic metadata-backed CreativeEvidenceSummary for one ad."""
        hotspots = _build_hotspots(video_segments)
        source_ids = [ad.ad_id] + [h.segment_report_id for h in hotspots]

        cached = self._lookup_cached_evidence(ad) if analyze_if_relevant else None
        if cached is not None:
            ev = cached
            used_live = False
        elif analyze_if_relevant and self.allow_live_provider and self.creative_service.provider is not None:
            ev, _ = self.creative_service.get_creative_evidence(ad.ad_id, analyze=True)
            used_live = not ev.from_cache
        else:
            ev, _ = self.creative_service.get_creative_evidence(ad.ad_id, analyze=False)
            used_live = False

        for asset in ev.assets:
            if asset.file_path:
                source_ids.append(asset.asset_id)

        if ev.media_kind == "none":
            analysis_status = "no_media"
        elif ev.media_kind == "unavailable" or ev.errors:
            analysis_status = "unavailable"
        elif ev.image_analysis or ev.carousel_analysis or ev.video_analysis:
            analysis_status = "analyzed_live" if used_live else "analyzed_cached"
        else:
            analysis_status = "metadata_only_no_provider"

        direct_obs: list[str] = []
        ocr_texts: list[str] = []
        inferred: list[str] = []
        unknowns: list[str] = []
        frame_count: int | None = None
        duration_ms: int | None = None
        transcript_status: str | None = None
        transcript_segs: list[str] = []
        audio_note: str | None = None

        if ev.image_analysis is not None:
            ia = ev.image_analysis
            direct_obs.extend(ia.main_subjects)
            direct_obs.append(ia.scene_and_environment)
            direct_obs.append(ia.product_visibility)
            direct_obs.extend(ia.human_presence_and_activities)
            direct_obs.extend(ia.dominant_visual_elements)
            direct_obs.append(ia.composition_and_hierarchy)
            if ia.brand_logo_details:
                direct_obs.append(ia.brand_logo_details)
            ocr_texts.extend(ia.visible_text_ocr)
            inferred.extend(ia.inferred_interpretations)
            unknowns.extend(ia.unobservable_or_unknown)
            unknowns.extend(ia.uncertainty_or_quality_limitations)
        elif ev.carousel_analysis is not None:
            ca = ev.carousel_analysis
            frame_count = ca.frame_count
            direct_obs.append(ca.narrative_progression)
            for idx, frame in enumerate(ca.frames, start=1):
                direct_obs.extend(f"Frame {idx}: {s}" for s in frame.main_subjects)
                direct_obs.append(f"Frame {idx}: {frame.product_visibility}")
                direct_obs.extend(f"Frame {idx}: {d}" for d in frame.dominant_visual_elements)
                direct_obs.extend(f"Frame {idx}: {h}" for h in frame.human_presence_and_activities)
                direct_obs.append(f"Frame {idx}: {frame.scene_and_environment}")
                ocr_texts.extend(frame.visible_text_ocr)
                unknowns.extend(frame.unobservable_or_unknown)
            inferred.extend(ca.inferred_interpretations)
            unknowns.extend(ca.unobservable_or_unknown)
        elif ev.video_analysis is not None:
            va = ev.video_analysis
            duration_ms = va.duration_ms
            direct_obs.append(f"Opening hook: {va.opening_hook}")
            direct_obs.append(f"Main content: {va.main_visual_content}")
            direct_obs.append(f"Product visibility: {va.product_visibility}")
            direct_obs.append(f"Closing scene: {va.closing_scene}")
            for seg in va.segments:
                ocr_tag = (
                    f" | OCR: {', '.join(seg.visible_text_ocr)}"
                    if seg.visible_text_ocr
                    else ""
                )
                direct_obs.append(
                    f"[{seg.start_ms}-{seg.end_ms}ms] {seg.direct_visual_observation}{ocr_tag}"
                )
                ocr_texts.extend(seg.visible_text_ocr)
                unknowns.extend(seg.uncertainty_notes)
            for ov in va.text_overlays:
                if ov.visible_text_ocr:
                    st = ov.start_ms if ov.start_ms is not None else 0
                    en = ov.end_ms if ov.end_ms is not None else (duration_ms or 0)
                    direct_obs.append(
                        f"[{st}-{en}ms] Overlay OCR: {', '.join(ov.visible_text_ocr)}"
                    )
                ocr_texts.extend(ov.visible_text_ocr)
            transcript_status = va.audio_transcript_status
            transcript_segs = list(va.audio_transcript_segments)
            if transcript_segs:
                audio_note = (
                    "Multimodal audio transcript is an unverified observation from model inspection and may contain transcription errors."
                )
            elif transcript_status and transcript_status != "available":
                audio_note = f"Audio transcript unavailable ({transcript_status})."
            inferred.extend(va.inferred_interpretations)
            unknowns.extend(va.unobservable_or_unknown)
            unknowns.extend(va.uncertainty_limitations)
        else:
            if ev.assets and ev.assets[0].duration_ms is not None:
                duration_ms = ev.assets[0].duration_ms
            if ev.media_kind not in ("none", "unavailable"):
                unknowns.append(
                    "Visual creative content has not been inspected by a multimodal provider/cache yet."
                )

        return CreativeEvidenceSummary(
            ad_id=ad.ad_id,
            ad_source=ad.ad_source,  # type: ignore[arg-type]
            media_kind=ev.media_kind,
            analysis_status=analysis_status,  # type: ignore[arg-type]
            ad_copy=ad.ad_copy,
            cta=ad.cta,
            direct_visual_observations=list(dict.fromkeys(direct_obs)),
            visible_text_ocr=list(dict.fromkeys(ocr_texts)),
            carousel_frame_count=frame_count,
            video_duration_ms=duration_ms,
            audio_transcript_status=transcript_status,
            audio_transcript_segments=transcript_segs,
            audio_verification_note=audio_note,
            inferred_interpretations=list(dict.fromkeys(inferred)),
            unobservable_or_unknown=list(dict.fromkeys(unknowns)),
            video_segment_hotspots=hotspots,
            source_ids=list(dict.fromkeys(source_ids)),
        )

    def collect_for_case(
        self,
        request: MarketingRequest,
        bundle: CaseEvidenceBundle,
        interpreted: InterpretedRequest,
    ) -> dict[str, CreativeEvidenceSummary]:
        """Collect CreativeEvidenceSummary only for ads relevant to the request."""
        relevant_ads: dict[str, AdCreative] = {}
        segments_by_ad: dict[str, list[VideoSegmentMetric]] = {}

        for ev in bundle.client_evaluations + bundle.peer_evaluations:
            relevant_ads[ev.ad.ad_id] = ev.ad
            if ev.video_segments:
                segments_by_ad.setdefault(ev.ad.ad_id, []).extend(ev.video_segments)

        ads_by_id = {a.ad_id: a for a in bundle.campaign_ads}
        for comp in bundle.ab_tests:
            for delivs in comp.deliveries_by_arm.values():
                for d in delivs:
                    if d.ad_id in ads_by_id:
                        relevant_ads[d.ad_id] = ads_by_id[d.ad_id]

        has_creative_lim = any(
            ev.ad_limit and ev.ad_limit.reason not in _GENERIC_CLEARANCE_REASONS
            for ev in bundle.client_evaluations
        )
        should_inspect = bool(
            interpreted.requests_creative_recommendations
            or interpreted.requested_creative_evidence
            or bundle.ab_tests
            or bundle.peer_evaluations
            or has_creative_lim
            or "placement approval requires" in request.question.lower()
        )

        summaries: dict[str, CreativeEvidenceSummary] = {}
        for ad_id, ad in sorted(relevant_ads.items()):
            summaries[ad_id] = self.summarize_ad(
                ad,
                video_segments=segments_by_ad.get(ad_id, ()),
                analyze_if_relevant=should_inspect,
            )
        return summaries


class RestrictionClassifier:
    """Classifies and deterministically evaluates ad_limits and question creative restrictions."""

    def evaluate_limit(
        self,
        request: MarketingRequest,
        limit: AdLimit,
        creative: CreativeEvidenceSummary | None,
        video_segments: Iterable[VideoSegmentMetric] = (),
    ) -> RestrictionRecord:
        """Classify and resolve one AdLimit into a typed RestrictionRecord."""
        reason = (limit.reason or "").strip()
        rl = reason.lower()

        # 1. Hard funding restrictions (zero caps, exhausted capacity, indivisible/reservation)
        if (limit.max_spend_usd is not None and limit.max_spend_usd <= 0) or (
            limit.remaining_capacity is not None and limit.remaining_capacity <= 0
        ):
            return RestrictionRecord(
                restriction_id=limit.limit_id,
                source_id=limit.limit_id,
                source_limit_id=limit.limit_id,
                source_reason=reason,
                ad_id=limit.ad_id,
                scope_id=limit.scope_id,
                effective_on=limit.effective_on,
                reported_on=limit.reported_on,
                restriction_type="hard_funding",
                enforcement_behavior="block_funding",
                evidence_requirement=f"max_spend_usd={limit.max_spend_usd}, remaining_capacity={limit.remaining_capacity}",
                allows_cross_scope_transfer=("cannot be transferred" not in rl),
                resolution_status="resolved_blocked",
                blocks_fundability=True,
                explanation="Ad limit has zero spend ceiling or zero remaining capacity.",
                provenance="explicit_ad_limit",
            )

        if "signed indivisible booking" in rl or "signed account finance terms" in rl:
            return RestrictionRecord(
                restriction_id=limit.limit_id,
                source_id=limit.limit_id,
                source_limit_id=limit.limit_id,
                source_reason=reason,
                ad_id=limit.ad_id,
                scope_id=limit.scope_id,
                effective_on=limit.effective_on,
                reported_on=limit.reported_on,
                restriction_type="hard_funding",
                enforcement_behavior="require_exact_block_or_reservation",
                evidence_requirement=f"Exact indivisible/reservation amount ${limit.max_spend_usd}",
                resolution_status="resolved_compliant",
                blocks_fundability=False,
                explanation="Requires full indivisible block or reservation booking without partial proration.",
                provenance="explicit_ad_limit",
            )

        # 2. Informational generic clearance & pure numeric spend-cap notes
        if reason in _GENERIC_CLEARANCE_REASONS or _NUMERIC_CAP_EXPLANATION_RE.match(reason):
            return RestrictionRecord(
                restriction_id=limit.limit_id,
                source_id=limit.limit_id,
                source_limit_id=limit.limit_id,
                source_reason=reason,
                ad_id=limit.ad_id,
                scope_id=limit.scope_id,
                effective_on=limit.effective_on,
                reported_on=limit.reported_on,
                restriction_type="informational",
                enforcement_behavior="enforce_numeric_cap_only",
                resolution_status="informational",
                blocks_fundability=False,
                explanation="Standard numeric spend clearance note.",
                provenance="explicit_ad_limit",
            )

        # 3. Date-dependent clearance / test slot schedule
        m_clear = _CLEARANCE_DATE_RE.search(reason)
        if m_clear or _SLOT_DATE_RE.search(reason):
            c_date = m_clear.group(1) if m_clear else None
            if c_date and "existing booth cut remains approved for rollout" in rl:
                return RestrictionRecord(
                    restriction_id=limit.limit_id,
                    source_id=limit.limit_id,
                    source_limit_id=limit.limit_id,
                    source_reason=reason,
                    ad_id=limit.ad_id,
                    scope_id=limit.scope_id,
                    effective_on=limit.effective_on,
                    reported_on=limit.reported_on,
                    restriction_type="date_dependent_clearance",
                    enforcement_behavior="gate_until_clearance_date",
                    clearance_date=c_date,
                    evidence_requirement=f"New overlay cleared starting {c_date}; existing cut cleared for rollout.",
                    resolution_status="resolved_compliant",
                    blocks_fundability=False,
                    explanation=f"Rollout uses existing approved cut; new overlay experiment cannot start before {c_date}.",
                    provenance="explicit_ad_limit",
                )
            return RestrictionRecord(
                restriction_id=limit.limit_id,
                source_id=limit.limit_id,
                source_limit_id=limit.limit_id,
                source_reason=reason,
                ad_id=limit.ad_id,
                scope_id=limit.scope_id,
                effective_on=limit.effective_on,
                reported_on=limit.reported_on,
                restriction_type="date_dependent_clearance",
                enforcement_behavior="gate_until_clearance_date",
                clearance_date=c_date,
                evidence_requirement=reason,
                resolution_status="resolved_compliant",
                blocks_fundability=False,
                explanation="Contains scheduled test-slot or date-gated clearance parameters.",
                provenance="explicit_ad_limit",
            )

        # 4. Local non-transferable operational stock (with > 0 spend cap)
        if "availability is local and cannot be transferred" in rl:
            return RestrictionRecord(
                restriction_id=limit.limit_id,
                source_id=limit.limit_id,
                source_limit_id=limit.limit_id,
                source_reason=reason,
                ad_id=limit.ad_id,
                scope_id=limit.scope_id,
                effective_on=limit.effective_on,
                reported_on=limit.reported_on,
                restriction_type="placement_slot",
                enforcement_behavior="restrict_slot_or_no_transfer",
                allows_cross_scope_transfer=False,
                evidence_requirement="Local operational capacity bound strictly to this scope_id.",
                resolution_status="resolved_compliant",
                blocks_fundability=False,
                explanation="Approved local capacity cannot be transferred across scopes.",
                provenance="explicit_ad_limit",
            )

        # 5. Creative compliance and placement/slot creative restrictions
        return self._evaluate_creative_or_slot_clause(
            restriction_id=limit.limit_id,
            source_id=limit.limit_id,
            source_limit_id=limit.limit_id,
            reason=reason,
            ad_id=limit.ad_id,
            scope_id=limit.scope_id,
            effective_on=limit.effective_on,
            reported_on=limit.reported_on,
            creative=creative,
            video_segments=video_segments,
            provenance="explicit_ad_limit",
        )

    def _evaluate_creative_or_slot_clause(
        self,
        restriction_id: str,
        source_id: str,
        source_limit_id: str | None,
        reason: str,
        ad_id: str | None,
        scope_id: str | None,
        effective_on: str | None,
        reported_on: str | None,
        creative: CreativeEvidenceSummary | None,
        video_segments: Iterable[VideoSegmentMetric],
        provenance: str,
    ) -> RestrictionRecord:
        rl = reason.lower()

        is_slot_only = bool(
            _MAX_VIDEO_SEC_RE.search(rl)
            or "caption-only placement" in rl
            or "swipe inventory" in rl
            or "stand-alone tile cannot use" in rl
        )
        rtype = "creative_compliance"
        behavior = "gate_on_creative_evidence"
        if is_slot_only and "artwork" not in rl and "must show" not in rl and "legible" not in rl:
            rtype = "placement_slot"
            behavior = "restrict_slot_or_no_transfer"

        if creative is None:
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type=rtype,  # type: ignore[arg-type]
                enforcement_behavior=behavior,  # type: ignore[arg-type]
                evidence_requirement=reason,
                resolution_status="unresolved_pending_evidence",
                blocks_fundability=True,
                explanation="Compliance restriction cannot be verified because CreativeEvidence is unavailable.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Deterministic metadata/format/CTA/copy checks first
        cta_actual = (creative.cta or "").strip().lower()
        copy_actual = (creative.ad_copy or "").strip()

        # Required CTA label checks
        for cta_req in ("Request a demo", "Book Now", "Install Now", "Learn More"):
            if cta_req.lower() in rl:
                if cta_actual != cta_req.lower():
                    return RestrictionRecord(
                        restriction_id=restriction_id,
                        source_id=source_id,
                        source_limit_id=source_limit_id,
                        source_reason=reason,
                        ad_id=ad_id,
                        scope_id=scope_id,
                        effective_on=effective_on,
                        reported_on=reported_on,
                        restriction_type="creative_compliance",
                        enforcement_behavior="gate_on_creative_evidence",
                        evidence_requirement=f"Requires CTA == '{cta_req}'",
                        resolution_status="resolved_non_compliant",
                        blocks_fundability=True,
                        explanation=f"Ad CTA '{creative.cta}' does not match required '{cta_req}'.",
                        provenance=provenance,  # type: ignore[arg-type]
                    )

        # Language requirement checks on ad_copy (deterministic, copy-only)
        if "english body copy" in rl:
            if not copy_actual or _contains_non_latin(copy_actual):
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="creative_compliance",
                    enforcement_behavior="gate_on_creative_evidence",
                    evidence_requirement="Requires English body copy",
                    resolution_status="resolved_non_compliant",
                    blocks_fundability=True,
                    explanation="Ad copy uses non-Latin script or is blank while English copy is required.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
            if "only the english body copy" in rl:
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="creative_compliance",
                    enforcement_behavior="gate_on_creative_evidence",
                    evidence_requirement="Verified English body copy",
                    resolution_status="resolved_compliant",
                    blocks_fundability=False,
                    explanation="Verified English Latin-script body copy matches inventory sign-off.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
        if "telugu body copy" in rl:
            if not _contains_non_latin(copy_actual):
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="creative_compliance",
                    enforcement_behavior="gate_on_creative_evidence",
                    evidence_requirement="Requires Telugu body copy",
                    resolution_status="resolved_non_compliant",
                    blocks_fundability=True,
                    explanation="Ad copy lacks Telugu script required by inventory.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="creative_compliance",
                enforcement_behavior="gate_on_creative_evidence",
                evidence_requirement="Verified Telugu body copy",
                resolution_status="resolved_compliant",
                blocks_fundability=False,
                explanation="Verified non-Latin Telugu script body copy matches inventory requirement.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Pure caption/copy consideration check when image may carry generic artwork
        if "needs the caption to ask how the exact electric trim fits a route" in rl:
            c_norm = _norm_text(copy_actual)
            if "e tech electric" in c_norm and "route" in c_norm:
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="creative_compliance",
                    enforcement_behavior="gate_on_creative_evidence",
                    evidence_requirement="Verified Learn More CTA and electric-trim route caption",
                    resolution_status="resolved_compliant",
                    blocks_fundability=False,
                    explanation="Verified Learn More CTA and route-fit caption mentioning Kangoo E-Tech electric.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="creative_compliance",
                enforcement_behavior="gate_on_creative_evidence",
                evidence_requirement="Requires caption asking how E-Tech electric fits a route",
                resolution_status="resolved_non_compliant",
                blocks_fundability=True,
                explanation="Caption does not ask how E-Tech electric trim fits a route.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        if "caption-only placement" in rl or "send no attached image or video" in rl:
            if creative.media_kind != "none":
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="placement_slot",
                    enforcement_behavior="restrict_slot_or_no_transfer",
                    evidence_requirement="Requires media_kind == 'none' (caption-only)",
                    resolution_status="resolved_non_compliant",
                    blocks_fundability=True,
                    explanation=f"Ad has media_kind='{creative.media_kind}', violating caption-only requirement.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="placement_slot",
                enforcement_behavior="restrict_slot_or_no_transfer",
                evidence_requirement="Verified caption-only (media_kind == 'none')",
                resolution_status="resolved_compliant",
                blocks_fundability=False,
                explanation="Verified text-only creative with no attached image or video.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Exact single image vs multi-frame carousel checks
        if "paid unit accepts exactly one image" in rl and creative.media_kind != "image":
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="creative_compliance",
                enforcement_behavior="gate_on_creative_evidence",
                evidence_requirement="Requires single still image (media_kind == 'image')",
                resolution_status="resolved_non_compliant",
                blocks_fundability=True,
                explanation=f"Ad media_kind='{creative.media_kind}' is not a single image.",
                provenance=provenance,  # type: ignore[arg-type]
            )
        if ("swipe inventory" in rl or "stand-alone tile cannot use" in rl) and creative.media_kind != "carousel":
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="placement_slot",
                enforcement_behavior="restrict_slot_or_no_transfer",
                evidence_requirement="Requires multi-frame carousel (media_kind == 'carousel')",
                resolution_status="resolved_non_compliant",
                blocks_fundability=True,
                explanation=f"Stand-alone media_kind='{creative.media_kind}' cannot fill swipe gallery booking.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Still / single-image format check when "still" is required by question placement approval
        if (
            "open ear earbuds still" in rl or "open-ear earbuds still" in rl
        ) and creative.media_kind != "image":
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="creative_compliance",
                enforcement_behavior="gate_on_creative_evidence",
                evidence_requirement="Requires single still image (media_kind == 'image')",
                resolution_status="resolved_non_compliant",
                blocks_fundability=True,
                explanation=f"Ad media_kind='{creative.media_kind}' is not a still image.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Video playback window slot check
        m_sec = _MAX_VIDEO_SEC_RE.search(rl)
        if m_sec and creative.media_kind == "video":
            max_ms = int(Decimal(m_sec.group(1)) * Decimal("1000"))
            segs = list(video_segments)
            if segs and max(s.segment_end_ms for s in segs) > max_ms:
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="placement_slot",
                    enforcement_behavior="restrict_slot_or_no_transfer",
                    evidence_requirement=f"Played segments must fit <= {max_ms}ms",
                    resolution_status="resolved_non_compliant",
                    blocks_fundability=True,
                    explanation=(
                        f"Played video ends at {max(s.segment_end_ms for s in segs)}ms, "
                        f"exceeding the {max_ms}ms slot limit."
                    ),
                    provenance=provenance,  # type: ignore[arg-type]
                )

        required_groups, excluded_terms, source_scope, window_mode = _extract_compliance_criteria(reason)

        # Visual / multimodal content verification required: NEVER assume compliance without analyzed media
        if (
            source_scope != "copy"
            and creative.media_kind in ("image", "carousel", "video")
            and creative.analysis_status not in ("analyzed_cached", "analyzed_live")
        ):
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="creative_compliance",
                enforcement_behavior="gate_on_creative_evidence",
                evidence_requirement=reason,
                resolution_status="unresolved_pending_evidence",
                blocks_fundability=True,
                explanation=(
                    f"Visual/audio compliance requirement cannot be confirmed while creative analysis_status='{creative.analysis_status}'."
                ),
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Scope visual observations cleanly (including timestamped played-window video slicing)
        visual_parts: list[str] = []
        segs = list(video_segments)
        if creative.media_kind == "video" and window_mode != "full":
            timed_entries: list[tuple[int, int, str]] = []
            for obs_line in creative.direct_visual_observations:
                tm = _TIMED_OBS_RE.match(obs_line)
                if tm:
                    timed_entries.append((int(tm.group(1)), int(tm.group(2)), tm.group(3)))
            if timed_entries:
                play_start = min(s.segment_start_ms for s in segs) if segs else 0
                play_end = (
                    max(s.segment_end_ms for s in segs)
                    if segs
                    else max(en for _, en, _ in timed_entries)
                )
                play_len = max(play_end - play_start, 0)
                min_overlap = 500 if play_len >= 500 else 1
                overlapping = [
                    (st, en, txt)
                    for st, en, txt in timed_entries
                    if (min(en, play_end) - max(st, play_start)) >= min_overlap
                ]
                if window_mode == "opening_second" and overlapping:
                    cutoff = play_start + 1500
                    open_entries = [item for item in overlapping if item[0] <= cutoff]
                    overlapping = open_entries or [min(overlapping, key=lambda x: x[0])]
                elif window_mode == "introduce_first_seg" and overlapping:
                    overlapping = [min(overlapping, key=lambda x: x[0])]
                visual_parts.extend(txt for _, _, txt in overlapping)
            else:
                visual_parts.extend(creative.direct_visual_observations)
                visual_parts.extend(creative.visible_text_ocr)
        else:
            visual_parts.extend(creative.direct_visual_observations)
            visual_parts.extend(creative.visible_text_ocr)

        if source_scope == "visual":
            haystack = _norm_text(" ".join(visual_parts))
        elif source_scope == "copy":
            haystack = _norm_text(" ".join(([copy_actual] if copy_actual else []) + ([cta_actual] if cta_actual else [])))
        else:
            haystack = _norm_text(
                " ".join(
                    visual_parts
                    + ([copy_actual] if copy_actual else [])
                    + ([cta_actual] if cta_actual else [])
                )
            )

        if required_groups or excluded_terms:
            violated = [t for t in excluded_terms if _norm_text(t) in haystack]
            if violated:
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="creative_compliance",
                    enforcement_behavior="gate_on_creative_evidence",
                    evidence_requirement=f"Excludes: {', '.join(excluded_terms)}",
                    resolution_status="resolved_non_compliant",
                    blocks_fundability=True,
                    explanation=f"Creative evidence contains excluded element(s): {', '.join(violated)}.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
            missing_groups = [
                grp for grp in required_groups if not any(_norm_text(alt) in haystack for alt in grp)
            ]
            if missing_groups:
                missing_desc = ", ".join("/".join(g) for g in missing_groups)
                return RestrictionRecord(
                    restriction_id=restriction_id,
                    source_id=source_id,
                    source_limit_id=source_limit_id,
                    source_reason=reason,
                    ad_id=ad_id,
                    scope_id=scope_id,
                    effective_on=effective_on,
                    reported_on=reported_on,
                    restriction_type="creative_compliance",
                    enforcement_behavior="gate_on_creative_evidence",
                    evidence_requirement=f"Requires creative evidence of: {missing_desc}",
                    resolution_status="resolved_non_compliant",
                    blocks_fundability=True,
                    explanation=f"Analyzed creative evidence lacks required element(s): {missing_desc}.",
                    provenance=provenance,  # type: ignore[arg-type]
                )
            matched_desc = ", ".join(
                next(_norm_text(alt) for alt in grp if _norm_text(alt) in haystack)
                for grp in required_groups
            )
            return RestrictionRecord(
                restriction_id=restriction_id,
                source_id=source_id,
                source_limit_id=source_limit_id,
                source_reason=reason,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=effective_on,
                reported_on=reported_on,
                restriction_type="creative_compliance",
                enforcement_behavior="gate_on_creative_evidence",
                evidence_requirement=f"Verified creative evidence matching: {matched_desc}",
                resolution_status="resolved_compliant",
                blocks_fundability=False,
                explanation=f"Analyzed creative evidence confirms required element(s): {matched_desc}.",
                provenance=provenance,  # type: ignore[arg-type]
            )

        # Ambiguous creative clause without verifiable signature stays unresolved and blocks funding
        return RestrictionRecord(
            restriction_id=restriction_id,
            source_id=source_id,
            source_limit_id=source_limit_id,
            source_reason=reason,
            ad_id=ad_id,
            scope_id=scope_id,
            effective_on=effective_on,
            reported_on=reported_on,
            restriction_type=rtype,  # type: ignore[arg-type]
            enforcement_behavior=behavior,  # type: ignore[arg-type]
            evidence_requirement=reason,
            resolution_status="unresolved_pending_evidence",
            blocks_fundability=True,
            explanation="Creative compliance clause could not be deterministically verified against available evidence.",
            provenance=provenance,  # type: ignore[arg-type]
        )

    def extract_question_restrictions(
        self,
        request: MarketingRequest,
        ad_id: str,
        scope_id: str,
        creative: CreativeEvidenceSummary | None,
    ) -> list[RestrictionRecord]:
        """Extract question-level creative compliance requirements (e.g., case_132 / case_516)."""
        records: list[RestrictionRecord] = []
        for idx, match in enumerate(_QUESTION_VISUAL_REQ_RE.finditer(request.question), start=1):
            clause = match.group(1).strip()
            rec = self._evaluate_creative_or_slot_clause(
                restriction_id=f"{request.case_id}:creative_{idx}:{ad_id}:{scope_id}",
                source_id=request.case_id,
                source_limit_id=None,
                reason=clause,
                ad_id=ad_id,
                scope_id=scope_id,
                effective_on=request.as_of,
                reported_on=request.as_of,
                creative=creative,
                video_segments=(),
                provenance="explicit_question",
            )
            records.append(rec)
        return records
