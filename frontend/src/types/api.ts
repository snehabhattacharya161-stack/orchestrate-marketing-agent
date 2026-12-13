export type ObjectiveType = "cost_per_outcome" | "net_value" | "max_confirmed_outcomes";
export type DecisionStatus = "optimal" | "feasible_suboptimal" | "infeasible";
export type OutcomeQuantityKind = "confirmed" | "projected";
export type PrimaryMetricStatus = "confirmed" | "pending" | "unavailable" | "projected";
export type SecondaryMetricStatus = "confirmed" | "pending" | "unavailable" | "partial_window";

export interface ErrorResponse {
  error_code: string;
  message: string;
  details: string[];
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app_version: string;
  decision_engine_available: boolean;
  dataset_available: boolean;
  output_csv_available: boolean;
  scored_case_count: number;
  creative_cache_entries: number;
}

export interface AllocationItemDTO {
  ad_variant_id: string;
  scope: { scope_id: string };
  allocation_usd: number;
  outcome_quantity_kind?: OutcomeQuantityKind | null;
  basis_note?: string | null;
}

export interface PrimaryMetricDTO {
  name: string;
  unit: string;
  value: number | null;
  status: PrimaryMetricStatus;
}

export interface SecondaryMetricDTO {
  name: string;
  unit: string;
  value: number | null;
  status: SecondaryMetricStatus;
  limit: number;
  operator: "<=" | ">=";
  meets_limit: boolean | null;
  numerator?: number | null;
  denominator?: number | null;
}

export interface CandidateMetricDTO {
  ad_variant_id: string;
  scope: { scope_id: string };
  spend_usd: number;
  qualifying_outcomes: number | null;
  primary: PrimaryMetricDTO;
  secondary: SecondaryMetricDTO;
}

export interface RejectedCandidateDTO {
  ad_id: string;
  scope_id: string;
  reasons: string[];
  source_ids: string[];
}

export interface BindingConstraintDTO {
  constraint_type: string;
  target_id: string;
  limit_value: string;
  utilized_value: string;
  detail: string;
}

export interface CreativeRecommendationDTO {
  ad_variant_id: string | null;
  element: string;
  proposed_change: string;
  reference: string;
  reason: string;
  source_id: string;
}

export interface CreativeSummaryDTO {
  ad_id: string;
  ad_source: "campaign" | "peer";
  media_kind: string;
  analysis_status: string;
  cta: string | null;
  direct_visual_observations: string[];
  visible_text_ocr: string[];
  causal_guardrail_note: string;
}

export interface ComparisonItemDTO {
  status: "analyzed" | "proposed";
  comparison_id: string | null;
  arms: string[];
  varied: string[];
  held_fixed: string[];
  finding?: string | null;
  decision_rule?: string | null;
  slot_label?: string | null;
  estimated_cost_usd?: number;
  available_for_test_usd?: number;
  fits_budget?: boolean;
  has_sufficient_audience?: boolean;
  fits_deadline?: boolean;
}

export interface EvidenceRefDTO {
  source_id: string;
  detail: string;
}

export interface ValidationSummaryDTO {
  valid: boolean;
  validation_route: string;
  recomputed_total_allocated_usd: number;
  recomputed_unallocated_budget_usd: number;
  checks_passed: number;
  checks_total: number;
  errors: string[];
}

export interface DecisionDetailResponse {
  case_id: string;
  request_mode: "scored_case" | "existing_case" | "custom_question";
  campaign_id: string;
  campaign_title: string | null;
  question: string;
  as_of: string;
  decision_deadline: string;
  objective: ObjectiveType;
  success_event: string;
  formula_type: string;
  outcome_quantity_kind: OutcomeQuantityKind;
  status: DecisionStatus;
  is_funded: boolean;
  budget_usd: number;
  total_allocated_usd: number;
  unallocated_budget_usd: number;
  objective_value: number | null;
  objective_unit: string;
  allocations: AllocationItemDTO[];
  decision_metrics: CandidateMetricDTO[];
  creative_recommendations: CreativeRecommendationDTO[];
  creative_summaries: CreativeSummaryDTO[];
  comparisons: ComparisonItemDTO[];
  evidence_refs: EvidenceRefDTO[];
  rejected_candidates: RejectedCandidateDTO[];
  binding_constraints: BindingConstraintDTO[];
  unresolved_uncertainties: string[];
  conflicts: unknown[];
  rationale: string;
  validation: ValidationSummaryDTO;
}

export interface DecisionSummaryItem {
  case_id: string;
  campaign_id: string;
  campaign_title: string | null;
  as_of: string;
  decision_deadline: string;
  objective: ObjectiveType;
  success_event: string;
  status: DecisionStatus;
  is_funded: boolean;
  outcome_quantity_kind: OutcomeQuantityKind;
  budget_usd: number;
  allocated_budget_usd: number;
  unallocated_budget_usd: number;
  allocation_count: number;
  rationale_preview: string;
}

export interface DecisionListResponse {
  total: number;
  limit: number;
  offset: number;
  items: DecisionSummaryItem[];
}

export interface CampaignFundingSummary {
  campaign_id: string;
  campaign_title: string | null;
  request_count: number;
  funded_count: number;
  infeasible_count: number;
  total_budget_usd: number;
  total_allocated_usd: number;
  total_unallocated_usd: number;
}

export interface PortfolioSummaryResponse {
  total_requests: number;
  funded_requests: number;
  infeasible_requests: number;
  total_budget_usd: number;
  total_allocated_budget_usd: number;
  total_unallocated_budget_usd: number;
  objective_distribution: Record<string, number>;
  decision_status_breakdown: Record<string, number>;
  outcome_evidence_breakdown: Record<string, number>;
  funding_by_campaign: CampaignFundingSummary[];
}

export interface DecisionSubmitRequest {
  mode: "existing_case" | "custom_question";
  case_id?: string;
  question?: string;
  include_sample?: boolean;
  campaign_id?: string;
  scope_ids?: string[];
  as_of?: string;
  decision_deadline?: string;
  budget_usd?: number;
  objective?: ObjectiveType;
  success_event?: string;
  outcome_value_usd?: number;
  incentive_cost_usd?: number;
  secondary_metric?: string;
  secondary_operator?: "<=" | ">=";
  secondary_limit_pct?: number;
}
