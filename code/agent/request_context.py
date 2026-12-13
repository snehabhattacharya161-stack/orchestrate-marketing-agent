"""Request context builder connecting Phase 1 MarketingDataEngine to the agent."""

from __future__ import annotations

from data_engine import MarketingDataEngine, MarketingRequest

from .schemas import AgentRequestContext


class RequestContextBuilder:
    """Builds validated AgentRequestContext payloads without exposing raw SQL."""

    def __init__(self, data_engine: MarketingDataEngine) -> None:
        """Store reference to the deterministic Phase 1 data engine."""
        self.data_engine = data_engine

    def from_request(self, request: MarketingRequest) -> AgentRequestContext:
        """Convert a MarketingRequest and its campaign brief into AgentRequestContext."""
        brief = self.data_engine.get_campaign_brief(request.campaign_id)
        return AgentRequestContext(
            case_id=request.case_id,
            campaign_id=request.campaign_id,
            campaign_title=brief.title if brief else None,
            question=request.question,
            as_of=request.as_of,
            decision_deadline=request.decision_deadline,
            budget_usd=request.budget_usd,
            objective=request.objective,  # type: ignore[arg-type]
            success_event=request.success_event,
            outcome_value_usd=request.outcome_value_usd,
            incentive_cost_usd=request.incentive_cost_usd,
            secondary_metric=request.secondary_metric,
            secondary_operator=request.secondary_operator,  # type: ignore[arg-type]
            secondary_limit_pct=request.secondary_limit_pct,
            brief_summary=brief.about if brief else None,
            brief_qualifying_outcome=brief.qualifying_outcome_text if brief else None,
        )

    def from_case_id(
        self,
        case_id: str,
        include_sample: bool = True,
    ) -> AgentRequestContext:
        """Look up a case_id and build its AgentRequestContext."""
        request = self.data_engine.get_request_by_id(
            case_id,
            include_sample=include_sample,
        )
        return self.from_request(request)
