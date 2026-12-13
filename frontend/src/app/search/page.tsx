"use client";

import Link from "next/link";
import { useState } from "react";
import { DocumentTable } from "@/components/DocumentTable";
import { StatusBadge } from "@/components/StatusBadge";
import { api, type DocumentSummary, type SemanticHit } from "@/lib/api";

const EMPTY_FILTERS = {
  q: "",
  supplier: "",
  invoice_number: "",
  date_from: "",
  date_to: "",
  min_total: "",
  max_total: "",
  file_type: "",
  needs_review: "",
};

export default function SearchPage() {
  const [mode, setMode] = useState<"keyword" | "semantic">("keyword");
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [semanticQuery, setSemanticQuery] = useState("");
  const [results, setResults] = useState<DocumentSummary[] | null>(null);
  const [hits, setHits] = useState<SemanticHit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      if (mode === "keyword") {
        const page = await api.listDocuments({ ...filters, limit: 100 });
        setResults(page.items);
      } else {
        setHits(await api.semanticSearch(semanticQuery));
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  const set = (key: keyof typeof EMPTY_FILTERS) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setFilters({ ...filters, [key]: e.target.value });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Search</h1>
      <div className="flex gap-2">
        {(["keyword", "semantic"] as const).map((m) => (
          <button key={m} className={mode === m ? "btn-primary" : "btn-secondary"} onClick={() => setMode(m)}>
            {m === "keyword" ? "Keyword & filters" : "Semantic"}
          </button>
        ))}
      </div>

      <form onSubmit={run} className="card space-y-4">
        {mode === "keyword" ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
            <Field label="Keyword (full text)" className="md:col-span-2">
              <input className="input" value={filters.q} onChange={set("q")} placeholder='e.g. toner OR "freight charges"' />
            </Field>
            <Field label="Supplier">
              <input className="input" value={filters.supplier} onChange={set("supplier")} />
            </Field>
            <Field label="Invoice number">
              <input className="input" value={filters.invoice_number} onChange={set("invoice_number")} />
            </Field>
            <Field label="Date from">
              <input className="input" type="date" value={filters.date_from} onChange={set("date_from")} />
            </Field>
            <Field label="Date to">
              <input className="input" type="date" value={filters.date_to} onChange={set("date_to")} />
            </Field>
            <Field label="Min total">
              <input className="input" type="number" step="0.01" value={filters.min_total} onChange={set("min_total")} />
            </Field>
            <Field label="Max total">
              <input className="input" type="number" step="0.01" value={filters.max_total} onChange={set("max_total")} />
            </Field>
            <Field label="File type">
              <select className="input" value={filters.file_type} onChange={set("file_type")}>
                <option value="">Any</option>
                {["pdf", "png", "jpg", "tiff", "xlsx", "xls", "csv"].map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </Field>
            <Field label="Review state">
              <select className="input" value={filters.needs_review} onChange={set("needs_review")}>
                <option value="">Any</option>
                <option value="true">Needs review</option>
                <option value="false">No review needed</option>
              </select>
            </Field>
          </div>
        ) : (
          <Field label="Describe what you are looking for">
            <input
              className="input"
              value={semanticQuery}
              onChange={(e) => setSemanticQuery(e.target.value)}
              placeholder="e.g. office furniture purchases from a logistics company"
              minLength={2}
              required
            />
          </Field>
        )}
        <div className="flex gap-2">
          <button className="btn-primary" disabled={loading}>
            {loading ? "Searching..." : "Search"}
          </button>
          {mode === "keyword" && (
            <button type="button" className="btn-secondary" onClick={() => setFilters(EMPTY_FILTERS)}>
              Clear
            </button>
          )}
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
      </form>

      {mode === "keyword" && results && (
        <div className="card">
          <p className="mb-2 text-sm text-slate-500">{results.length} result(s)</p>
          <DocumentTable documents={results} />
        </div>
      )}

      {mode === "semantic" && hits && (
        <div className="space-y-3">
          {hits.length === 0 && <p className="text-sm text-slate-500">No results.</p>}
          {hits.map((hit) => (
            <div key={hit.document.id} className="card">
              <div className="flex items-center justify-between">
                <Link href={`/documents/${hit.document.id}`} className="font-medium text-indigo-700 hover:underline">
                  {hit.document.filename}
                </Link>
                <div className="flex items-center gap-3">
                  <StatusBadge status={hit.document.status} />
                  <span className="text-xs text-slate-500">similarity {(hit.score * 100).toFixed(0)}%</span>
                </div>
              </div>
              <p className="mt-2 text-sm whitespace-pre-line text-slate-600">{hit.snippet}…</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Field({ label, className, children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <div className={className}>
      <label className="label">{label}</label>
      {children}
    </div>
  );
}
