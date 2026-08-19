import { useRef, useState } from "react";
import { api } from "./api";
import type { ImportSummary } from "./types";

/**
 * One-click "Upload Sheet" button. Opens the browser file picker and uploads the
 * chosen CSV/XLSX straight to the backend (auto-detecting students vs
 * submissions). No folder paths, no multi-step flow.
 */
export default function UploadSheetButton({
  label = "⬆ Upload Sheet",
  onDone,
}: {
  label?: string;
  onDone?: (r: ImportSummary) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pick = () => {
    setError(null);
    setResult(null);
    inputRef.current?.click();
  };

  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (inputRef.current) inputRef.current.value = ""; // allow re-picking same file
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const r = await api.importAuto(file);
      setResult(r);
      onDone?.(r);
    } catch (err: any) {
      setError(err.message || "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const s = result?.summary;
  return (
    <span style={{ display: "inline-flex", flexDirection: "column", gap: 6 }}>
      <span style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.xlsx,.xls"
          style={{ display: "none" }}
          onChange={onFile}
        />
        <button onClick={pick} disabled={busy}>
          {busy ? "Uploading…" : label}
        </button>
        {busy && <span className="muted">reading & importing…</span>}
      </span>

      {error && <span className="error-box" style={{ margin: 0 }}>{error}</span>}

      {result && s && (
        <span className="success-box" style={{ margin: 0 }}>
          Imported as <strong>{result.kind}</strong> ·{" "}
          {result.kind === "submissions" ? (
            <>
              {s.new_submissions} new submissions, {s.answers_imported} answers,{" "}
              {s.duplicate_rows} duplicates, {s.unmatched_records} unmatched
            </>
          ) : (
            <>
              {s.new_students} new students, {s.existing_students} updated,{" "}
              {s.unmatched_records} unmatched
            </>
          )}
          .
        </span>
      )}
    </span>
  );
}
