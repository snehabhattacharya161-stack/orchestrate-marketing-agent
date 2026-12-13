"""Pydantic v2 schemas for structured agent I/O, tool calls, and economic terms."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TokenUsage(BaseModel):
    """Token and call accounting returned by an LLM provider."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    model_calls: int = Field(default=0, ge=0)

    def add(self, other: "TokenUsage") -> "TokenUsage":
        """Return a new TokenUsage summing counts with another TokenUsage."""
        return TokenUsage(
            provider=self.provider,
            model=self.model,
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
            model_calls=self.model_calls + other.model_calls,
        )


class ToolDefinition(BaseModel):
    """Provider-agnostic metadata describing a registered agent tool."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    parameters_json_schema: dict[str, Any]


class ToolCall(BaseModel):
    """Structured tool invocation requested by an LLM or proposed for next steps."""

    model_config = ConfigDict(extra="forbid")

    call_id: str = ""
    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """Structured result returned to the LLM after executing a registered tool."""

    model_config = ConfigDict(extra="forbid")

    call_id: str = ""
    name: str = Field(min_length=1)
    ok: bool
    output: dict[str, Any] | list[Any] | None = None
    error: str | None = None


class LLMMessage(BaseModel):
    """Provider-agnostic conversation message exchanged with BaseLLMClient."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)


class LLMResponse(BaseModel):
    """Normalized response returned by an LLM provider client."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: TokenUsage
    finish_reason: str | None = None
    raw_response_id: str | None = None


class PerAdEconomicTerm(BaseModel):
    """Question-prose economic term tied to a specific ad variant."""

    model_config = ConfigDict(extra="forbid")

    ad_id: str = Field(min_length=1)
    contribution_per_outcome_usd: float | None = None
    reservation_price_usd: float | None = None
    notes: str | None = None


class EconomicAssumptions(BaseModel):
    """Structured representation of CSV and question-prose economic rules."""

    model_config = ConfigDict(extra="forbid")

    outcome_value_usd: float | None = None
    incentive_cost_usd: float | None = None
    per_ad_terms: list[PerAdEconomicTerm] = Field(default_factory=list)
    projection_formula: str | None = None
    rounding_rule: str | None = None
    attribution_requirements: list[str] = Field(default_factory=list)
    extracted_from: Literal[
        "csv",
        "question_prose",
        "campaign_brief",
        "mixed",
        "none",
    ] = "none"


class AgentRequestContext(BaseModel):
    """Normalized request context passed into the agent orchestrator."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    campaign_title: str | None = None
    question: str = Field(min_length=1)
    as_of: str = Field(min_length=10)
    decision_deadline: str = Field(min_length=10)
    budget_usd: float = Field(ge=0)
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
    success_event: str = Field(min_length=1)
    outcome_value_usd: float | None = None
    incentive_cost_usd: float | None = None
    secondary_metric: str = Field(min_length=1)
    secondary_operator: Literal["<=", ">="]
    secondary_limit_pct: float
    brief_summary: str | None = None
    brief_qualifying_outcome: str | None = None


class AgentAnalysisResponse(BaseModel):
    """Structured analysis produced by the Phase 2A agent foundation.

    Note: Intentionally excludes final allocation amounts so free-form LLM
    text cannot directly emit unverified funding decisions.
    """

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    interpreted_objective: Literal[
        "cost_per_outcome",
        "net_value",
        "max_confirmed_outcomes",
    ]
    success_event: str = Field(min_length=1)
    campaign_and_scope_constraints: list[str] = Field(default_factory=list)
    economic_assumptions: EconomicAssumptions = Field(
        default_factory=EconomicAssumptions
    )
    required_evidence: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    proposed_next_tool_calls: list[ToolCall] = Field(default_factory=list)
    reasoning_summary: str = Field(min_length=1)
    evidence_source_ids: list[str] = Field(default_factory=list)


class AgentRunResult(BaseModel):
    """Complete execution trace summary returned by AgentOrchestrator."""

    model_config = ConfigDict(extra="forbid")

    response: AgentAnalysisResponse
    usage: TokenUsage
    iterations: int = Field(ge=1)
    executed_tool_calls: list[ToolResult] = Field(default_factory=list)
