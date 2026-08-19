import { useState } from "react";
import { api } from "../api";
import type { ImportSummary } from "../types";
import { ErrorBox, SuccessBox } from "../components";

export default function ImportPage() {
  const [kind, setKind] = useState<"submissions" | "students">("submissions");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportSummary | null>(null);
  const [result, setResult] = useState<ImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [createMissing, setCreateMissing] = useState(true);

  const doPreview = async () => {
    if (!file) return;
    setBusy(true); setError(null); setResult(null); setPreview(null);
    try {
      setPreview(await api.previewImport(file, kind));
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  const doImport = async () => {
    if (!file) return;
    setBusy(true); setError(null);
    try {
      const r = kind === "submissions"
        ? await api.importSubmissions(file, createMissing)
        : await api.importStudents(file);
      setResult(r);
      setPreview(null);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <div>
      <h2 className="page-title">Import Submissions</h2>
      <p className="page-sub">Upload a CSV or XLSX exported from Google Sheets. Imports are idempotent — re-uploading the same file never creates duplicates.</p>
      {error && <ErrorBox>{error}</ErrorBox>}

      <div className="panel">
        <div className="filters">
          <select value={kind} onChange={(e) => setKind(e.target.value as any)}>
            <option value="submissions">Question submissions (Q1..Q10)</option>
            <option value="students">Student master data</option>
          </select>
          <input type="file" accept=".csv,.xlsx,.xls" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); setResult(null); }} />
          {kind === "submissions" && (
            <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <input type="checkbox" checked={createMissing} onChange={(e) => setCreateMissing(e.target.checked)} />
              Create students that don't exist yet
            </label>
          )}
          <button className="secondary" onClick={doPreview} disabled={!file || busy}>Preview</button>
          <button onClick={doImport} disabled={!file || busy}>{busy ? "Working…" : "Import"}</button>
        </div>
      </div>

      {preview && (
        <div className="panel">
          <h3>Preview</h3>
          {preview.duplicate_file && <ErrorBox>This exact file has already been imported. Importing again will only add rows that are new.</ErrorBox>}
          <p>Detected email column: <strong>{preview.summary.email_column || "none"}</strong>{" "}
            &middot; Question columns: {(preview.summary.detected_question_columns || []).map((n: number) => `Q${n}`).join(", ") || "none"}
            {" "}&middot; Rows: {preview.summary.rows_total}</p>
          <PreviewTable rows={preview.summary.preview || []} headers={preview.summary.headers || []} />
        </div>
      )}

      {result && (
        <div className="panel">
          <SuccessBox>Import complete.</SuccessBox>
          <h3>Import Summary</h3>
          <ul>
            {Object.entries(result.summary).filter(([k]) => !["headers", "preview", "warnings"].includes(k)).map(([k, v]) => (
              <li key={k}>{k.replace(/_/g, " ")}: <strong>{String(v)}</strong></li>
            ))}
          </ul>
          {(result.summary.warnings || []).length > 0 && (
            <ErrorBox>{(result.summary.warnings as string[]).join(" ")}</ErrorBox>
          )}
          {result.unmatched.length > 0 && (
            <>
              <h3>Unmatched / Review ({result.unmatched.length})</h3>
              <table>
                <thead><tr><th>Row</th><th>Reason</th><th>Data</th></tr></thead>
                <tbody>
                  {result.unmatched.map((u, i) => (
                    <tr key={i}><td>{u.row}</td><td>{u.reason}</td><td className="muted">{JSON.stringify(u.data)}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function PreviewTable({ rows, headers }: { rows: Record<string, any>[]; headers: string[] }) {
  if (rows.length === 0) return <p className="muted">No rows.</p>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table>
        <thead><tr>{headers.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{headers.map((h) => <td key={h} className="muted">{String(r[h] ?? "").slice(0, 60)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
