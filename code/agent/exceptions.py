"""Typed exceptions for the Phase 2A agent foundation."""

from __future__ import annotations


class AgentError(Exception):
    """Base exception for all agent foundation errors."""


class ConfigurationError(AgentError):
    """Raised when required configuration or API credentials are missing."""


class AuthenticationError(AgentError):
    """Raised when the LLM provider rejects credentials (HTTP 401/403)."""


class RateLimitError(AgentError):
    """Raised when transient rate limits persist beyond retry budget."""


class QuotaExhaustedError(AgentError):
    """Raised when provider quota or billing is exhausted."""


class LLMTimeoutError(AgentError):
    """Raised when LLM requests time out across allowed retries."""


class LLMTransportError(AgentError):
    """Raised on unrecoverable HTTP/network errors from the LLM provider."""


class MalformedResponseError(AgentError):
    """Raised when an LLM response is unparseable or fails schema validation."""


class ToolError(AgentError):
    """Base exception for tool registry failures."""


class UnknownToolError(ToolError):
    """Raised when the LLM invokes a tool not registered in ToolRegistry."""


class ToolValidationError(ToolError):
    """Raised when tool arguments fail Pydantic validation."""


class ToolExecutionError(ToolError):
    """Raised when a tool encounters an unexpected execution failure."""


class MaxIterationsExceededError(AgentError):
    """Raised when the agent loop exceeds its bounded iteration limit."""
