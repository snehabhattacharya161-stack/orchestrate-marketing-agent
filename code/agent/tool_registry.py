"""Controlled read-only tool registry wrapping Phase 1 MarketingDataEngine."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from data_engine import CaseEvidenceBundle, MarketingDataEngine

from .exceptions import ToolExecutionError, ToolValidationError, UnknownToolError
from .schemas import ToolCall, ToolDefinition, ToolResult

if TYPE_CHECKING:
    from multimodal import CreativeEvidenceService


class _CampaignBriefArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaign_id: str = Field(min_length=1, description="Campaign identifier such as campaign_01.")


class _CaseIdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, description="Request case identifier such as case_01.")


class _ScopesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, description="Request case identifier.")
    include_ineligible: bool = Field(
        default=True,
        description="Whether to include ineligible scopes alongside eligible ones.",
    )


class _AdsDeliveriesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, description="Request case identifier.")
    include_peer: bool = Field(
        default=True,
        description="Whether to include peer/competitor ads and benchmark deliveries.",
    )


class _OutcomeSecondaryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, description="Request case identifier.")
    ad_id: str | None = Field(default=None, description="Optional ad_id filter.")
    scope_id: str | None = Field(default=None, description="Optional scope_id filter.")


class _VideoSegmentsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, description="Request case identifier.")
    delivery_id: str | None = Field(default=None, description="Optional delivery_id filter.")


class _AdIdArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ad_id: str = Field(min_length=1, description="Advertisement identifier such as ad_13.")


class _AssetInventoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ad_id: str | None = Field(default=None, description="Optional ad_id filter.")
    campaign_id: str | None = Field(default=None, description="Optional campaign_id filter.")


class _RegisteredTool:
    """Internal binding of a tool definition, Pydantic arg model, and handler."""

    def __init__(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        handler: Callable[[BaseModel], dict[str, Any]],
    ) -> None:
        self.name = name
        self.description = description
        self.args_model = args_model
        self.handler = handler

    def to_definition(self) -> ToolDefinition:
        """Export provider-agnostic ToolDefinition."""
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters_json_schema=self.args_model.model_json_schema(),
        )


class ToolRegistry:
    """Allowlisted, read-only tool registry backed by MarketingDataEngine."""

    def __init__(
        self,
        data_engine: MarketingDataEngine,
        creative_service: CreativeEvidenceService | None = None,
    ) -> None:
        """Initialize the registry and register all read-only data & creative tools."""
        self.data_engine = data_engine
        self._creative_service = creative_service
        self._bundle_cache: dict[str, CaseEvidenceBundle] = {}
        self._tools: dict[str, _RegisteredTool] = {}
        self._register_default_tools()

    def _get_creative_service(self) -> "CreativeEvidenceService":
        """Lazily initialize inventory-backed CreativeEvidenceService if not injected."""
        if self._creative_service is None:
            from multimodal import CreativeEvidenceService

            self._creative_service = CreativeEvidenceService.from_repo_root(
                self.data_engine.paths.repo_root
            )
        return self._creative_service

    def _get_bundle(self, case_id: str) -> CaseEvidenceBundle:
        """Retrieve and cache the CaseEvidenceBundle for case_id."""
        if case_id not in self._bundle_cache:
            req = self.data_engine.get_request_by_id(case_id, include_sample=True)
            self._bundle_cache[case_id] = self.data_engine.build_case_bundle(req)
        return self._bundle_cache[case_id]

    def _register(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        handler: Callable[[Any], dict[str, Any]],
    ) -> None:
        """Register one validated tool."""
        self._tools[name] = _RegisteredTool(name, description, args_model, handler)

    def _register_default_tools(self) -> None:
        """Register the controlled set of Phase 1-backed marketing evidence tools."""
        self._register(
            name="get_campaign_brief",
            description="Retrieve the campaign brief metadata, qualifying outcome definition, and budget text for a campaign_id.",
            args_model=_CampaignBriefArgs,
            handler=self._handle_campaign_brief,
        )
        self._register(
            name="get_case_evidence_bundle",
            description="Retrieve a high-level summary of scopes, evaluated ads, peer ads, A/B comparisons, and source IDs for a case_id.",
            args_model=_CaseIdArgs,
            handler=self._handle_case_bundle,
        )
        self._register(
            name="get_eligible_scopes",
            description="Retrieve client market, audience, placement, eligibility flag, and scope spend limits for a case_id.",
            args_model=_ScopesArgs,
            handler=self._handle_eligible_scopes,
        )
        self._register(
            name="get_ads_and_deliveries",
            description="Retrieve campaign and optional peer ad creatives (copy, CTA, split media paths) and delivery records up to as_of.",
            args_model=_AdsDeliveriesArgs,
            handler=self._handle_ads_and_deliveries,
        )
        self._register(
            name="get_outcome_and_secondary_metrics",
            description="Retrieve primary objective and secondary guardrail metrics, statuses, settlement dates, and source IDs for a case_id.",
            args_model=_OutcomeSecondaryArgs,
            handler=self._handle_outcome_and_secondary,
        )
        self._register(
            name="get_ab_test_comparisons",
            description="Retrieve completed A/B test arms, varied/fixed elements, and pooled arm metrics for a case_id.",
            args_model=_CaseIdArgs,
            handler=self._handle_ab_tests,
        )
        self._register(
            name="get_video_segment_metrics",
            description="Retrieve timestamped video playback retention and CTA click metrics up to as_of for a case_id.",
            args_model=_VideoSegmentsArgs,
            handler=self._handle_video_segments,
        )
        self._register(
            name="get_capacity_and_spend_constraints",
            description="Retrieve funding eligibility, scope caps, active ad limits, and separate operational remaining_capacity details.",
            args_model=_CaseIdArgs,
            handler=self._handle_capacity_constraints,
        )
        self._register(
            name="get_creative_evidence",
            description="Retrieve full CreativeEvidence (assets, copy, CTA, and image/carousel/video observations) for an ad_id.",
            args_model=_AdIdArgs,
            handler=self._handle_creative_evidence,
        )
        self._register(
            name="get_image_or_carousel_observations",
            description="Retrieve structured ImageAnalysis or ordered CarouselAnalysis observations for an ad_id.",
            args_model=_AdIdArgs,
            handler=self._handle_image_or_carousel_observations,
        )
        self._register(
            name="get_video_observations",
            description="Retrieve structured VideoAnalysis and millisecond-timestamped segment observations for an ad_id.",
            args_model=_AdIdArgs,
            handler=self._handle_video_observations,
        )
        self._register(
            name="get_media_asset_inventory",
            description="Retrieve deterministic media asset inventory, checksums, and availability status filtered by ad_id or campaign_id.",
            args_model=_AssetInventoryArgs,
            handler=self._handle_media_asset_inventory,
        )

    def list_definitions(self) -> list[ToolDefinition]:
        """Return ToolDefinitions for all registered tools in deterministic order."""
        return [self._tools[name].to_definition() for name in sorted(self._tools)]

    def execute(self, call: ToolCall) -> ToolResult:
        """Validate tool name & arguments and return a structured ToolResult.

        Raises UnknownToolError, ToolValidationError, or ToolExecutionError on errors.
        """
        tool = self._tools.get(call.name)
        if tool is None:
            raise UnknownToolError(f"Unknown tool requested: {call.name}")

        try:
            validated_args = tool.args_model.model_validate(call.arguments)
        except ValidationError as exc:
            raise ToolValidationError(
                f"Invalid arguments for tool '{call.name}': {exc}"
            ) from exc

        try:
            output = tool.handler(validated_args)
        except KeyError as exc:
            raise ToolExecutionError(f"Record not found in '{call.name}': {exc}") from exc
        except Exception as exc:
            raise ToolExecutionError(
                f"Unexpected failure in tool '{call.name}': {exc}"
            ) from exc

        return ToolResult(call_id=call.call_id, name=call.name, ok=True, output=output)

    def _handle_campaign_brief(self, args: _CampaignBriefArgs) -> dict[str, Any]:
        brief = self.data_engine.get_campaign_brief(args.campaign_id)
        if brief is None:
            raise KeyError(args.campaign_id)
        return {
            "campaign_id": brief.campaign_id,
            "title": brief.title,
            "about": brief.about,
            "primary_metric_text": brief.primary_metric_text,
            "qualifying_outcome_text": brief.qualifying_outcome_text,
            "total_budget_text": brief.total_budget_text,
            "testing_allowance_text": brief.testing_allowance_text,
            "decision_deadline_text": brief.decision_deadline_text,
        }

    def _handle_case_bundle(self, args: _CaseIdArgs) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        return {
            "case_id": bundle.request.case_id,
            "campaign_id": bundle.request.campaign_id,
            "as_of": bundle.request.as_of,
            "decision_deadline": bundle.request.decision_deadline,
            "budget_usd": bundle.request.budget_usd,
            "objective": bundle.request.objective,
            "success_event": bundle.request.success_event,
            "client_scope_ids": [s.scope_id for s in bundle.client_scopes],
            "eligible_scope_ids": [
                s.scope_id for s in bundle.client_scopes if s.is_client_eligible
            ],
            "client_ad_scope_pairs": [
                {"ad_id": ev.ad.ad_id, "scope_id": ev.scope.scope_id, "fundable": ev.capacity.fundable}
                for ev in bundle.client_evaluations
            ],
            "peer_ad_ids": sorted({ev.ad.ad_id for ev in bundle.peer_evaluations}),
            "ab_test_ids": [c.comparison_id for c in bundle.ab_tests],
            "source_ids": list(bundle.source_ids),
        }

    def _handle_eligible_scopes(self, args: _ScopesArgs) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        scopes = [
            s
            for s in bundle.client_scopes
            if args.include_ineligible or s.is_client_eligible
        ]
        return {
            "case_id": args.case_id,
            "scopes": [
                {
                    "scope_id": s.scope_id,
                    "eligible": s.eligible,
                    "is_client_eligible": s.is_client_eligible,
                    "max_spend_usd": s.max_spend_usd,
                    "country": s.country,
                    "region": s.region,
                    "audience": s.audience,
                    "platform": s.platform,
                    "channel": s.channel,
                    "device": s.device,
                    "os": s.os,
                    "language": s.language,
                    "age_band": s.age_band,
                }
                for s in scopes
            ],
        }

    def _handle_ads_and_deliveries(self, args: _AdsDeliveriesArgs) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        ads = [
            {
                "ad_id": ad.ad_id,
                "campaign_id": ad.campaign_id,
                "ad_source": ad.ad_source,
                "brand": ad.brand,
                "ad_copy": ad.ad_copy,
                "cta": ad.cta,
                "media_files": list(ad.media_files),
            }
            for ad in bundle.campaign_ads
            if args.include_peer or not ad.is_peer
        ]
        evals = list(bundle.client_evaluations)
        if args.include_peer:
            evals.extend(bundle.peer_evaluations)
        deliveries = []
        for ev in evals:
            for d in ev.deliveries:
                deliveries.append(
                    {
                        "delivery_id": d.delivery_id,
                        "ad_id": d.ad_id,
                        "scope_id": d.scope_id,
                        "ad_source": ev.ad.ad_source,
                        "delivery_date": d.delivery_date,
                        "impressions": d.impressions,
                        "clicks": d.clicks,
                        "interactions": d.interactions,
                        "video_starts": d.video_starts,
                        "spend_usd": d.spend_usd,
                    }
                )
        return {"case_id": args.case_id, "ads": ads, "deliveries": deliveries}

    def _handle_outcome_and_secondary(
        self,
        args: _OutcomeSecondaryArgs,
    ) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        items = []
        for ev in bundle.client_evaluations:
            if args.ad_id and ev.ad.ad_id != args.ad_id:
                continue
            if args.scope_id and ev.scope.scope_id != args.scope_id:
                continue
            items.append(
                {
                    "ad_id": ev.ad.ad_id,
                    "scope_id": ev.scope.scope_id,
                    "spend_usd": ev.spend_usd,
                    "qualifying_outcomes": ev.qualifying_outcomes,
                    "outcomes_status": ev.outcomes_status,
                    "primary": asdict(ev.primary),
                    "secondary": asdict(ev.secondary),
                    "funnel_reports": [
                        {
                            "report_id": r.report_id,
                            "delivery_id": r.delivery_id,
                            "event": r.event,
                            "count": r.count,
                            "reported_on": r.reported_on,
                        }
                        for r in ev.funnel_reports
                    ],
                    "source_ids": list(ev.source_ids),
                }
            )
        return {"case_id": args.case_id, "evaluations": items}

    def _handle_ab_tests(self, args: _CaseIdArgs) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        comparisons = []
        for comp in bundle.ab_tests:
            arms_summary = {}
            for arm_id, records in comp.arms.items():
                metrics = comp.arm_metrics[arm_id]
                arms_summary[arm_id] = {
                    "delivery_ids": list(metrics["delivery_ids"]),  # type: ignore[arg-type]
                    "ad_ids": list(metrics["ad_ids"]),  # type: ignore[arg-type]
                    "spend_usd": metrics["spend_usd"],
                    "qualifying_outcomes": metrics["qualifying_outcomes"],
                    "primary": asdict(metrics["primary"]),  # type: ignore[arg-type]
                    "secondary": asdict(metrics["secondary"]),  # type: ignore[arg-type]
                    "assignment_method": records[0].assignment_method if records else "",
                    "changed_element": records[0].changed_element if records else "",
                    "held_fixed": records[0].held_fixed if records else "",
                }
            comparisons.append(
                {
                    "comparison_id": comp.comparison_id,
                    "reported_on": comp.reported_on,
                    "arms": arms_summary,
                    "source_ids": list(comp.source_ids),
                }
            )
        return {"case_id": args.case_id, "comparisons": comparisons}

    def _handle_video_segments(self, args: _VideoSegmentsArgs) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        segments = []
        for ev in bundle.client_evaluations + bundle.peer_evaluations:
            for seg in ev.video_segments:
                if args.delivery_id and seg.delivery_id != args.delivery_id:
                    continue
                segments.append(
                    {
                        "segment_report_id": seg.segment_report_id,
                        "delivery_id": seg.delivery_id,
                        "ad_id": ev.ad.ad_id,
                        "scope_id": ev.scope.scope_id,
                        "segment_start_ms": seg.segment_start_ms,
                        "segment_end_ms": seg.segment_end_ms,
                        "playbacks_at_start": seg.playbacks_at_start,
                        "playbacks_at_end": seg.playbacks_at_end,
                        "cta_clicks": seg.cta_clicks,
                        "reported_on": seg.reported_on,
                    }
                )
        return {"case_id": args.case_id, "video_segments": segments}

    def _handle_capacity_constraints(self, args: _CaseIdArgs) -> dict[str, Any]:
        bundle = self._get_bundle(args.case_id)
        constraints = []
        for ev in bundle.client_evaluations:
            cap = asdict(ev.capacity)
            cap["ineligible_reasons"] = list(ev.capacity.ineligible_reasons)
            if ev.ad_limit is not None:
                cap["ad_limit_reason"] = ev.ad_limit.reason
                cap["ad_limit_effective_on"] = ev.ad_limit.effective_on
            constraints.append(cap)
        return {
            "case_id": args.case_id,
            "request_budget_usd": bundle.request.budget_usd,
            "constraints": constraints,
        }

    def _handle_creative_evidence(self, args: _AdIdArgs) -> dict[str, Any]:
        svc = self._get_creative_service()
        ev, _ = svc.get_creative_evidence(args.ad_id, analyze=True)
        return ev.model_dump()

    def _handle_image_or_carousel_observations(self, args: _AdIdArgs) -> dict[str, Any]:
        svc = self._get_creative_service()
        ev, _ = svc.get_creative_evidence(args.ad_id, analyze=True)
        return {
            "ad_id": ev.ad_id,
            "media_kind": ev.media_kind,
            "image_analysis": ev.image_analysis.model_dump() if ev.image_analysis else None,
            "carousel_analysis": ev.carousel_analysis.model_dump() if ev.carousel_analysis else None,
            "errors": [e.model_dump() for e in ev.errors],
            "from_cache": ev.from_cache,
            "evidence_note": ev.evidence_note,
        }

    def _handle_video_observations(self, args: _AdIdArgs) -> dict[str, Any]:
        svc = self._get_creative_service()
        ev, _ = svc.get_creative_evidence(args.ad_id, analyze=True)
        return {
            "ad_id": ev.ad_id,
            "media_kind": ev.media_kind,
            "video_analysis": ev.video_analysis.model_dump() if ev.video_analysis else None,
            "errors": [e.model_dump() for e in ev.errors],
            "from_cache": ev.from_cache,
            "evidence_note": ev.evidence_note,
        }

    def _handle_media_asset_inventory(self, args: _AssetInventoryArgs) -> dict[str, Any]:
        svc = self._get_creative_service()
        assets = svc.get_asset_inventory(
            ad_id=args.ad_id,
            campaign_id=args.campaign_id,
        )
        return {
            "count": len(assets),
            "assets": [a.model_dump() for a in assets],
        }
