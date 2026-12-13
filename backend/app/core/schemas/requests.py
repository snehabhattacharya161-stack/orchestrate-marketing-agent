"""Validated Pydantic v2 request schemas for FastAPI endpoints."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class DecisionSubmitRequest(BaseModel):
    """Input schema for POST /api/decisions supporting existing_case and custom_question modes."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["existing_case", "custom_question"] | None = None
    case_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Existing scored or sample case_id when running in existing_case mode.",
    )
    question: str | None = Field(
        default=None,
        max_length=4000,
        description="Natural-language marketing decision question.",
    )
    include_sample: bool = Field(
        default=True,
        description="Whether existing_case lookup may include the 37 sample cases alongside the 500 scored cases.",
    )

    # Structured parameters required when submitting a genuinely new custom_question
    campaign_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    scope_ids: list[str] | None = Field(default=None, max_length=50)
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    decision_deadline: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    budget_usd: Decimal | None = Field(default=None, gt=Decimal("0"), max_digits=14, decimal_places=2)
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"] | None = None
    success_event: str | None = Field(default=None, min_length=1, max_length=128)
    outcome_value_usd: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    incentive_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0"), max_digits=14, decimal_places=2)
    secondary_metric: str | None = Field(default=None, min_length=1, max_length=128)
    secondary_operator: Literal["<=", ">="] | None = None
    secondary_limit_pct: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=Decimal("100"),
        max_digits=7,
        decimal_places=4,
    )

    @field_validator("question")
    @classmethod
    def _strip_question(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned

    @field_validator("as_of", "decision_deadline")
    @classmethod
    def _check_iso_date(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def _validate_mode_and_non_empty(self) -> "DecisionSubmitRequest":
        inferred_mode = self.mode or ("existing_case" if self.case_id is not None else "custom_question")
        if inferred_mode == "existing_case" and not self.case_id:
            raise ValueError("existing_case mode requires a valid 'case_id'.")
        if inferred_mode == "custom_question" and self.case_id is not None:
            raise ValueError("custom_question mode must not specify an existing scored 'case_id'.")
        if inferred_mode == "custom_question" and (not self.question or not self.question.strip()):
            raise ValueError("A non-empty natural-language 'question' is required.")
        self.mode = inferred_mode
        return self
