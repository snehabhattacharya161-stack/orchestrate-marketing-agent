import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AppRoutes from "../App";
import { apiClient, ApiError, getApiBaseUrl } from "../api/client";
import type {
  DecisionDetailResponse,
  DecisionListResponse,
  HealthResponse,
  PortfolioSummaryResponse,
} from "../types/api";

const MOCK_HEALTH: HealthResponse = {
  status: "ok",
  app_version: "1.0.0",
  decision_engine_available: true,
  dataset_available: true,
  output_csv_available: true,
  scored_case_count: 500,
  creative_cache_entries: 52,
};

const MOCK_PORTFOLIO: PortfolioSummaryResponse = {
  total_requests: 500,
  funded_requests: 493,
  infeasible_requests: 7,
  total_budget_usd: 70136,
  total_allocated_budget_usd: 62771,
  total_unallocated_budget_usd: 7365,
  objective_distribution: { cost_per_outcome: 418, max_confirmed_outcomes: 30, net_value: 52 },
  decision_status_breakdown: { optimal: 493, feasible_suboptimal: 0, infeasible: 7 },
  outcome_evidence_breakdown: { cases_with_confirmed_only_metrics: 480, cases_with_projected_metrics: 20 },
  funding_by_campaign: [
    {
      campaign_id: "campaign_01",
      campaign_title: "IKEA Wall Anchoring",
      request_count: 17,
      funded_count: 17,
      infeasible_count: 0,
      total_budget_usd: 2040,
      total_allocated_usd: 1900,
      total_unallocated_usd: 140,
    },
  ],
};

const MOCK_LIST: DecisionListResponse = {
  total: 2,
  limit: 20,
  offset: 0,
  items: [
    {
      case_id: "case_36",
      campaign_id: "campaign_02",
      campaign_title: "Target Apple Watch",
      as_of: "2026-10-15",
      decision_deadline: "2026-10-20",
      objective: "net_value",
      success_event: "fulfilled_order",
      status: "optimal",
      is_funded: true,
      outcome_quantity_kind: "confirmed",
      budget_usd: 125,
      allocated_budget_usd: 125,
      unallocated_budget_usd: 0,
      allocation_count: 1,
      rationale_preview: "Funded ad_09 at $125.",
    },
    {
      case_id: "case_54",
      campaign_id: "campaign_03",
      campaign_title: "Starbucks",
      as_of: "2026-10-15",
      decision_deadline: "2026-10-20",
      objective: "max_confirmed_outcomes",
      success_event: "pickup_order",
      status: "optimal",
      is_funded: true,
      outcome_quantity_kind: "projected",
      budget_usd: 100,
      allocated_budget_usd: 100,
      unallocated_budget_usd: 0,
      allocation_count: 1,
      rationale_preview: "Fixed block projection.",
    },
  ],
};

const MOCK_DETAIL_36: DecisionDetailResponse = {
  case_id: "case_36",
  request_mode: "scored_case",
  campaign_id: "campaign_02",
  campaign_title: "Target Apple Watch",
  question: "Maximize contribution from retained eligible units.",
  as_of: "2026-10-15",
  decision_deadline: "2026-10-20",
  objective: "net_value",
  success_event: "fulfilled_order",
  formula_type: "per_ad_direct_contribution",
  outcome_quantity_kind: "confirmed",
  status: "optimal",
  is_funded: true,
  budget_usd: 125,
  total_allocated_usd: 125,
  unallocated_budget_usd: 0,
  objective_value: 4819.36,
  objective_unit: "USD",
  allocations: [
    {
      ad_variant_id: "ad_09",
      scope: { scope_id: "scope_1379" },
      allocation_usd: 125,
      outcome_quantity_kind: "confirmed",
      basis_note: "Confirmed net_value=4819.36",
    },
  ],
  decision_metrics: [
    {
      ad_variant_id: "ad_09",
      scope: { scope_id: "scope_1379" },
      spend_usd: 60,
      qualifying_outcomes: 15,
      primary: { name: "net_value", unit: "USD", value: 4819.36, status: "confirmed" },
      secondary: {
        name: "cancellation_rate",
        unit: "percent",
        value: 5.0,
        status: "confirmed",
        limit: 10,
        operator: "<=",
        meets_limit: true,
      },
    },
    {
      ad_variant_id: "ad_11",
      scope: { scope_id: "scope_1379" },
      spend_usd: 50,
      qualifying_outcomes: null,
      primary: { name: "net_value", unit: "USD", value: null, status: "pending" },
      secondary: {
        name: "cancellation_rate",
        unit: "percent",
        value: null,
        status: "unavailable",
        limit: 10,
        operator: "<=",
        meets_limit: null,
      },
    },
  ],
  creative_recommendations: [],
  creative_summaries: [
    {
      ad_id: "ad_09",
      ad_source: "campaign",
      media_kind: "image",
      analysis_status: "analyzed_cached",
      cta: "Shop Now",
      direct_visual_observations: ["Apple Watch Series 12 close-up"],
      visible_text_ocr: ["Apple WATCH SERIES 12"],
      causal_guardrail_note: "Descriptive only.",
    },
  ],
  comparisons: [],
  evidence_refs: [{ source_id: "case_36", detail: "Budget $125" }],
  rejected_candidates: [
    { ad_id: "ad_11", scope_id: "scope_1379", reasons: ["outcomes_not_confirmed:pending"], source_ids: [] },
  ],
  binding_constraints: [],
  unresolved_uncertainties: [],
  conflicts: [],
  rationale: "Fund ad_09 in scope_1379 with $125.",
  validation: {
    valid: true,
    validation_route: "confirmed_historical_reconciliation",
    recomputed_total_allocated_usd: 125,
    recomputed_unallocated_budget_usd: 0,
    checks_passed: 9,
    checks_total: 9,
    errors: [],
  },
};

