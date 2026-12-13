// Typed client for the FastAPI backend.

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const API_KEY = process.env.NEXT_PUBLIC_API_KEY;

export type DocumentStatus = "queued" | "processing" | "completed" | "needs_review" | "failed";

export interface LineItem {
  description: string | null;
  quantity: string | null;
  unit_price: string | null;
  amount: string | null;
}

export interface Invoice {
  id: string;
  document_id: string;
  position: number;
  source_ref: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: string | null;
  tax: string | null;
  total: string | null;
  currency: string | null;
  line_items: LineItem[];
  field_confidence: Record<string, number>;
  extraction_method: string;
  extraction_notes: string[];
  needs_review: boolean;
  is_corrected: boolean;
}

export interface Issue {
  id: number;
  invoice_id: string | null;
  code: string;
  severity: "error" | "warning" | "info";
  field: string | null;
  message: string;
  details: Record<string, unknown>;
}

export interface ProcessingEvent {
  id: number;
  stage: string;
  status: string;
  message: string | null;
  details: Record<string, unknown>;
  duration_ms: number | null;
  created_at: string;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  file_type: string;
  size_bytes: number;
  status: DocumentStatus;
  progress: number;
  error_message: string | null;
  page_count: number | null;
  extraction_mode: string | null;
  processing_ms: number | null;
  created_at: string;
  processed_at: string | null;
  invoice_count: number;
  issue_count: number;
}

export interface DocumentDetail extends DocumentSummary {
  sha256: string;
  ocr_confidence: number | null;
  attempts: number;
  invoices: Invoice[];
  issues: Issue[];
  events: ProcessingEvent[];
}

export interface DocumentPage {
  items: DocumentSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface UploadResponse {
  accepted: { id: string; status: DocumentStatus }[];
  rejected: { filename: string; reason: string }[];
}

export interface SemanticHit {
  document: DocumentSummary;
  score: number;
  snippet: string;
}

export interface Stats {
  documents_by_status: Record<DocumentStatus, number>;
  invoices: number;
  invoices_needing_review: number;
  open_errors: number;
  avg_processing_ms: number | null;
}

export interface CrossVerifyReport {
  matched: {
    invoice_number: string;
    status: "match" | "mismatch";
    mismatches: Record<string, { this: string; other: string }>;
  }[];
  only_in_source: { invoice_number: string | null; total: string | null }[];
  only_in_target: { invoice_number: string | null; total: string | null }[];
  summary: { matches: number; mismatches: number; only_in_source: number; only_in_target: number };
}

export type InvoiceCorrection = Partial<
  Pick<Invoice, "invoice_number" | "invoice_date" | "supplier_name" | "customer_name" | "subtotal" | "tax" | "total" | "currency" | "line_items">
>;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (API_KEY) headers.set("X-API-Key", API_KEY);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");

  const response = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* non-JSON error body */
    }
    throw new Error(message);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const api = {
  upload(files: File[]) {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<UploadResponse>("/api/documents", { method: "POST", body: form });
  },
  listDocuments(params: Record<string, string | number | boolean | undefined> = {}) {
    return request<DocumentPage>(`/api/documents${query(params)}`);
  },
  getDocument: (id: string) => request<DocumentDetail>(`/api/documents/${id}`),
  getText: (id: string) => request<{ text: string }>(`/api/documents/${id}/text`),
  reprocess: (id: string) => request(`/api/documents/${id}/reprocess`, { method: "POST" }),
  reprocessFailed: () => request<{ requeued: string[] }>("/api/documents/reprocess-failed", { method: "POST" }),
  deleteDocument: (id: string) => request<void>(`/api/documents/${id}`, { method: "DELETE" }),
  correctInvoice: (id: string, changes: InvoiceCorrection) =>
    request<Invoice>(`/api/invoices/${id}`, { method: "PATCH", body: JSON.stringify(changes) }),
  approveInvoice: (id: string) => request<Invoice>(`/api/invoices/${id}/approve`, { method: "POST" }),
  semanticSearch: (q: string, limit = 10) => request<SemanticHit[]>(`/api/search/semantic${query({ q, limit })}`),
  crossVerify: (source: string, target: string) =>
    request<CrossVerifyReport>("/api/cross-verify", {
      method: "POST",
      body: JSON.stringify({ source_document_id: source, target_document_id: target }),
    }),
  stats: () => request<Stats>("/api/stats"),
  fileUrl: (id: string) => `${API_URL}/api/documents/${id}/file`,
};

export const isActive = (status: DocumentStatus) => status === "queued" || status === "processing";
