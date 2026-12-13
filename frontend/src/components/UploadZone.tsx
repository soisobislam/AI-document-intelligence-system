"use client";

import { useRef, useState } from "react";
import { api, type UploadResponse } from "@/lib/api";

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv";

export function UploadZone({ onUploaded }: { onUploaded: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function send(fileList: FileList | null) {
    const files = Array.from(fileList ?? []);
    if (files.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.upload(files));
      onUploaded();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div className="card">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          send(e.dataTransfer.files);
        }}
        onClick={() => input.current?.click()}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-10 text-center transition ${
          dragging ? "border-indigo-500 bg-indigo-50" : "border-slate-300 hover:border-indigo-400"
        }`}
      >
        <p className="font-medium">{busy ? "Uploading..." : "Drop files here or click to choose"}</p>
        <p className="mt-1 text-sm text-slate-500">PDF, JPG, PNG, TIFF, XLSX, XLS, CSV. Several files at once.</p>
        <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => send(e.target.files)} />
      </div>
      {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
      {result && (
        <p className="mt-3 text-sm text-slate-600">
          {result.accepted.length} file(s) queued.
          {result.rejected.map((r) => (
            <span key={r.filename} className="block text-red-600">
              {r.filename}: {r.reason}
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
