import React from "react";

type BadgeVariant =
  | "optimal"
  | "funded"
  | "feasible_suboptimal"
  | "infeasible"
  | "confirmed"
  | "projected"
  | "pending"
  | "unavailable"
  | "partial_window"
  | "valid"
  | "invalid";

const STYLES: Record<BadgeVariant, string> = {
  optimal: "bg-emerald-50 text-emerald-700 border-emerald-200",
  funded: "bg-emerald-50 text-emerald-700 border-emerald-200",
  feasible_suboptimal: "bg-amber-50 text-amber-700 border-amber-200",
  infeasible: "bg-rose-50 text-rose-700 border-rose-200",
  confirmed: "bg-sky-50 text-sky-700 border-sky-200",
  projected: "bg-violet-50 text-violet-700 border-violet-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  unavailable: "bg-slate-100 text-slate-600 border-slate-200",
  partial_window: "bg-orange-50 text-orange-700 border-orange-200",
  valid: "bg-emerald-50 text-emerald-700 border-emerald-200",
  invalid: "bg-rose-50 text-rose-700 border-rose-200",
};

const LABELS: Record<BadgeVariant, string> = {
  optimal: "Optimal",
  funded: "Funded",
  feasible_suboptimal: "Suboptimal",
  infeasible: "Infeasible",
  confirmed: "Confirmed",
  projected: "Projected",
  pending: "Pending",
  unavailable: "Unavailable",
  partial_window: "Partial Window",
  valid: "Validated",
  invalid: "Validation Failed",
};

export const StatusBadge: React.FC<{
  variant: BadgeVariant;
  label?: string;
}> = ({ variant, label }) => {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${STYLES[variant]}`}
    >
      {label ?? LABELS[variant]}
    </span>
  );
};
