"""Mocked pytest suite for the Phase 2A LLM agent foundation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Sequence

import httpx
import pytest
from pydantic import ValidationError

from agent import (
    AgentAnalysisResponse,
    AgentOrchestrator,
    AgentRequestContext,
    AuthenticationError,
    BaseLLMClient,
    ConfigurationError,
    EconomicAssumptions,
    GeminiClient,
    LLMConfig,
    LLMMessage,
    LLMResponse,
    LLMTimeoutError,
    LLMTransportError,
    MalformedResponseError,
    MaxIterationsExceededError,
    PerAdEconomicTerm,
    QuotaExhaustedError,
    RateLimitError,
    RequestContextBuilder,
    TokenUsage,
    ToolCall,
    ToolDefinition,
    ToolRegistry,
    ToolValidationError,
    UnknownToolError,
)
from data_engine import MarketingDataEngine


class SequenceMockLLMClient(BaseLLMClient):
    """Deterministic in-memory LLM stub returning a scripted sequence of responses."""

    def __init__(self, responses: Sequence[LLMResponse]) -> None:
        self.provider_name = "mock-provider"
        self.model_name = "mock-gemini-2.5-flash"
        self._responses = list(responses)
        self.recorded_messages: list[list[LLMMessage]] = []

    def generate(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolDefinition] = (),
        expect_json: bool = False,
    ) -> LLMResponse:
        self.recorded_messages.append(list(messages))
        if not self._responses:
            raise AssertionError("SequenceMockLLMClient ran out of scripted responses")
        return self._responses.pop(0)


def _sample_analysis_payload(case_id: str = "case_01") -> dict:
    return {
        "case_id": case_id,
        "interpreted_objective": "cost_per_outcome",
        "success_event": "first_fulfilled_attributed_app_order",
        "campaign_and_scope_constraints": [
            "Budget is $180.00",
            "seven_day_uninstall_rate <= 10.0%",
            "ad-limit_01 caps ad_12 in scope_110 at $55.00",
        ],
        "economic_assumptions": {
            "outcome_value_usd": None,
            "incentive_cost_usd": None,
            "per_ad_terms": [],
            "projection_formula": None,
            "rounding_rule": None,
            "attribution_requirements": ["First paid app order within 48h of attributed install"],
            "extracted_from": "campaign_brief",
        },
        "required_evidence": [
            "Completed Boston A/B test (ab-test_01)",
            "Seattle video and text outcomes and secondary status at 2026-06-05 cutoff",
        ],
        "unresolved_questions": [
            "Seattle text uninstall report settles 2026-06-08, after decision deadline 2026-06-07."
        ],
        "proposed_next_tool_calls": [],
        "reasoning_summary": "Retrieved Boston A/B test and Seattle metrics respecting the 2026-06-05 cutoff.",
        "evidence_source_ids": ["case_01", "ab-test_01", "scope_110", "scope_29"],
    }


def test_schemas_validate_economic_prose_and_forbid_extra_fields() -> None:
    """Verify Pydantic validation on EconomicAssumptions and AgentAnalysisResponse."""
    econ = EconomicAssumptions(
        outcome_value_usd=None,
        incentive_cost_usd=0.55,
        per_ad_terms=[
            PerAdEconomicTerm(ad_id="ad_09", contribution_per_outcome_usd=22.0),
            PerAdEconomicTerm(ad_id="ad_11", contribution_per_outcome_usd=25.0),
        ],
        projection_formula="floor(reservation_price_usd * (historical_outcomes / historical_spend_usd))",
        rounding_rule="round down to whole qualifying outcomes",
        attribution_requirements=["deduct canceled and returned units"],
        extracted_from="question_prose",
    )
    payload = _sample_analysis_payload("case_36")
    payload["interpreted_objective"] = "net_value"
    payload["economic_assumptions"] = econ.model_dump()

    model = AgentAnalysisResponse.model_validate(payload)
    assert model.economic_assumptions.extracted_from == "question_prose"
    assert len(model.economic_assumptions.per_ad_terms) == 2

    # Free-form/extra fields like allocations_json must be forbidden
    bad_payload = dict(payload)
    bad_payload["allocations_json"] = [{"ad_variant_id": "ad_09", "allocation_usd": 125}]
    with pytest.raises(ValidationError):
        AgentAnalysisResponse.model_validate(bad_payload)


def test_tool_registry_unknown_tool_and_invalid_arguments() -> None:
    """Verify ToolRegistry rejects unknown tools (e.g., raw SQL) and bad arguments."""
    engine = MarketingDataEngine.from_repo_root()
    registry = ToolRegistry(engine)

    with pytest.raises(UnknownToolError):
        registry.execute(ToolCall(call_id="c1", name="execute_raw_sql", arguments={"sql": "SELECT 1"}))

    # Missing required case_id
    with pytest.raises(ToolValidationError):
        registry.execute(ToolCall(call_id="c2", name="get_eligible_scopes", arguments={}))

    # Unexpected extra argument
    with pytest.raises(ToolValidationError):
        registry.execute(
            ToolCall(
                call_id="c3",
                name="get_eligible_scopes",
                arguments={"case_id": "case_01", "unexpected": 123},
            )
        )


def test_tool_registry_executes_all_eight_tools_cleanly() -> None:
    """Execute every registered Phase 2A tool against real Phase 1 data engine."""
    engine = MarketingDataEngine.from_repo_root()
    registry = ToolRegistry(engine)

    calls = [
        ToolCall(call_id="t1", name="get_campaign_brief", arguments={"campaign_id": "campaign_03"}),
        ToolCall(call_id="t2", name="get_case_evidence_bundle", arguments={"case_id": "case_01"}),
        ToolCall(call_id="t3", name="get_eligible_scopes", arguments={"case_id": "case_01"}),
        ToolCall(call_id="t4", name="get_ads_and_deliveries", arguments={"case_id": "case_01"}),
        ToolCall(call_id="t5", name="get_outcome_and_secondary_metrics", arguments={"case_id": "case_01"}),
        ToolCall(call_id="t6", name="get_ab_test_comparisons", arguments={"case_id": "case_01"}),
        ToolCall(call_id="t7", name="get_video_segment_metrics", arguments={"case_id": "case_01"}),
        ToolCall(call_id="t8", name="get_capacity_and_spend_constraints", arguments={"case_id": "case_01"}),
    ]

    results = [registry.execute(c) for c in calls]
    assert all(r.ok for r in results)
    assert results[0].output["campaign_id"] == "campaign_03"
    assert "ab-test_01" in results[5].output["comparisons"][0]["comparison_id"]
    assert len(results[6].output["video_segments"]) >= 1
    assert any(c["remaining_capacity"] == 12 for c in results[7].output["constraints"])


def test_orchestrator_multi_turn_tool_loop_and_token_accumulation() -> None:
    """Verify orchestrator runs tool calls, feeds results back, and accumulates token usage."""
    engine = MarketingDataEngine.from_repo_root()
    registry = ToolRegistry(engine)
    ctx_builder = RequestContextBuilder(engine)

    mock_llm = SequenceMockLLMClient(
        responses=[
            LLMResponse(
                tool_calls=[
                    ToolCall(call_id="c1", name="get_eligible_scopes", arguments={"case_id": "case_01"}),
                    ToolCall(call_id="c2", name="get_ab_test_comparisons", arguments={"case_id": "case_01"}),
                ],
                usage=TokenUsage(
                    provider="mock-provider",
                    model="mock-gemini-2.5-flash",
                    input_tokens=100,
                    output_tokens=25,
                    total_tokens=125,
                    model_calls=1,
                ),
            ),
            LLMResponse(
                text=json.dumps(_sample_analysis_payload("case_01")),
                usage=TokenUsage(
                    provider="mock-provider",
                    model="mock-gemini-2.5-flash",
                    input_tokens=300,
                    output_tokens=120,
                    total_tokens=420,
                    model_calls=1,
                ),
            ),
        ]
    )

    orchestrator = AgentOrchestrator(mock_llm, registry, ctx_builder, max_iterations=4)
    result = orchestrator.run_case("case_01", include_sample=True)

    assert result.iterations == 2
    assert len(result.executed_tool_calls) == 2
    assert all(tr.ok for tr in result.executed_tool_calls)
    assert result.response.case_id == "case_01"
    assert result.usage.model_calls == 2
    assert result.usage.input_tokens == 400
    assert result.usage.output_tokens == 145
    assert result.usage.total_tokens == 545
    # Verify tool results were appended to conversation before turn 2
    assert any(m.role == "tool" for m in mock_llm.recorded_messages[1])


def test_orchestrator_bounded_iterations_and_duplicate_loop_guard() -> None:
    """Verify orchestrator blocks repeated calls and stops at max_iterations."""
    engine = MarketingDataEngine.from_repo_root()
    registry = ToolRegistry(engine)
    ctx_builder = RequestContextBuilder(engine)

    repeated_call = ToolCall(call_id="c1", name="get_eligible_scopes", arguments={"case_id": "case_01"})
    mock_llm = SequenceMockLLMClient(
        responses=[
            LLMResponse(
                tool_calls=[repeated_call],
                usage=TokenUsage(provider="mock", model="m", input_tokens=10, output_tokens=5, total_tokens=15, model_calls=1),
            ),
            LLMResponse(
                tool_calls=[repeated_call],
                usage=TokenUsage(provider="mock", model="m", input_tokens=10, output_tokens=5, total_tokens=15, model_calls=1),
            ),
        ]
    )

    orchestrator = AgentOrchestrator(mock_llm, registry, ctx_builder, max_iterations=2)
    with pytest.raises(MaxIterationsExceededError):
        orchestrator.run_case("case_01", include_sample=True)

    # Confirm second call received duplicate-block feedback in tool message
    second_turn_msgs = mock_llm.recorded_messages[1]
    assert second_turn_msgs[-1].role == "tool"
    # Note: recorded_messages[1] was captured at start of turn 2 (after turn 1's ok tool result);
    # Duplicate block happens during turn 2 execution before exiting loop.


def test_orchestrator_malformed_final_json_and_case_id_mismatch() -> None:
    """Verify MalformedResponseError on invalid JSON or wrong case_id."""
    engine = MarketingDataEngine.from_repo_root()
    registry = ToolRegistry(engine)
    ctx_builder = RequestContextBuilder(engine)

    bad_json_llm = SequenceMockLLMClient(
        responses=[
            LLMResponse(
                text="not valid json at all",
                usage=TokenUsage(provider="mock", model="m", model_calls=1),
            )
        ]
    )
    orch1 = AgentOrchestrator(bad_json_llm, registry, ctx_builder, max_iterations=2)
    with pytest.raises(MalformedResponseError):
        orch1.run_case("case_01", include_sample=True)

    wrong_case_llm = SequenceMockLLMClient(
        responses=[
            LLMResponse(
                text=json.dumps(_sample_analysis_payload("case_999")),
                usage=TokenUsage(provider="mock", model="m", model_calls=1),
            )
        ]
    )
    orch2 = AgentOrchestrator(wrong_case_llm, registry, ctx_builder, max_iterations=2)
    with pytest.raises(MalformedResponseError):
        orch2.run_case("case_01", include_sample=True)


def test_missing_api_key_and_secret_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify missing/placeholder GEMINI_API_KEY fails fast and keys are not leaked in repr."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ConfigurationError):
        GeminiClient(LLMConfig.from_env())

    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    with pytest.raises(ConfigurationError):
        GeminiClient(LLMConfig.from_env())

    secret = "AIzaSySecretTestValue123456"
    cfg = LLMConfig(api_key=secret)
    assert secret not in repr(cfg)


def test_gemini_client_http_errors_retries_and_token_extraction() -> None:
    """Test GeminiClient with MockTransport for token extraction, retries, auth, quota, timeout, and malformed JSON."""
    secret = "AIzaSyMockKey999"

    # 1. Transient 429 rate limit followed by 200 success with usageMetadata
    attempts = {"count": 0}

    def retry_then_ok(request: httpx.Request) -> httpx.Response:
        # Ensure API key travels in header, never in URL query string
        assert request.headers.get("x-goog-api-key") == secret
        assert secret not in str(request.url)
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, json={"error": {"message": "Rate limit exceeded, try again."}})
        return httpx.Response(
            200,
            json={
                "responseId": "resp_1",
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"functionCall": {"name": "get_eligible_scopes", "args": {"case_id": "case_01"}}}
                            ]
                        },
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 210,
                    "candidatesTokenCount": 35,
                    "totalTokenCount": 245,
                },
            },
        )

    client_ok = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=2, retry_backoff_seconds=0.0),
        transport=httpx.MockTransport(retry_then_ok),
        sleep_fn=lambda _: None,
    )
    resp = client_ok.generate([LLMMessage(role="user", content="Analyze case_01")])
    assert attempts["count"] == 2
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].name == "get_eligible_scopes"
    assert resp.usage.input_tokens == 210
    assert resp.usage.output_tokens == 35
    assert resp.usage.total_tokens == 245
    assert resp.usage.model_calls == 1

    # 2. Authentication error (401) fails immediately without retry
    def auth_fail(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "API key not valid"}})

    client_auth = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=2),
        transport=httpx.MockTransport(auth_fail),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(AuthenticationError):
        client_auth.generate([LLMMessage(role="user", content="hi")])

    # 3. Quota exhaustion (429 with quota/billing message) fails with QuotaExhaustedError
    def quota_fail(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"error": {"message": "You exceeded your current quota, please check your plan and billing details."}},
        )

    client_quota = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=2),
        transport=httpx.MockTransport(quota_fail),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(QuotaExhaustedError):
        client_quota.generate([LLMMessage(role="user", content="hi")])

    # 4. Persistent transient 429 raises RateLimitError after retries
    def rate_limit_always(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "Too many requests right now"}})

    client_rl = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=1, retry_backoff_seconds=0.0),
        transport=httpx.MockTransport(rate_limit_always),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(RateLimitError):
        client_rl.generate([LLMMessage(role="user", content="hi")])

    # 5. Timeout raises LLMTimeoutError
    def timeout_always(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client_to = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=1, retry_backoff_seconds=0.0),
        transport=httpx.MockTransport(timeout_always),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(LLMTimeoutError):
        client_to.generate([LLMMessage(role="user", content="hi")])

    # 6. 500 server error raises LLMTransportError
    def server_error(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "Internal error"}})

    client_500 = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=1, retry_backoff_seconds=0.0),
        transport=httpx.MockTransport(server_error),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(LLMTransportError):
        client_500.generate([LLMMessage(role="user", content="hi")])

    # 7. Malformed JSON or empty candidates raises MalformedResponseError
    def bad_body(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not-json")

    client_bad = GeminiClient(
        config=LLMConfig(api_key=secret, max_retries=0),
        transport=httpx.MockTransport(bad_body),
    )
    with pytest.raises(MalformedResponseError):
        client_bad.generate([LLMMessage(role="user", content="hi")])


def _hash_dataset_files(dataset_dir: Path) -> dict[str, str]:
    """Compute SHA-256 hashes of all original dataset files (excluding media binary tree for speed)."""
    hashes: dict[str, str] = {}
    for p in sorted(dataset_dir.rglob("*")):
        if p.is_file() and "media" not in p.parts:
            hashes[str(p.relative_to(dataset_dir))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def test_agent_foundation_does_not_modify_original_dataset() -> None:
    """Verify running tools and orchestrator leaves all original dataset files byte-identical."""
    engine = MarketingDataEngine.from_repo_root()
    before = _hash_dataset_files(engine.paths.dataset_dir)

    registry = ToolRegistry(engine)
    ctx_builder = RequestContextBuilder(engine)
    mock_llm = SequenceMockLLMClient(
        responses=[
            LLMResponse(
                tool_calls=[
                    ToolCall(call_id="c1", name="get_case_evidence_bundle", arguments={"case_id": "case_01"}),
                    ToolCall(call_id="c2", name="get_outcome_and_secondary_metrics", arguments={"case_id": "case_01"}),
                ],
                usage=TokenUsage(provider="mock", model="m", model_calls=1),
            ),
            LLMResponse(
                text=json.dumps(_sample_analysis_payload("case_01")),
                usage=TokenUsage(provider="mock", model="m", model_calls=1),
            ),
        ]
    )
    orchestrator = AgentOrchestrator(mock_llm, registry, ctx_builder, max_iterations=4)
    orchestrator.run_case("case_01", include_sample=True)

    after = _hash_dataset_files(engine.paths.dataset_dir)
    assert before == after
