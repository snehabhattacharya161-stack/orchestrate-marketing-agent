"""Public exports for the Phase 2A LLM agent foundation."""

from .economic_parser import (
    build_economic_formula_spec,
    evaluate_economic_formula,
)
from .exceptions import (
    AgentError,
    AuthenticationError,
    ConfigurationError,
    LLMTimeoutError,
    LLMTransportError,
    MalformedResponseError,
    MaxIterationsExceededError,
    QuotaExhaustedError,
    RateLimitError,
    ToolError,
    ToolExecutionError,
    ToolValidationError,
    UnknownToolError,
)
from .interpretation_schemas import (
    ConflictFlag,
    EconomicEvaluationResult,
    EconomicFormulaSpec,
    FactEntry,
    InterpretedRequest,
    LLMInterpretationOverlay,
    PerAdContributionTerm,
    TestQuoteSpec,
)
from .llm_client import BaseLLMClient, GeminiClient, LLMConfig
from .orchestrator import AgentOrchestrator
from .request_context import RequestContextBuilder
from .request_interpreter import RequestInterpreter
from .schemas import (
    AgentAnalysisResponse,
    AgentRequestContext,
    AgentRunResult,
    EconomicAssumptions,
    LLMMessage,
    LLMResponse,
    PerAdEconomicTerm,
    TokenUsage,
    ToolCall,
    ToolDefinition,
    ToolResult,
)
from .tool_registry import ToolRegistry

__all__ = [
    "AgentAnalysisResponse",
    "AgentError",
    "AgentOrchestrator",
    "AgentRequestContext",
    "AgentRunResult",
    "AuthenticationError",
    "BaseLLMClient",
    "ConflictFlag",
    "ConfigurationError",
    "EconomicAssumptions",
    "EconomicEvaluationResult",
    "EconomicFormulaSpec",
    "FactEntry",
    "GeminiClient",
    "InterpretedRequest",
    "LLMConfig",
    "LLMInterpretationOverlay",
    "LLMMessage",
    "LLMResponse",
    "LLMTimeoutError",
    "LLMTransportError",
    "MalformedResponseError",
    "MaxIterationsExceededError",
    "PerAdEconomicTerm",
    "QuotaExhaustedError",
    "RateLimitError",
    "RequestContextBuilder",
    "RequestInterpreter",
    "TestQuoteSpec",
    "TokenUsage",
    "ToolCall",
    "ToolDefinition",
    "ToolError",
    "ToolExecutionError",
    "ToolRegistry",
    "ToolResult",
    "ToolValidationError",
    "UnknownToolError",
    "build_economic_formula_spec",
    "evaluate_economic_formula",
]
