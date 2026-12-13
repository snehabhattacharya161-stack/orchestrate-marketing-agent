import type { ObjectiveType } from "../types/api";

export function formatCurrency(value: number | null | undefined, maximumFractionDigits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Unavailable";
  }
  const hasDecimals = Math.abs(value - Math.round(value)) > 1e-9;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: hasDecimals ? 2 : 0,
    maximumFractionDigits
  }).format(value);
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Unavailable";
  }
  return `${value.toFixed(2)}%`;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "Unavailable";
  }
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatObjectiveLabel(objective: ObjectiveType | string): string {
  switch (objective) {
    case "cost_per_outcome":
      return "Cost Per Outcome (CPO)";
    case "net_value":
      return "Net Value";
    case "max_confirmed_outcomes":
      return "Max Confirmed Outcomes";
    default:
      return objective;
  }
}

export function formatShortObjective(objective: string): string {
  switch (objective) {
    case "cost_per_outcome":
      return "CPO";
    case "net_value":
      return "Net Value";
    case "max_confirmed_outcomes":
      return "Max Outcomes";
    default:
      return objective;
  }
}
