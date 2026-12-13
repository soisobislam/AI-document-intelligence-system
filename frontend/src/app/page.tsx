"use client";

import { useCallback, useEffect, useState } from "react";
import { DocumentTable } from "@/components/DocumentTable";
import { UploadZone } from "@/components/UploadZone";
import { api, isActive, type DocumentPage, type DocumentStatus, type Stats } from "@/lib/api";

const STATUSES: (DocumentStatus | "")[] = ["", "queued", "processing", "completed", "needs_review", "failed"];
const PAGE_SIZE = 25;
const POLL_MS = 2000;

export default function DocumentsPage() {
  const [page, setPage] = useState<DocumentPage | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [status, setStatus] = useState<DocumentStatus | "">("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [docs, s] = await Promise.all([
        api.listDocuments({ status: status || undefined, q: q || undefined, limit: PAGE_SIZE, offset }),
        api.stats(),
      ]);
      setPage(docs);
      setStats(s);
      setError(null);
    } catch (e) {
      setError(`Cannot reach the API: ${(e as Error).message}`);
    }
  }, [status, q, offset]);

  useEffect(() => {
    load();
  }, [load]);

  // Poll while anything is still queued or processing.
  const active = page?.items.some((d) => isActive(d.status)) ?? false;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [active, load]);

  async function reprocessFailed() {
    const { requeued } = await api.reprocessFailed();
    if (requeued.length) load();
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Documents</h1>

      {stats && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
          <Stat label="Completed" value={stats.documents_by_status.completed} />
          <Stat label="Needs review" value={stats.documents_by_status.needs_review} tone="amber" />
          <Stat label="Failed" value={stats.documents_by_status.failed} tone="red" />
          <Stat label="In progress" value={stats.documents_by_status.queued + stats.documents_by_status.processing} />
          <Stat label="Invoices" value={stats.invoices} />
        </div>
      )}

      <UploadZone onUploaded={load} />

      <div className="card space-y-4">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-64 flex-1">
            <label className="label">Keyword</label>
            <input
              className="input"
              placeholder="Invoice number, supplier, any text..."
              value={q}
              onChange={(e) => {
                setOffset(0);
                setQ(e.target.value);
              }}
            />
          </div>
          <div>
            <label className="label">Status</label>
            <select
              className="input"
              value={status}
              onChange={(e) => {
                setOffset(0);
                setStatus(e.target.value as DocumentStatus | "");
              }}
            >
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s ? s.replace("_", " ") : "All"}
                </option>
              ))}
            </select>
          </div>
          <button className="btn-secondary" onClick={load}>
            Refresh
          </button>
          <button className="btn-secondary" onClick={reprocessFailed} disabled={!stats?.documents_by_status.failed}>
            Reprocess failed
          </button>
        </div>

        {error && <p className="text-sm text-red-600">{error}</p>}
        {page && <DocumentTable documents={page.items} />}

        {page && page.total > PAGE_SIZE && (
          <div className="flex items-center justify-between text-sm text-slate-500">
            <span>
              {offset + 1}-{Math.min(offset + PAGE_SIZE, page.total)} of {page.total}
            </span>
            <div className="flex gap-2">
              <button className="btn-secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE_SIZE)}>
                Previous
              </button>
              <button
                className="btn-secondary"
                disabled={offset + PAGE_SIZE >= page.total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "amber" | "red" }) {
  const color = tone === "amber" ? "text-amber-600" : tone === "red" ? "text-red-600" : "text-slate-900";
  return (
    <div className="card py-4">
      <p className="text-xs text-slate-500 uppercase">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${color}`}>{value}</p>
    </div>
  );
}
