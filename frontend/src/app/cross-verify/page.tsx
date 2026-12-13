"use client";

import { useEffect, useState } from "react";
import { api, type CrossVerifyReport, type DocumentSummary } from "@/lib/api";

export default function CrossVerifyPage() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [report, setReport] = useState<CrossVerifyReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listDocuments({ limit: 200 })
      .then((page) => setDocuments(page.items.filter((d) => d.invoice_count > 0)))
      .catch((e) => setError((e as Error).message));
  }, []);

  async function run() {
    setError(null);
    try {
      setReport(await api.crossVerify(source, target));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const picker = (value: string, onChange: (v: string) => void, label: string) => (
    <div className="flex-1">
      <label className="label">{label}</label>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Choose a document...</option>
        {documents.map((d) => (
          <option key={d.id} value={d.id}>
            {d.filename} ({d.invoice_count} invoice{d.invoice_count === 1 ? "" : "s"})
          </option>
        ))}
      </select>
    </div>
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Cross-verification</h1>
        <p className="mt-1 text-sm text-slate-500">
          Compare two documents invoice by invoice: PDF vs PDF, or a PDF batch against an Excel/CSV register. Invoices are
          matched by invoice number and supplier; dates, amounts, currency and customer are compared.
        </p>
      </div>

      <div className="card flex flex-wrap items-end gap-4">
        {picker(source, setSource, "Source document")}
        {picker(target, setTarget, "Target document")}
        <button className="btn-primary" disabled={!source || !target || source === target} onClick={run}>
          Compare
        </button>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}

      {report && (
        <div className="card space-y-4">
          <div className="flex flex-wrap gap-6 text-sm">
            <span className="text-emerald-700">✓ {report.summary.matches} matching</span>
            <span className="text-red-700">✕ {report.summary.mismatches} with differences</span>
            <span className="text-slate-600">{report.summary.only_in_source} only in source</span>
            <span className="text-slate-600">{report.summary.only_in_target} only in target</span>
          </div>
          <table className="data">
            <thead>
              <tr>
                <th>Invoice</th>
                <th>Result</th>
                <th>Differences</th>
              </tr>
            </thead>
            <tbody>
              {report.matched.map((m) => (
                <tr key={m.invoice_number}>
                  <td className="font-medium">{m.invoice_number}</td>
                  <td className={m.status === "match" ? "text-emerald-700" : "text-red-700"}>{m.status}</td>
                  <td className="text-sm">
                    {Object.entries(m.mismatches).map(([field, v]) => (
                      <div key={field}>
                        <b>{field}</b>: {v.this} ≠ {v.other}
                      </div>
                    ))}
                  </td>
                </tr>
              ))}
              {report.only_in_source.map((m, i) => (
                <tr key={`s${i}`}>
                  <td>{m.invoice_number ?? "(no number)"}</td>
                  <td className="text-slate-500">only in source</td>
                  <td>{m.total}</td>
                </tr>
              ))}
              {report.only_in_target.map((m, i) => (
                <tr key={`t${i}`}>
                  <td>{m.invoice_number ?? "(no number)"}</td>
                  <td className="text-slate-500">only in target</td>
                  <td>{m.total}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
