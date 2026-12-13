"""Bounded multi-turn agent orchestration loop with strict validation."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from data_engine import MarketingRequest

from .exceptions import (
    MalformedResponseError,
    MaxIterationsExceededError,
    ToolError,
)
from .llm_client import BaseLLMClient
from .prompts import SYSTEM_PROMPT, build_user_prompt
from .request_context import RequestContextBuilder
from .schemas import (
    AgentAnalysisResponse,
    AgentRunResult,
    LLMMessage,
    TokenUsage,
    ToolCall,
    ToolResult,
)
from .tool_registry import ToolRegistry


_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL)


def _strip_json_fences(text: str) -> str:
    """Remove optional markdown code fences around a JSON payload."""
    stripped = text.strip()
    match = _FENCE_RE.match(stripped)
    return match.group(1).strip() if match else stripped


def _canonical_call_key(call: ToolCall) -> tuple[str, str]:
    """Create a deterministic key for duplicate tool-call loop detection."""
    return (call.name, json.dumps(call.arguments, sort_keys=True))


class AgentOrchestrator:
    """Coordinates context building, bounded tool calling, and output validation."""

    def __init__(
        self,
        llm_client: BaseLLMClient,
        tool_registry: ToolRegistry,
        context_builder: RequestContextBuilder,
        max_iterations: int = 6,
    ) -> None:
        """Initialize the orchestrator with a bounded iteration limit."""
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1")
        self.llm_client = llm_client
        self.tool_registry = tool_registry
        self.context_builder = context_builder
        self.max_iterations = max_iterations

    def run_case(
        self,
        case_id_or_request: str | MarketingRequest,
        include_sample: bool = True,
    ) -> AgentRunResult:
        """Execute the bounded agent loop for one marketing request."""
        if isinstance(case_id_or_request, MarketingRequest):
            context = self.context_builder.from_request(case_id_or_request)
        else:
            context = self.context_builder.from_case_id(
                case_id_or_request,
                include_sample=include_sample,
            )

        messages: list[LLMMessage] = [
            LLMMessage(role="system", content=SYSTEM_PROMPT),
            LLMMessage(role="user", content=build_user_prompt(context)),
        ]
        tool_defs = self.tool_registry.list_definitions()

        cumulative_usage = TokenUsage(
            provider=self.llm_client.provider_name,
            model=self.llm_client.model_name,
        )
        executed_results: list[ToolResult] = []
        seen_calls: set[tuple[str, str]] = set()

        for iteration in range(1, self.max_iterations + 1):
            llm_response = self.llm_client.generate(
                messages=messages,
                tools=tool_defs,
                expect_json=False,
            )
            cumulative_usage = cumulative_usage.add(llm_response.usage)

            if llm_response.tool_calls:
                messages.append(
                    LLMMessage(
                        role="assistant",
                        content=llm_response.text,
                        tool_calls=llm_response.tool_calls,
                    )
                )
                turn_results: list[ToolResult] = []
                for call in llm_response.tool_calls:
                    call_key = _canonical_call_key(call)
                    if call_key in seen_calls:
                        result = ToolResult(
                            call_id=call.call_id,
                            name=call.name,
                            ok=False,
                            error=(
                                f"Duplicate tool call blocked to prevent an infinite loop: "
                                f"{call.name} with identical arguments was already executed."
                            ),
                        )
                    else:
                        seen_calls.add(call_key)
                        try:
                            result = self.tool_registry.execute(call)
                        except ToolError as exc:
                            result = ToolResult(
                                call_id=call.call_id,
                                name=call.name,
                                ok=False,
                                error=str(exc),
                            )
                    turn_results.append(result)
                    executed_results.append(result)

                messages.append(LLMMessage(role="tool", tool_results=turn_results))
                continue

            if not llm_response.text:
                raise MalformedResponseError(
                    "LLM returned neither tool calls nor final JSON text."
                )

            cleaned_json = _strip_json_fences(llm_response.text)
            try:
                parsed = AgentAnalysisResponse.model_validate_json(cleaned_json)
            except ValidationError as exc:
                raise MalformedResponseError(
                    f"LLM final output failed AgentAnalysisResponse validation: {exc}"
                ) from exc

            if parsed.case_id != context.case_id:
                raise MalformedResponseError(
                    f"LLM returned mismatched case_id '{parsed.case_id}' (expected '{context.case_id}')."
                )

            return AgentRunResult(
                response=parsed,
                usage=cumulative_usage,
                iterations=iteration,
                executed_tool_calls=executed_results,
            )

        raise MaxIterationsExceededError(
            f"Agent exceeded max_iterations ({self.max_iterations}) for {context.case_id} "
            "without producing a final AgentAnalysisResponse."
        )
