"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { InvoiceEditor } from "@/components/InvoiceEditor";
import { ProgressBar, SeverityPill, StatusBadge } from "@/components/StatusBadge";
import { api, isActive, type DocumentDetail } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/format";

export default function DocumentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // remounts editors after a reload

  const load = useCallback(async () => {
    try {
      setDoc(await api.getDocument(id));
      setVersion((v) => v + 1);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!doc || !isActive(doc.status)) return;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [doc, load]);

  if (error) return <p className="text-red-600">{error}</p>;
  if (!doc) return <p className="text-slate-500">Loading...</p>;

  const documentIssues = doc.issues.filter((i) => i.invoice_id === null);

  return (
    <div className="space-y-6">
      <Link href="/" className="text-sm text-indigo-700 hover:underline">
        ← All documents
      </Link>

      <div className="card flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold">{doc.filename}</h1>
          <div className="flex items-center gap-3">
            <StatusBadge status={doc.status} />
            {isActive(doc.status) && <ProgressBar value={doc.progress} />}
          </div>
          <p className="text-sm text-slate-500">
            {doc.file_type.toUpperCase()} · {formatBytes(doc.size_bytes)} · {doc.page_count ?? "?"} page(s)/sheet(s) ·
            mode {doc.extraction_mode ?? "-"}
            {doc.ocr_confidence !== null && ` · OCR confidence ${doc.ocr_confidence}%`}
            {doc.processing_ms !== null && ` · ${(doc.processing_ms / 1000).toFixed(2)}s`} · attempts {doc.attempts}
          </p>
          {doc.error_message && <p className="text-sm text-red-600">{doc.error_message}</p>}
        </div>
        <div className="flex gap-2">
          <a className="btn-secondary" href={api.fileUrl(doc.id)} target="_blank" rel="noreferrer">
            Original file
          </a>
          <button
            className="btn-secondary"
            disabled={isActive(doc.status)}
            onClick={async () => {
              await api.reprocess(doc.id);
              load();
            }}
          >
            Reprocess
          </button>
          <button
            className="btn-secondary text-red-600"
            onClick={async () => {
              if (confirm(`Delete ${doc.filename}?`)) {
                await api.deleteDocument(doc.id);
                router.push("/");
              }
            }}
          >
            Delete
          </button>
        </div>
      </div>

      {documentIssues.length > 0 && (
        <div className="card space-y-2">
          {documentIssues.map((issue) => (
            <p key={issue.id} className="flex gap-2 text-sm">
              <SeverityPill severity={issue.severity} /> {issue.message}
            </p>
          ))}
        </div>
      )}

      {doc.invoices.map((invoice) => (
        <InvoiceEditor
          key={`${invoice.id}-${version}`}
          invoice={invoice}
          issues={doc.issues.filter((i) => i.invoice_id === invoice.id)}
          onSaved={load}
        />
      ))}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="card">
          <h2 className="mb-3 font-semibold">Processing history</h2>
          <ol className="space-y-2 text-sm">
            {doc.events.map((event) => (
              <li key={event.id} className="flex justify-between gap-3 border-b border-slate-100 pb-1.5">
                <span>
                  <b>{event.stage}</b>{" "}
                  <span className={event.status === "failed" ? "text-red-600" : "text-slate-500"}>{event.status}</span>
                  {event.message && <span className="block text-xs text-slate-500">{event.message}</span>}
                </span>
                <span className="shrink-0 text-xs text-slate-400">
                  {event.duration_ms !== null && `${event.duration_ms} ms · `}
                  {formatDate(event.created_at)}
                </span>
              </li>
            ))}
          </ol>
        </div>
        <div className="card">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold">Extracted text</h2>
            {text === null && (
              <button className="btn-secondary" onClick={async () => setText((await api.getText(doc.id)).text)}>
                Show
              </button>
            )}
          </div>
          {text !== null && (
            <pre className="max-h-96 overflow-auto rounded bg-slate-50 p-3 text-xs whitespace-pre-wrap">{text || "(empty)"}</pre>
          )}
        </div>
      </div>
    </div>
  );
}
