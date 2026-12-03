"use client";

export function EligibilityBadge({ label }: { label: string }) {
  let classes = "bg-slate-100 text-slate-800 border-slate-300";
  if (label === "Eligible") {
    classes = "bg-emerald-50 text-emerald-900 border-emerald-600";
  } else if (label === "Partially Eligible") {
    classes = "bg-amber-50 text-amber-900 border-amber-600";
  } else if (label === "Not Eligible") {
    classes = "bg-rose-50 text-rose-900 border-rose-600";
  }

  return (
    <span
      className={`inline-flex items-center px-3 py-1 rounded-full text-xs font-bold border ${classes}`}
    >
      {label}
    </span>
  );
}
