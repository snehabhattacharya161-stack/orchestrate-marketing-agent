import type {
  DecisionDetailResponse,
  DecisionListResponse,
  DecisionStatus,
  DecisionSubmitRequest,
  ErrorResponse,
  HealthResponse,
  ObjectiveType,
  PortfolioSummaryResponse,
} from "../types/api";

export const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (configured && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, "");
  }
  return import.meta.env.PROD ? "" : DEFAULT_API_BASE_URL;
}

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly details: string[];

  constructor(message: string, status: number, errorCode = "api_error", details: string[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = errorCode;
    this.details = details;
  }
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  signal?: AbortSignal
): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const response = await fetch(url, {
    ...init,
    signal,
    headers: {
      Accept: "application/json",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(init.headers ?? {}),
    },
  });

  if (!response.ok) {
    let message = `Request failed with HTTP ${response.status}`;
    let errorCode = `http_${response.status}`;
    let details: string[] = [];
    try {
      const payload = (await response.json()) as Partial<ErrorResponse>;
      if (payload.message) message = payload.message;
      if (payload.error_code) errorCode = payload.error_code;
      if (Array.isArray(payload.details)) details = payload.details;
    } catch {
      // Ignore non-JSON error body
    }
    throw new ApiError(message, response.status, errorCode, details);
  }

  return (await response.json()) as T;
}

export interface DecisionListQuery {
  limit?: number;
  offset?: number;
  status?: DecisionStatus | "";
  campaign_id?: string;
  objective?: ObjectiveType | "";
  funded?: "all" | "true" | "false";
}

export const apiClient = {
  getHealth(signal?: AbortSignal): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/api/health", {}, signal);
  },

  getPortfolioSummary(signal?: AbortSignal): Promise<PortfolioSummaryResponse> {
    return requestJson<PortfolioSummaryResponse>("/api/portfolio/summary", {}, signal);
  },

  listDecisions(query: DecisionListQuery = {}, signal?: AbortSignal): Promise<DecisionListResponse> {
    const params = new URLSearchParams();
    if (query.limit !== undefined) params.set("limit", String(query.limit));
    if (query.offset !== undefined) params.set("offset", String(query.offset));
    if (query.status) params.set("status", query.status);
    if (query.campaign_id) params.set("campaign_id", query.campaign_id);
    if (query.objective) params.set("objective", query.objective);
    if (query.funded === "true") params.set("funded", "true");
    if (query.funded === "false") params.set("funded", "false");
    const qs = params.toString();
    return requestJson<DecisionListResponse>(`/api/decisions${qs ? `?${qs}` : ""}`, {}, signal);
  },

  getDecisionById(
    caseId: string,
    includeSample = true,
    signal?: AbortSignal
  ): Promise<DecisionDetailResponse> {
    const encoded = encodeURIComponent(caseId.trim());
    return requestJson<DecisionDetailResponse>(
      `/api/decisions/${encoded}?include_sample=${includeSample ? "true" : "false"}`,
      {},
      signal
    );
  },

  submitDecision(
    payload: DecisionSubmitRequest,
    signal?: AbortSignal
  ): Promise<DecisionDetailResponse> {
    return requestJson<DecisionDetailResponse>(
      "/api/decisions",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      signal
    );
  },

  getCsvExportUrl(): string {
    return `${getApiBaseUrl()}/api/export/csv`;
  },

  getJsonExportUrl(): string {
    return `${getApiBaseUrl()}/api/export/json`;
  },

  async downloadExport(kind: "csv" | "json"): Promise<void> {
    const url = kind === "csv" ? this.getCsvExportUrl() : this.getJsonExportUrl();
    const response = await fetch(url);
    if (!response.ok) {
      throw new ApiError(`Failed to export ${kind.toUpperCase()} (HTTP ${response.status})`, response.status);
    }
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = kind === "csv" ? "output.csv" : "decisions.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(objectUrl);
  },
};