describe("Campaign Intelligence Frontend", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "getHealth").mockResolvedValue(MOCK_HEALTH);
    vi.spyOn(apiClient, "getPortfolioSummary").mockResolvedValue(MOCK_PORTFOLIO);
    vi.spyOn(apiClient, "listDecisions").mockResolvedValue(MOCK_LIST);
    vi.spyOn(apiClient, "getDecisionById").mockResolvedValue(MOCK_DETAIL_36);
  });

  it("renders Overview KPIs, confirmed vs projected split, and API status", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("Portfolio Overview", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByText("API Connected (500 cases)")).toBeInTheDocument();
    expect(screen.getByText("$62,771")).toBeInTheDocument();
    expect(screen.getByText("480")).toBeInTheDocument();
    expect(screen.getByText("20")).toBeInTheDocument();
  });

  it("renders Decisions page, filters via backend API, and navigates to detail view", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/decisions"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("case_36")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Funding Status"), "false");
    await waitFor(() => {
      expect(apiClient.listDecisions).toHaveBeenCalledWith(
        expect.objectContaining({ funded: "false", offset: 0 }),
        expect.any(AbortSignal)
      );
    });

    await user.click(screen.getByText("case_36"));
    expect(await screen.findByText("Decision Rationale")).toBeInTheDocument();
    expect(screen.getByText("Pending / Unavailable")).toBeInTheDocument();
    expect(screen.getByText("Validated (9/9 checks)")).toBeInTheDocument();
  });

  it("submits requests in Decision Workspace and displays validation errors honestly", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "submitDecision")
      .mockRejectedValueOnce(
        new ApiError("Missing required context.", 422, "validation_error", [
          "Missing required field(s): campaign_id, scope_ids.",
        ])
      )
      .mockResolvedValueOnce({ ...MOCK_DETAIL_36, request_mode: "existing_case" });

    render(
      <MemoryRouter initialEntries={["/request"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    await user.click(await screen.findByLabelText(/Custom Question Mode/i));
    await user.type(
      screen.getByLabelText(/Natural-Language Marketing Question/i),
      "Which creative should we fund?"
    );
    await user.click(screen.getByRole("button", { name: /Evaluate Decision/i }));
    expect(await screen.findByText("Missing required context.")).toBeInTheDocument();
    expect(screen.getByText(/Missing required field\(s\): campaign_id, scope_ids\./)).toBeInTheDocument();

    await user.click(screen.getByLabelText(/Existing Case Mode/i));
    await user.click(screen.getByRole("button", { name: /Evaluate Decision/i }));
    expect(await screen.findByText(/Validated Backend Decision Result/i)).toBeInTheDocument();
  });

  it("supports Creative Analysis, Campaign Performance, and Reports downloads", async () => {
    const user = userEvent.setup();
    const downloadSpy = vi.spyOn(apiClient, "downloadExport").mockResolvedValue();

    render(
      <MemoryRouter initialEntries={["/creative"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(await screen.findByText("Apple Watch Series 12 close-up")).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: /Campaign Performance/i }));
    expect(await screen.findByText("Campaign Performance & Funding")).toBeInTheDocument();
    expect(screen.getByText(/cross-case blended CPA\/ROAS is intentionally not fabricated/i)).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: /Reports/i }));
    expect(await screen.findByText("Reports & Exports")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Download output\.csv/i }));
    expect(downloadSpy).toHaveBeenCalledWith("csv");
    await user.click(screen.getByRole("button", { name: /Download decisions\.json/i }));
    expect(downloadSpy).toHaveBeenCalledWith("json");
  });

  it("updates prefilled custom question context cleanly across template cases", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "getDecisionById")
      .mockResolvedValueOnce(MOCK_DETAIL_36)
      .mockResolvedValueOnce({
        ...MOCK_DETAIL_36,
        case_id: "case_37",
        campaign_id: "campaign_21",
        objective: "cost_per_outcome",
        success_event: "fulfilled_first_app_order_from_new_install",
        question: "Which creative earns the next $130 for first app orders?",
      });

    render(
      <MemoryRouter initialEntries={["/request"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    await user.click(await screen.findByLabelText(/Custom Question Mode/i));
    await user.click(screen.getByRole("button", { name: /Prefill from case/i }));
    expect(await screen.findByDisplayValue("Maximize contribution from retained eligible units.")).toBeInTheDocument();

    const templateInput = screen.getByLabelText("Template case ID to populate context");
    await user.clear(templateInput);
    await user.type(templateInput, "case_37");
    await user.click(screen.getByRole("button", { name: /Prefill from case/i }));
    expect(await screen.findByDisplayValue("Which creative earns the next $130 for first app orders?")).toBeInTheDocument();
    expect(screen.getByDisplayValue("campaign_21")).toBeInTheDocument();
  });

  it("displays accessible error banner when API fails", async () => {
    vi.spyOn(apiClient, "getPortfolioSummary").mockRejectedValueOnce(
      new ApiError("Backend unavailable", 503, "output_unavailable")
    );
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("Backend unavailable")).toBeInTheDocument();
  });

  it("reads VITE_API_BASE_URL cleanly and strips trailing slashes", () => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.example.com/");
    expect(getApiBaseUrl()).toBe("https://api.example.com");
    expect(apiClient.getCsvExportUrl()).toBe("https://api.example.com/api/export/csv");
    vi.unstubAllEnvs();
  });
});
