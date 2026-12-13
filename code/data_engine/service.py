"""High-level MarketingDataEngine service orchestrating deterministic case retrieval."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .ab_tests import get_ab_tests_for_deliveries
from .ads_deliveries import (
    get_ads_by_ids,
    get_ads_for_campaign,
    get_deliveries_by_ids,
    get_deliveries_for_ads,
    get_deliveries_for_scopes,
)
from .briefs import load_all_campaign_briefs
from .budget import compute_capacity_summary, reconcile_allocations
from .config import DatasetPaths
from .csv_loader import load_marketing_requests, load_marketing_requests_by_id
from .limits import get_latest_ad_limits
from .metrics import (
    aggregate_outcomes,
    compute_primary_metric,
    compute_secondary_metric,
)
from .models import (
    ABTestComparison,
    AdCreative,
    AdLimit,
    AdScopeEvaluation,
    AllocationCandidate,
    BudgetReconciliation,
    CampaignBrief,
    CaseEvidenceBundle,
    CaseScope,
    DeliveryRecord,
    MarketingRequest,
)
from .reports import get_latest_outcome_reports, get_latest_secondary_reports
from .scopes import get_scopes_by_ids, get_scopes_for_case
from .video_segments import get_video_segments_for_deliveries


class MarketingDataEngine:
    """Reusable deterministic data layer for marketing evidence retrieval and calculation."""

    def __init__(self, paths: DatasetPaths | None = None) -> None:
        """Initialize the data engine with resolved dataset paths."""
        self.paths = paths or DatasetPaths.from_repo_root()
        self._briefs_cache: dict[str, CampaignBrief] | None = None

    @classmethod
    def from_repo_root(cls, repo_root: Path | str | None = None) -> "MarketingDataEngine":
        """Create a MarketingDataEngine pointed at a repository root."""
        return cls(DatasetPaths.from_repo_root(repo_root))

    @classmethod
    def from_dataset_dir(cls, dataset_dir: Path | str) -> "MarketingDataEngine":
        """Create a MarketingDataEngine pointed at a custom dataset directory."""
        return cls(DatasetPaths.from_dataset_dir(dataset_dir))

    def load_scored_requests(self) -> list[MarketingRequest]:
        """Load all 500 scored requests from marketing_requests.csv."""
        return load_marketing_requests(self.paths.marketing_requests_csv)

    def load_sample_requests(self) -> list[MarketingRequest]:
        """Load all 37 sample requests from sample_marketing_requests.csv."""
        return load_marketing_requests(self.paths.sample_marketing_requests_csv)

    def get_request_by_id(
        self,
        case_id: str,
        include_sample: bool = True,
    ) -> MarketingRequest:
        """Look up a single MarketingRequest by case_id."""
        scored = load_marketing_requests_by_id(self.paths.marketing_requests_csv)
        if case_id in scored:
            return scored[case_id]
        if include_sample:
            sample = load_marketing_requests_by_id(self.paths.sample_marketing_requests_csv)
            if case_id in sample:
                return sample[case_id]
        raise KeyError(f"Unknown case_id: {case_id}")

    def get_campaign_brief(self, campaign_id: str) -> CampaignBrief | None:
        """Retrieve the parsed CampaignBrief for a campaign_id."""
        if self._briefs_cache is None:
            self._briefs_cache = load_all_campaign_briefs(self.paths.campaign_briefs_dir)
        return self._briefs_cache.get(campaign_id)

    def _build_ad_scope_evaluation(
        self,
        request: MarketingRequest,
        ad: AdCreative,
        scope: CaseScope,
        deliveries: tuple[DeliveryRecord, ...],
        latest_outcomes: dict,
        latest_secondary: dict,
        ad_limit: AdLimit | None,
        video_segments_by_deliv: dict,
    ) -> AdScopeEvaluation:
        """Assemble metrics, capacity, and source IDs for one (ad_id, scope_id) pair."""
        spend_usd = round(sum(d.spend_usd for d in deliveries), 2)
        qual_outcomes, out_status, out_settles_on, out_reports, funnel_reports = aggregate_outcomes(
            deliveries=deliveries,
            latest_outcomes=latest_outcomes,
            success_event=request.success_event,
        )
        primary = compute_primary_metric(
            request=request,
            spend_usd=spend_usd,
            qualifying_outcomes=qual_outcomes,
            outcomes_status=out_status,
            settles_on=out_settles_on,
        )
        secondary, sec_reports = compute_secondary_metric(
            request=request,
            deliveries=deliveries,
            latest_secondary=latest_secondary,
        )
        capacity = compute_capacity_summary(
            request=request,
            ad=ad,
            scope=scope,
            ad_limit=ad_limit,
            spend_usd=spend_usd,
            qualifying_outcomes=qual_outcomes,
            outcomes_status=out_status,
        )

        segments = tuple(
            seg
            for d in deliveries
            for seg in video_segments_by_deliv.get(d.delivery_id, ())
        )

        source_ids = [scope.scope_id, ad.ad_id]
        source_ids.extend(d.delivery_id for d in deliveries)
        source_ids.extend(r.report_id for r in out_reports)
        source_ids.extend(r.report_id for r in funnel_reports)
        source_ids.extend(r.report_id for r in sec_reports)
        if ad_limit is not None:
            source_ids.append(ad_limit.limit_id)
        source_ids.extend(s.segment_report_id for s in segments)

        return AdScopeEvaluation(
            ad=ad,
            scope=scope,
            deliveries=deliveries,
            spend_usd=spend_usd,
            qualifying_outcomes=qual_outcomes,
            outcomes_status=out_status,
            outcome_reports=out_reports,
            funnel_reports=funnel_reports,
            secondary_reports=sec_reports,
            ad_limit=ad_limit,
            video_segments=segments,
            primary=primary,
            secondary=secondary,
            capacity=capacity,
            source_ids=tuple(dict.fromkeys(source_ids)),
        )

    def _build_ab_comparisons(
        self,
        request: MarketingRequest,
        client_deliveries: list[DeliveryRecord],
    ) -> tuple[ABTestComparison, ...]:
        """Retrieve and summarize completed A/B comparisons relevant to the case."""
        raw_tests = get_ab_tests_for_deliveries(
            self.paths.ab_tests_db,
            [d.delivery_id for d in client_deliveries],
            as_of=request.as_of,
        )
        if not raw_tests:
            return ()

        all_test_deliv_ids = [
            arm.delivery_id
            for arm_map in raw_tests.values()
            for arm_rows in arm_map.values()
            for arm in arm_rows
        ]
        delivs_by_id = get_deliveries_by_ids(
            self.paths.delivery_report_db,
            all_test_deliv_ids,
            as_of=request.as_of,
        )
        latest_outcomes = get_latest_outcome_reports(
            self.paths.outcome_reports_db,
            all_test_deliv_ids,
            as_of=request.as_of,
        )
        latest_secondary = get_latest_secondary_reports(
            self.paths.secondary_reports_db,
            all_test_deliv_ids,
            as_of=request.as_of,
        )

        comparisons: list[ABTestComparison] = []
        for comp_id, arm_map in raw_tests.items():
            deliveries_by_arm: dict[str, tuple[DeliveryRecord, ...]] = {}
            arm_metrics: dict[str, dict[str, object]] = {}
            source_ids: list[str] = [comp_id]
            reported_dates: list[str] = []

            for arm_id, arm_rows in arm_map.items():
                arm_delivs = tuple(
                    delivs_by_id[row.delivery_id]
                    for row in arm_rows
                    if row.delivery_id in delivs_by_id
                )
                deliveries_by_arm[arm_id] = arm_delivs
                spend = round(sum(d.spend_usd for d in arm_delivs), 2)
                qual, out_status, out_settles_on, out_reps, _ = aggregate_outcomes(
                    arm_delivs,
                    latest_outcomes,
                    request.success_event,
                )
                primary = compute_primary_metric(
                    request,
                    spend,
                    qual,
                    out_status,
                    settles_on=out_settles_on,
                )
                secondary, sec_reps = compute_secondary_metric(
                    request,
                    arm_delivs,
                    latest_secondary,
                )
                arm_metrics[arm_id] = {
                    "ad_ids": tuple(dict.fromkeys(d.ad_id for d in arm_delivs)),
                    "delivery_ids": tuple(d.delivery_id for d in arm_delivs),
                    "spend_usd": spend,
                    "qualifying_outcomes": qual,
                    "primary": primary,
                    "secondary": secondary,
                }
                source_ids.extend(d.delivery_id for d in arm_delivs)
                source_ids.extend(r.report_id for r in out_reps)
                source_ids.extend(r.report_id for r in sec_reps)
                reported_dates.extend(row.reported_on for row in arm_rows)

            comparisons.append(
                ABTestComparison(
                    comparison_id=comp_id,
                    arms=arm_map,
                    deliveries_by_arm=deliveries_by_arm,
                    arm_metrics=arm_metrics,
                    reported_on=max(reported_dates) if reported_dates else "",
                    source_ids=tuple(dict.fromkeys(source_ids)),
                )
            )
        return tuple(comparisons)

    def build_case_bundle(self, request: MarketingRequest) -> CaseEvidenceBundle:
        """Assemble all filtered, verified evidence and calculations for one request."""
        brief = self.get_campaign_brief(request.campaign_id)
        client_scopes = get_scopes_for_case(self.paths.case_scopes_db, request.case_id)
        campaign_ads = get_ads_for_campaign(self.paths.ads_db, request.campaign_id)

        client_scope_ids = [s.scope_id for s in client_scopes]
        client_deliveries = get_deliveries_for_scopes(
            self.paths.delivery_report_db,
            client_scope_ids,
            as_of=request.as_of,
        )

        peer_ads = [a for a in campaign_ads if a.is_peer]
        peer_deliveries = get_deliveries_for_ads(
            self.paths.delivery_report_db,
            [a.ad_id for a in peer_ads],
            as_of=request.as_of,
        )
        peer_scopes_map = get_scopes_by_ids(
            self.paths.case_scopes_db,
            [d.scope_id for d in peer_deliveries],
        )

        all_deliveries = client_deliveries + peer_deliveries
        all_deliv_ids = [d.delivery_id for d in all_deliveries]
        all_ad_ids = [d.ad_id for d in all_deliveries]

        ads_map = {a.ad_id: a for a in campaign_ads}
        missing_ad_ids = set(all_ad_ids) - set(ads_map.keys())
        if missing_ad_ids:
            ads_map.update(get_ads_by_ids(self.paths.ads_db, sorted(missing_ad_ids)))

        latest_outcomes = get_latest_outcome_reports(
            self.paths.outcome_reports_db,
            all_deliv_ids,
            as_of=request.as_of,
        )
        latest_secondary = get_latest_secondary_reports(
            self.paths.secondary_reports_db,
            all_deliv_ids,
            as_of=request.as_of,
        )
        latest_limits = get_latest_ad_limits(
            self.paths.ad_limits_db,
            client_scope_ids,
            as_of=request.as_of,
        )
        video_segments = get_video_segments_for_deliveries(
            self.paths.video_segment_metrics_db,
            all_deliv_ids,
            as_of=request.as_of,
        )

        client_scopes_map = {s.scope_id: s for s in client_scopes}
        grouped_client: dict[tuple[str, str], list[DeliveryRecord]] = defaultdict(list)
        for d in client_deliveries:
            grouped_client[(d.ad_id, d.scope_id)].append(d)

        client_evals: list[AdScopeEvaluation] = []
        for (ad_id, scope_id), delivs in sorted(grouped_client.items()):
            client_evals.append(
                self._build_ad_scope_evaluation(
                    request=request,
                    ad=ads_map[ad_id],
                    scope=client_scopes_map[scope_id],
                    deliveries=tuple(delivs),
                    latest_outcomes=latest_outcomes,
                    latest_secondary=latest_secondary,
                    ad_limit=latest_limits.get((scope_id, ad_id)),
                    video_segments_by_deliv=video_segments,
                )
            )

        grouped_peer: dict[tuple[str, str], list[DeliveryRecord]] = defaultdict(list)
        for d in peer_deliveries:
            grouped_peer[(d.ad_id, d.scope_id)].append(d)

        peer_evals: list[AdScopeEvaluation] = []
        for (ad_id, scope_id), delivs in sorted(grouped_peer.items()):
            peer_evals.append(
                self._build_ad_scope_evaluation(
                    request=request,
                    ad=ads_map[ad_id],
                    scope=peer_scopes_map[scope_id],
                    deliveries=tuple(delivs),
                    latest_outcomes=latest_outcomes,
                    latest_secondary=latest_secondary,
                    ad_limit=None,
                    video_segments_by_deliv=video_segments,
                )
            )

        ab_comparisons = self._build_ab_comparisons(request, client_deliveries)

        all_source_ids: list[str] = [request.case_id]
        all_source_ids.extend(s.scope_id for s in client_scopes)
        for ev in client_evals + peer_evals:
            all_source_ids.extend(ev.source_ids)
        for comp in ab_comparisons:
            all_source_ids.extend(comp.source_ids)

        return CaseEvidenceBundle(
            request=request,
            brief=brief,
            client_scopes=tuple(client_scopes),
            client_evaluations=tuple(client_evals),
            peer_evaluations=tuple(peer_evals),
            ab_tests=ab_comparisons,
            campaign_ads=tuple(campaign_ads),
            source_ids=tuple(dict.fromkeys(all_source_ids)),
        )

    def reconcile_case_allocations(
        self,
        bundle: CaseEvidenceBundle,
        allocations: list[AllocationCandidate],
        require_confirmed_secondary: bool = True,
        require_confirmed_primary: bool = True,
        explicit_capacity_cpo_by_key: dict[tuple[str, str], float] | None = None,
    ) -> BudgetReconciliation:
        """Validate proposed allocations against all deterministic constraints for a bundle."""
        scopes_by_id = {s.scope_id: s for s in bundle.client_scopes}
        ads_by_id = {a.ad_id: a for a in bundle.campaign_ads}
        limits_by_key = {
            (ev.scope.scope_id, ev.ad.ad_id): ev.ad_limit
            for ev in bundle.client_evaluations
            if ev.ad_limit is not None
        }
        evals_by_key = {
            (ev.ad.ad_id, ev.scope.scope_id): ev
            for ev in bundle.client_evaluations
        }
        return reconcile_allocations(
            request=bundle.request,
            allocations=allocations,
            scopes_by_id=scopes_by_id,
            ads_by_id=ads_by_id,
            limits_by_key=limits_by_key,
            evaluations_by_key=evals_by_key,
            require_confirmed_secondary=require_confirmed_secondary,
            require_confirmed_primary=require_confirmed_primary,
            explicit_capacity_cpo_by_key=explicit_capacity_cpo_by_key,
        )
