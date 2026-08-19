import { useEffect, useState } from "react";
import { api } from "../api";
import type { DashboardSummary } from "../types";
import { ErrorBox, Spinner } from "../components";
import UploadSheetButton from "../UploadSheetButton";

const CARDS: { key: keyof DashboardSummary; label: string }[] = [
  { key: "total_students", label: "Total Students" },
  { key: "completed", label: "Completed" },
  { key: "incomplete", label: "Incomplete" },
  { key: "a1", label: "A1" },
  { key: "a2", label: "A2" },
  { key: "needs_review", label: "Needs Review" },
  { key: "pending_evaluations", label: "Pending Evals" },
  { key: "not_started", label: "Not Started" },
];

export default function Dashboard() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [health, setHealth] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = () => api.dashboard().then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    loadSummary();
    api.health().then(setHealth).catch(() => {});
  }, []);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
        <div>
          <h2 className="page-title">Dashboard</h2>
          <p className="page-sub">Overview of all student assessments.</p>
        </div>
        <UploadSheetButton onDone={loadSummary} />
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}
      {health && (!health.database_connected || !health.gemini_configured) && (
        <ErrorBox>
          {!health.database_connected && "Database not connected — set DATABASE_URL in .env. "}
          {!health.gemini_configured && "Gemini not configured — set GEMINI_API_KEY to enable AI evaluation."}
        </ErrorBox>
      )}
      {!data ? (
        <Spinner />
      ) : (
        <div className="cards">
          {CARDS.map((c) => (
            <div className="card" key={c.key}>
              <div className="num">{data[c.key]}</div>
              <div className="label">{c.label}</div>
            </div>
          ))}
        </div>
      )}
      <div className="panel">
        <h3>Progress</h3>
        {data && (
          <p>
            {data.completed} completed &middot; {data.incomplete} incomplete &middot;{" "}
            {data.pending_evaluations} pending evaluations across {data.total_students} students.
          </p>
        )}
      </div>
    </div>
  );
}
