import Link from "next/link";
import type { DocumentSummary } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/format";
import { ProgressBar, StatusBadge } from "./StatusBadge";

export function DocumentTable({ documents }: { documents: DocumentSummary[] }) {
  if (documents.length === 0) {
    return <p className="py-8 text-center text-sm text-slate-500">No documents found.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="data">
        <thead>
          <tr>
            <th>File</th>
            <th>Status</th>
            <th>Invoices</th>
            <th>Issues</th>
            <th>Mode</th>
            <th>Size</th>
            <th>Time</th>
            <th>Uploaded</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => (
            <tr key={doc.id} className="hover:bg-slate-50">
              <td>
                <Link href={`/documents/${doc.id}`} className="font-medium text-indigo-700 hover:underline">
                  {doc.filename}
                </Link>
                {doc.error_message && <p className="mt-0.5 max-w-xs truncate text-xs text-red-600">{doc.error_message}</p>}
              </td>
              <td>
                <div className="flex flex-col gap-1">
                  <StatusBadge status={doc.status} />
                  {(doc.status === "queued" || doc.status === "processing") && <ProgressBar value={doc.progress} />}
                </div>
              </td>
              <td>{doc.invoice_count}</td>
              <td className={doc.issue_count ? "text-amber-700" : "text-slate-400"}>{doc.issue_count}</td>
              <td className="text-slate-500">{doc.extraction_mode ?? "-"}</td>
              <td className="text-slate-500">{formatBytes(doc.size_bytes)}</td>
              <td className="text-slate-500">{doc.processing_ms !== null ? `${(doc.processing_ms / 1000).toFixed(1)}s` : "-"}</td>
              <td className="text-slate-500">{formatDate(doc.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
