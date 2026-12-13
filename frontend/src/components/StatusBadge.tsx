import type { DocumentStatus } from "@/lib/api";

const STYLES: Record<DocumentStatus, string> = {
  queued: "bg-slate-100 text-slate-700",
  processing: "bg-blue-100 text-blue-700",
  completed: "bg-emerald-100 text-emerald-700",
  needs_review: "bg-amber-100 text-amber-800",
  failed: "bg-red-100 text-red-700",
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  return (
    <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${STYLES[status]}`}>
      {status.replace("_", " ")}
    </span>
  );
}

export function ProgressBar({ value }: { value: number }) {
  return (
    <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-200">
      <div className="h-full bg-indigo-500 transition-all" style={{ width: `${value}%` }} />
    </div>
  );
}

const SEVERITY: Record<string, string> = {
  error: "border-red-200 bg-red-50 text-red-800",
  warning: "border-amber-200 bg-amber-50 text-amber-800",
  info: "border-sky-200 bg-sky-50 text-sky-800",
};

export function SeverityPill({ severity }: { severity: string }) {
  return <span className={`rounded border px-1.5 py-0.5 text-xs font-medium ${SEVERITY[severity]}`}>{severity}</span>;
}

export function ConfidenceDot({ value }: { value: number | undefined }) {
  if (value === undefined) return <span className="text-xs text-slate-400">not found</span>;
  const color = value >= 0.8 ? "bg-emerald-500" : value >= 0.6 ? "bg-amber-500" : "bg-red-500";
  return (
    <span className="inline-flex items-center gap-1 text-xs text-slate-500" title="Extraction confidence">
      <span className={`h-2 w-2 rounded-full ${color}`} />
      {Math.round(value * 100)}%
    </span>
  );
}
