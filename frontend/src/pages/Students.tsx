import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { StudentListItem } from "../types";
import { ErrorBox, Spinner, StatusBadge, TrackBadge } from "../components";
import UploadSheetButton from "../UploadSheetButton";

export default function Students() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [university, setUniversity] = useState("");
  const [mentor, setMentor] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => {
    setStudents(null);
    api.students().then(setStudents).catch((e) => setError(e.message));
  };
  useEffect(load, []);

  const universities = useMemo(
    () => Array.from(new Set((students || []).map((s) => s.university).filter(Boolean))) as string[],
    [students]
  );
  const mentors = useMemo(
    () => Array.from(new Set((students || []).map((s) => s.mentor_email).filter(Boolean))) as string[],
    [students]
  );

  const filtered = (students || []).filter((s) => {
    if (university && s.university !== university) return false;
    if (mentor && s.mentor_email !== mentor) return false;
    if (status && s.evaluation_status !== status) return false;
    if (search) {
      const hay = `${s.name || ""} ${s.email} ${s.project_name || ""}`.toLowerCase();
      if (!hay.includes(search.toLowerCase())) return false;
    }
    return true;
  });

  const runBatch = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.batchEvaluate();
      load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h2 className="page-title">Students</h2>
      <p className="page-sub">{filtered.length} of {students?.length ?? 0} students shown.</p>
      {error && <ErrorBox>{error}</ErrorBox>}

      <div className="toolbar">
        <UploadSheetButton onDone={load} />
        <button onClick={runBatch} disabled={busy}>
          {busy ? "Evaluating…" : "Evaluate all pending answers"}
        </button>
        <a href={api.exportUrl} target="_blank" rel="noreferrer">
          <button className="secondary">Export summary CSV</button>
        </a>
        <a href={api.exportDetailedUrl} target="_blank" rel="noreferrer">
          <button className="secondary">Export detailed sheet</button>
        </a>
        <Link to="/import"><button className="secondary">Advanced import (preview)</button></Link>
      </div>

      <div className="filters">
        <input placeholder="Search name / email / project" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select value={university} onChange={(e) => setUniversity(e.target.value)}>
          <option value="">All universities</option>
          {universities.map((u) => <option key={u} value={u}>{u}</option>)}
        </select>
        <select value={mentor} onChange={(e) => setMentor(e.target.value)}>
          <option value="">All mentors</option>
          {mentors.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {["IMPORTED", "INCOMPLETE", "EVALUATED", "NEEDS_REVIEW", "ERROR"].map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>

      {!students ? (
        <Spinner />
      ) : (
        <table>
          <thead>
            <tr>
              <th>Name</th><th>University</th><th>Project</th><th>Mentor</th>
              <th>Questions</th><th>Score</th><th>Status</th><th>Track</th><th>Last Submission</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((s) => (
              <tr key={s.id}>
                <td><Link to={`/students/${s.id}`}>{s.name || s.email}</Link><div className="muted">{s.email}</div></td>
                <td>{s.university || "—"}</td>
                <td>{s.project_name || "—"}</td>
                <td>{s.mentor_email || "—"}</td>
                <td>{s.questions_completed}/{s.total_questions}</td>
                <td>{s.total_score != null ? `${s.total_score}/${s.max_score}` : "—"}</td>
                <td><StatusBadge status={s.evaluation_status} /></td>
                <td><TrackBadge track={s.final_track} /></td>
                <td>{s.last_submission || "—"}</td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr><td colSpan={9} className="muted">No students match the current filters.</td></tr>
            )}
          </tbody>
        </table>
      )}
    </div>
  );
}
