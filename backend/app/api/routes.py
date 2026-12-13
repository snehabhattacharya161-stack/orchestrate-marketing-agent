"""FastAPI routes exposing health, decision evaluation, portfolio summary, and safe exports."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path as ApiPath, Query
from fastapi.responses import FileResponse, Response

from ..core.dependencies import get_backend_service
from ..core.schemas import (
    DecisionDetailResponse,
    DecisionListResponse,
    DecisionSubmitRequest,
    ErrorResponse,
    HealthResponse,
    PortfolioSummaryResponse,
)
from ..core.services import DecisionBackendService


router = APIRouter(prefix="/api", tags=["Marketing Decisions"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check for API, decision engine, dataset, and validated output",
)
def health_check(
    service: DecisionBackendService = Depends(get_backend_service),
) -> HealthResponse:
    return service.get_health()


@router.post(
    "/decisions",
    response_model=DecisionDetailResponse,
    responses={
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Evaluate a marketing request through RequestInterpreter, DecisionService, and IndependentValidator",
)
def submit_decision(
    payload: DecisionSubmitRequest,
    service: DecisionBackendService = Depends(get_backend_service),
) -> DecisionDetailResponse:
    return service.submit_decision(payload)


@router.get(
    "/decisions",
    response_model=DecisionListResponse,
    summary="List scored marketing decisions with pagination and filters",
)
def list_decisions(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    status: Literal["optimal", "feasible_suboptimal", "infeasible"] | None = Query(default=None),
    campaign_id: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"] | None = Query(default=None),
    funded: bool | None = Query(default=None),
    service: DecisionBackendService = Depends(get_backend_service),
) -> DecisionListResponse:
    return service.list_decisions(
        limit=limit,
        offset=offset,
        status=status,
        campaign_id=campaign_id,
        objective=objective,
        funded=funded,
    )


@router.get(
    "/decisions/{case_id}",
    response_model=DecisionDetailResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Retrieve full validated decision details for one case_id",
)
def get_decision_by_id(
    case_id: str = ApiPath(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    include_sample: bool = Query(default=True),
    service: DecisionBackendService = Depends(get_backend_service),
) -> DecisionDetailResponse:
    return service.get_decision_detail(case_id, include_sample=include_sample)


@router.get(
    "/portfolio/summary",
    response_model=PortfolioSummaryResponse,
    responses={503: {"model": ErrorResponse}},
    summary="Retrieve aggregate 500-case portfolio statistics without misrepresenting projected metrics",
)
def portfolio_summary(
    service: DecisionBackendService = Depends(get_backend_service),
) -> PortfolioSummaryResponse:
    return service.get_portfolio_summary()


@router.get(
    "/export/csv",
    responses={404: {"model": ErrorResponse}},
    summary="Download the validated 500-row output.csv safely",
)
def export_csv(
    service: DecisionBackendService = Depends(get_backend_service),
) -> FileResponse:
    csv_path = service.get_export_csv_path()
    return FileResponse(
        path=str(csv_path),
        media_type="text/csv; charset=utf-8",
        filename="output.csv",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/export/json",
    responses={404: {"model": ErrorResponse}},
    summary="Download the validated 500-case decisions as JSON",
)
def export_json(
    service: DecisionBackendService = Depends(get_backend_service),
) -> Response:
    payload_bytes = service.get_export_json_bytes()
    return Response(
        content=payload_bytes,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="decisions.json"',
            "X-Content-Type-Options": "nosniff",
        },
    )
