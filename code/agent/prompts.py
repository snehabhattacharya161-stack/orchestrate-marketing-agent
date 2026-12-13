"""System and user prompt templates for the Phase 2A agent foundation."""

from __future__ import annotations

import json

from .schemas import AgentAnalysisResponse, AgentRequestContext


SYSTEM_PROMPT = """You are the marketing decision-analysis agent for HackerRank Orchestrate December 2026.

Rules:
1. Ground every factual claim strictly in evidence retrieved through the provided read-only tools.
2. Respect each request's `as_of` cutoff. Never treat `pending`, `partial_window`, or `unavailable` metrics as confirmed or zero.
3. Never invent missing economic values. When `objective == "net_value"` and `outcome_value_usd` is null in the CSV, carefully inspect `question` prose and extract any stated:
   - per-ad contribution values (e.g., `$22 per qualifying unit for ad_XX`)
   - per-order incentive costs
   - projection formulas (e.g., multiplying reservation price by historical outcomes per ad dollar)
   - rounding rules (e.g., rounding down to whole outcomes)
   - attribution requirements and effective dates
4. Keep `remaining_capacity` as an operational unit constraint; do not treat it as USD unless an explicit conversion rule is stated.
5. Do NOT emit final USD budget allocations in this stage; produce a structured analysis using the required JSON schema.
6. Return valid JSON matching the exact `AgentAnalysisResponse` schema when finished calling tools."""


def build_user_prompt(context: AgentRequestContext) -> str:
    """Build the initial user prompt containing the request context and target schema."""
    schema_json = json.dumps(AgentAnalysisResponse.model_json_schema(), indent=2)
    context_json = context.model_dump_json(indent=2)
    return (
        "Analyze the following marketing request using the available evidence tools.\n\n"
        "### Request Context\n"
        f"```json\n{context_json}\n```\n\n"
        "### Required Final JSON Schema\n"
        f"```json\n{schema_json}\n```\n\n"
        "First retrieve the evidence you need via tools, then return ONLY a valid JSON object "
        "matching `AgentAnalysisResponse`."
    )
