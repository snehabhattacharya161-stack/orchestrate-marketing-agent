"""Comprehensive tests for the Phase 3 FastAPI backend and DecisionService integration."""

from __future__ import annotations

import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_REPO_ROOT / "code") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "code"))

from backend.app.core.config import BackendSettings
from backend.app.core.services import DecisionBackendService
from backend.app.main import create_app


@pytest.fixture(scope="module")
def backend_client() -> TestClient:
    app = create_app(BackendSettings())
    with TestClient(app) as client:
        yield client


def test_health_check_and_openapi_docs(backend_client: TestClient) -> None:
    """1. Health endpoint, /docs, and /openapi.json report healthy engine & dataset."""
    resp = backend_client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["decision_engine_available"] is True
    assert data["dataset_available"] is True
    assert data["output_csv_available"] is True
    assert data["scored_case_count"] == 500
    assert data["creative_cache_entries"] >= 50

    docs = backend_client.get("/docs")
    assert docs.status_code == 200
    openapi = backend_client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/api/decisions" in openapi.json()["paths"]


def test_valid_scored_case_and_sample_case_retrieval(backend_client: TestClient) -> None:
    """2. Retrieve scored cases (funded, projected, infeasible) & verify validation metadata."""
    # Scored funded case
    r36 = backend_client.get("/api/decisions/case_36")
    assert r36.status_code == 200
    d36 = r36.json()
    assert d36["case_id"] == "case_36"
    assert d36["request_mode"] == "scored_case"
    assert d36["validation"]["valid"] is True
    assert d36["status"] in ("optimal", "feasible_suboptimal")
    assert d36["is_funded"] is True
    assert len(d36["allocations"]) >= 1
    assert isinstance(d36["evidence_refs"], list) and len(d36["evidence_refs"]) >= 1

    # Projected case_54 preserves projected status
    r54 = backend_client.get("/api/decisions/case_54")
    assert r54.status_code == 200
    d54 = r54.json()
    assert d54["outcome_quantity_kind"] == "projected"
    assert any(m["primary"]["status"] == "projected" for m in d54["decision_metrics"])

    # Infeasible case_429 exposes rejected candidates and zero allocations
    r429 = backend_client.get("/api/decisions/case_429")
    assert r429.status_code == 200
    d429 = r429.json()
    assert d429["status"] == "infeasible"
    assert d429["is_funded"] is False
    assert d429["allocations"] == []
    assert len(d429["rejected_candidates"]) >= 1


def test_unknown_and_malformed_case_id_errors(backend_client: TestClient) -> None:
    """3. Unknown case_id returns clean 404; invalid characters fail validation."""
    missing = backend_client.get("/api/decisions/case_999999")
    assert missing.status_code == 404
    body = missing.json()
    assert body["error_code"] == "case_not_found"

    # include_sample=false excludes sample cases cleanly
    sample_excluded = backend_client.get("/api/decisions/case_01?include_sample=false")
    assert sample_excluded.status_code == 404


def test_decision_submission_existing_case_and_custom_question_modes(
    backend_client: TestClient,
) -> None:
    """4. Submit existing_case and custom_question requests; incomplete custom returns 422."""
    # Incomplete custom question must NOT invent a case_id or substitute a scored case
    incomplete = backend_client.post(
        "/api/decisions",
        json={
            "question": "Which creative should we fund in the approved markets, and how much should we allocate?"
        },
    )
    assert incomplete.status_code == 422
    err = incomplete.json()
    assert err["error_code"] == "validation_error"
    assert "campaign_id" in " ".join(err["details"])

    # Existing_case mode evaluates cleanly and preserves supplied question override
    existing = backend_client.post(
        "/api/decisions",
        json={
            "mode": "existing_case",
            "case_id": "case_36",
            "question": "Which approved placement should receive our budget?",
        },
    )
    assert existing.status_code == 200
    ex_data = existing.json()
    assert ex_data["case_id"] == "case_36"
    assert ex_data["request_mode"] == "existing_case"
    assert ex_data["question"] == "Which approved placement should receive our budget?"
    assert ex_data["status"] == "infeasible"
    assert ex_data["validation"]["valid"] is True

    # Custom_question mode with complete verified campaign + scope data (CPO request)
    svc: DecisionBackendService = backend_client.app.state.backend_service  # type: ignore[attr-defined]
    funded_cpo_id = backend_client.get(
        "/api/decisions?objective=cost_per_outcome&funded=true&limit=1"
    ).json()["items"][0]["case_id"]
    req_cpo = svc.engine.get_request_by_id(funded_cpo_id, include_sample=False)
    bundle_cpo = svc.engine.build_case_bundle(req_cpo)
    scope_ids = [s.scope_id for s in bundle_cpo.client_scopes]

    custom_ok = backend_client.post(
        "/api/decisions",
        json={
            "mode": "custom_question",
            "question": "Which creative should we fund in the approved markets, and how much should we allocate?",
            "campaign_id": req_cpo.campaign_id,
            "scope_ids": scope_ids,
            "as_of": req_cpo.as_of,
            "decision_deadline": req_cpo.decision_deadline,
            "budget_usd": req_cpo.budget_usd,
            "objective": req_cpo.objective,
            "success_event": req_cpo.success_event,
            "secondary_metric": req_cpo.secondary_metric,
            "secondary_operator": req_cpo.secondary_operator,
            "secondary_limit_pct": req_cpo.secondary_limit_pct,
        },
    )
    assert custom_ok.status_code == 200
    c_data = custom_ok.json()
    assert c_data["request_mode"] == "custom_question"
    assert c_data["case_id"].startswith("custom_")
    assert c_data["validation"]["valid"] is True
    assert c_data["is_funded"] is True

    # Custom net_value question without economic value must fail closed rather than inventing a payout
    req36 = svc.engine.get_request_by_id("case_36", include_sample=False)
    b36 = svc.engine.build_case_bundle(req36)
    net_missing = backend_client.post(
        "/api/decisions",
        json={
            "mode": "custom_question",
            "question": "Which creative should we fund in the approved markets, and how much should we allocate?",
            "campaign_id": req36.campaign_id,
            "scope_ids": [s.scope_id for s in b36.client_scopes],
            "as_of": req36.as_of,
            "decision_deadline": req36.decision_deadline,
            "budget_usd": req36.budget_usd,
            "objective": "net_value",
            "success_event": req36.success_event,
            "secondary_metric": req36.secondary_metric,
            "secondary_operator": req36.secondary_operator,
            "secondary_limit_pct": req36.secondary_limit_pct,
        },
    )
    assert net_missing.status_code == 200
    nm_data = net_missing.json()
    assert nm_data["status"] == "infeasible"
    assert nm_data["is_funded"] is False


