"use client";

import { useState } from "react";
import { api, type Invoice, type InvoiceCorrection, type Issue, type LineItem } from "@/lib/api";
import { ConfidenceDot, SeverityPill } from "./StatusBadge";

const FIELDS: { key: keyof InvoiceCorrection; label: string; type?: string }[] = [
  { key: "invoice_number", label: "Invoice number" },
  { key: "invoice_date", label: "Invoice date", type: "date" },
  { key: "supplier_name", label: "Supplier" },
  { key: "customer_name", label: "Customer" },
  { key: "subtotal", label: "Subtotal", type: "number" },
  { key: "tax", label: "Tax", type: "number" },
  { key: "total", label: "Total", type: "number" },
  { key: "currency", label: "Currency" },
];

type FormState = Record<string, string>;

function toForm(invoice: Invoice): FormState {
  return Object.fromEntries(FIELDS.map(({ key }) => [key, (invoice[key] as string | null) ?? ""]));
}

export function InvoiceEditor({
  invoice,
  issues,
  onSaved,
}: {
  invoice: Invoice;
  issues: Issue[];
  onSaved: () => void;
}) {
  const [form, setForm] = useState<FormState>(() => toForm(invoice));
  const [items, setItems] = useState<LineItem[]>(invoice.line_items);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const original = toForm(invoice);
  const changedFields = FIELDS.filter(({ key }) => form[key] !== original[key]);
  const itemsChanged = JSON.stringify(items) !== JSON.stringify(invoice.line_items);

  async function save() {
    const changes: InvoiceCorrection = {};
    for (const { key } of changedFields) {
      (changes as Record<string, string | null>)[key] = form[key].trim() === "" ? null : form[key].trim();
    }
    if (itemsChanged) changes.line_items = items;
    setSaving(true);
    setMessage(null);
    try {
      await api.correctInvoice(invoice.id, changes);
      setMessage("Saved. Validation was re-run.");
      onSaved();
    } catch (e) {
      setMessage(`Save failed: ${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  }

  async function approve() {
    await api.approveInvoice(invoice.id);
    onSaved();
  }

  function updateItem(index: number, key: keyof LineItem, value: string) {
    setItems(items.map((item, i) => (i === index ? { ...item, [key]: value === "" ? null : value } : item)));
  }

  return (
    <div className="card space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-lg font-semibold">
            Invoice {invoice.invoice_number ?? <span className="text-slate-400">(no number)</span>}
          </h3>
          <p className="text-xs text-slate-500">
            {invoice.source_ref} · extracted by <b>{invoice.extraction_method}</b>
            {invoice.is_corrected && " · manually corrected"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {invoice.needs_review ? (
            <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-800">needs review</span>
          ) : (
            <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-medium text-emerald-700">ok</span>
          )}
          {invoice.needs_review && (
            <button className="btn-secondary" onClick={approve} title="Accept the invoice as it is">
              Approve as is
            </button>
          )}
        </div>
      </div>

      {issues.length > 0 && (
        <ul className="space-y-1.5">
          {issues.map((issue) => (
            <li key={issue.id} className="flex items-start gap-2 text-sm">
              <SeverityPill severity={issue.severity} />
              <span>
                <code className="text-xs text-slate-500">{issue.code}</code> {issue.message}
              </span>
            </li>
          ))}
        </ul>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        {FIELDS.map(({ key, label, type }) => (
          <div key={key}>
            <div className="flex items-center justify-between">
              <label className="label">{label}</label>
              <ConfidenceDot value={invoice.field_confidence[key]} />
            </div>
            <input
              aria-label={label}
              className={`input ${form[key] !== original[key] ? "border-indigo-500 bg-indigo-50" : ""}`}
              type={type ?? "text"}
              step={type === "number" ? "0.01" : undefined}
              value={form[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
            />
          </div>
        ))}
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h4 className="text-sm font-semibold">Line items</h4>
          <button
            className="btn-secondary"
            onClick={() => setItems([...items, { description: "", quantity: null, unit_price: null, amount: null }])}
          >
            Add line
          </button>
        </div>
        <table className="data">
          <thead>
            <tr>
              <th>Description</th>
              <th className="w-24">Qty</th>
              <th className="w-32">Unit price</th>
              <th className="w-32">Amount</th>
              <th className="w-10" />
            </tr>
          </thead>
          <tbody>
            {items.map((item, i) => (
              <tr key={i}>
                {(["description", "quantity", "unit_price", "amount"] as const).map((key) => (
                  <td key={key}>
                    <input
                      className="input"
                      type={key === "description" ? "text" : "number"}
                      step="0.01"
                      value={item[key] ?? ""}
                      onChange={(e) => updateItem(i, key, e.target.value)}
                    />
                  </td>
                ))}
                <td>
                  <button
                    className="text-slate-400 hover:text-red-600"
                    onClick={() => setItems(items.filter((_, j) => j !== i))}
                    aria-label="Remove line"
                  >
                    ✕
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {invoice.extraction_notes.length > 0 && (
        <details className="text-xs text-slate-500">
          <summary className="cursor-pointer">Extraction notes ({invoice.extraction_notes.length})</summary>
          <ul className="mt-1 list-disc pl-5">
            {invoice.extraction_notes.map((note, i) => (
              <li key={i}>{note}</li>
            ))}
          </ul>
        </details>
      )}

      <div className="flex items-center gap-3">
        <button className="btn-primary" disabled={saving || (!changedFields.length && !itemsChanged)} onClick={save}>
          {saving ? "Saving..." : "Save corrections"}
        </button>
        {message && <span className="text-sm text-slate-600">{message}</span>}
      </div>
    </div>
  );
}