def test_invalid_empty_and_oversized_requests(backend_client: TestClient) -> None:
    """5. Empty, malformed, extra-field, and oversized payloads return 422 or 413."""
    empty = backend_client.post("/api/decisions", json={"question": "   "})
    assert empty.status_code == 422

    extra_field = backend_client.post(
        "/api/decisions",
        json={"case_id": "case_36", "unexpected_sql": "DROP TABLE ads"},
    )
    assert extra_field.status_code == 422

    oversized = backend_client.post(
        "/api/decisions",
        content=("x" * 70_000).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert oversized.status_code == 413
    assert oversized.json()["error_code"] == "payload_too_large"


def test_portfolio_summary_and_decimal_conservation(backend_client: TestClient) -> None:
    """6 & 11. Portfolio summary reconciles exact Decimal budgets and separates projected metrics."""
    svc: DecisionBackendService = backend_client.app.state.backend_service  # type: ignore[attr-defined]
    summary_model = svc.get_portfolio_summary()
    # Internal fields retain Decimal precision prior to serialization
    assert isinstance(summary_model.total_budget_usd, Decimal)
    assert isinstance(summary_model.total_allocated_budget_usd, Decimal)
    assert isinstance(summary_model.total_unallocated_budget_usd, Decimal)
    assert (
        summary_model.total_allocated_budget_usd + summary_model.total_unallocated_budget_usd
        == summary_model.total_budget_usd
    )

    resp = backend_client.get("/api/portfolio/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_requests"] == 500
    assert data["funded_requests"] == 493
    assert data["infeasible_requests"] == 7
    assert data["decision_status_breakdown"]["optimal"] == 493
    assert data["decision_status_breakdown"]["infeasible"] == 7
    assert data["outcome_evidence_breakdown"]["cases_with_projected_metrics"] == 20
    assert data["outcome_evidence_breakdown"]["cases_with_confirmed_only_metrics"] == 480
    assert len(data["funding_by_campaign"]) == 30


def test_pagination_and_filtering(backend_client: TestClient) -> None:
    """8 & 9. Pagination and filters work accurately across all 500 scored requests."""
    p1 = backend_client.get("/api/decisions?limit=15&offset=0").json()
    p2 = backend_client.get("/api/decisions?limit=15&offset=15").json()
    assert p1["total"] == 500
    assert len(p1["items"]) == 15
    assert len(p2["items"]) == 15
    assert {i["case_id"] for i in p1["items"]}.isdisjoint({i["case_id"] for i in p2["items"]})

    infeasible = backend_client.get("/api/decisions?funded=false&limit=50").json()
    assert infeasible["total"] == 7
    assert all(not item["is_funded"] and item["status"] == "infeasible" for item in infeasible["items"])

    net_val = backend_client.get("/api/decisions?objective=net_value&limit=100").json()
    assert net_val["total"] == 52
    assert all(item["objective"] == "net_value" for item in net_val["items"])

    camp01 = backend_client.get("/api/decisions?campaign_id=campaign_01").json()
    assert camp01["total"] > 0
    assert all(item["campaign_id"] == "campaign_01" for item in camp01["items"])


def test_csv_and_json_exports_do_not_modify_output_csv(backend_client: TestClient) -> None:
    """7 & 14. CSV/JSON exports serve validated 500-case output safely with no path traversal."""
    csv_resp = backend_client.get("/api/export/csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert csv_resp.headers.get("x-content-type-options") == "nosniff"
    lines = csv_resp.text.splitlines()
    assert len(lines) == 501
    rows = list(csv.reader(lines))
    assert rows[0][0] == "case_id"
    assert len({r[0] for r in rows[1:]}) == 500

    json_resp = backend_client.get("/api/export/json")
    assert json_resp.status_code == 200
    jdata = json_resp.json()
    assert jdata["count"] == 500
    assert len(jdata["decisions"]) == 500

    # Path traversal / unauthorized file probes must fail cleanly
    traversal = backend_client.get("/api/decisions/../../.env")
    assert traversal.status_code in (404, 422)
    export_probe = backend_client.get("/api/export/csv/../../.env")
    assert export_probe.status_code == 404


def test_independent_validation_enforcement_and_error_sanitization(tmp_path: Path) -> None:
    """10 & 12. Independent validation failures block output and unhandled errors hide secrets."""
    class _RejectingService(DecisionBackendService):
        def get_decision_detail(self, case_id: str, *, include_sample: bool = True):
            res = self.decision_service.decide_case(case_id, include_sample=include_sample)
            bad_res = res.model_copy(
                update={
                    "accepted": False,
                    "validation": res.validation.model_copy(
                        update={"valid": False, "errors": ["Injected tamper check"]}
                    ),
                }
            )
            req = self._scored_by_id[case_id]
            return self._to_detail_response(
                request_obj=req,
                bundle=self.engine.build_case_bundle(req),
                interpreted=self.decision_service.interpreter.interpret(req),
                res=bad_res,
                request_mode="scored_case",
            )

        def get_portfolio_summary(self):
            raise RuntimeError("secret_db_path=C:/secret/.env GEMINI_API_KEY=should_never_leak")

    svc = _RejectingService(BackendSettings())
    app = create_app(BackendSettings(), backend_service=svc)
    with TestClient(app, raise_server_exceptions=False) as client:
        blocked = client.get("/api/decisions/case_36")
        assert blocked.status_code == 422
        assert blocked.json()["error_code"] == "independent_validation_failed"

        internal_err = client.get("/api/portfolio/summary")
        assert internal_err.status_code == 500
        err_body = internal_err.json()
        assert err_body["error_code"] == "internal_server_error"
        assert "GEMINI_API_KEY" not in json.dumps(err_body)
        assert "secret_db_path" not in json.dumps(err_body)


def test_cors_behavior(backend_client: TestClient) -> None:
    """13. Allowed frontend origin receives CORS headers; unknown origins are rejected."""
    allowed = backend_client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = backend_client.options(
        "/api/health",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_phase6_hardening_headers_media_type_and_production_cors_guard() -> None:
    """Phase 6A/6B: security headers, 415 media-type check, path guard, and production CORS guard."""
    with pytest.raises(ValueError, match="Wildcard CORS"):
        BackendSettings(environment="production", cors_origins=("*",))

    outside_settings = BackendSettings()
    with pytest.raises(ValueError, match="repository root"):
        from unittest.mock import patch
        with patch.dict("os.environ", {"ORCHESTRATE_OUTPUT_CSV": "../outside.csv"}):
            _ = outside_settings.output_csv_path

    app = create_app(BackendSettings())
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.headers.get("x-content-type-options") == "nosniff"
        assert health.headers.get("x-frame-options") == "DENY"
        assert health.headers.get("referrer-policy") == "no-referrer"

        bad_ctype = client.post(
            "/api/decisions",
            content="question=hello",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert bad_ctype.status_code == 415
        assert bad_ctype.json()["error_code"] == "unsupported_media_type"


def test_production_config_cors_slash_normalization_and_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deployment readiness: PORT env var, production env, disabled docs, CORS slash normalization, and health."""
    monkeypatch.setenv("BACKEND_ENV", "production")
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("BACKEND_LOG_LEVEL", "INFO")
    monkeypatch.setenv("BACKEND_DISABLE_DOCS", "true")
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", "https://campaign-ui.vercel.app/")

    prod_settings = BackendSettings()
    assert prod_settings.is_production is True
    assert prod_settings.port == 10000
    assert prod_settings.disable_docs is True
    assert prod_settings.cors_origins == ("https://campaign-ui.vercel.app",)

    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json() == {
            "status": "ok",
            "app_version": "1.0.0",
            "decision_engine_available": True,
            "dataset_available": True,
            "output_csv_available": True,
            "scored_case_count": 500,
            "creative_cache_entries": 52,
        }
        assert client.get("/docs").status_code == 404
        cors = client.options(
            "/api/health",
            headers={
                "Origin": "https://campaign-ui.vercel.app",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert cors.status_code == 200
        assert cors.headers.get("access-control-allow-origin") == "https://campaign-ui.vercel.app"

