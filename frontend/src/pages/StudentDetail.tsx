import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api";
import type { QuestionAssessment, StudentAssessment } from "../types";
import { Consistency, ErrorBox, Spinner, StatusBadge, SuccessBox, TrackBadge } from "../components";

export default function StudentDetail() {
  const { id } = useParams();
  const sid = Number(id);
  const [data, setData] = useState<StudentAssessment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(() => {
    api.studentAssessment(sid).then(setData).catch((e) => setError(e.message));
  }, [sid]);
  useEffect(load, [load]);

  const withBusy = async (key: string, fn: () => Promise<void>) => {
    setBusy(key); setError(null); setNotice(null);
    try { await fn(); } catch (e: any) { setError(e.message); } finally { setBusy(null); }
  };

  const analyze = () =>
    withBusy("analyze", async () => {
      if (!data?.project) return;
      await api.analyzeProject(data.project.id, true);
      setNotice("Project analysis complete.");
      load();
    });

  const evalAll = () =>
    withBusy("evalall", async () => {
      const r = await api.batchEvaluate(sid);
      setNotice(`Evaluated ${r.succeeded}/${r.total} answers (${r.failed} failed).`);
      load();
    });

  const evalOne = (answerId: number) =>
    withBusy(`ans-${answerId}`, async () => {
      await api.evaluateAnswer(answerId, true);
      load();
    });

  if (error && !data) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Spinner />;

  const { student, project, result, questions, submissions } = data;

  return (
    <div>
      <h2 className="page-title">{student.name || student.email}</h2>
      <p className="page-sub">{student.email}</p>
      {error && <ErrorBox>{error}</ErrorBox>}
      {notice && <SuccessBox>{notice}</SuccessBox>}

      <div className="toolbar">
        <button onClick={evalAll} disabled={!!busy}>{busy === "evalall" ? "Evaluating…" : "Evaluate all answers"}</button>
        <button className="secondary" onClick={analyze} disabled={!!busy || !project?.repository_url}>
          {busy === "analyze" ? "Analyzing…" : "Analyze project repository"}
        </button>
      </div>

      <div className="row">
        <div className="col panel">
          <h3>Student Information</h3>
          <KV k="University" v={student.university} />
          <KV k="Mentor" v={student.mentor_email} />
          <KV k="Track" v={student.track} />
          <KV k="Deadline" v={student.deadline} />
          <KV k="Project" v={student.project_name} />
        </div>
        <div className="col panel">
          <h3>Assessment Result</h3>
          <KV k="Status" v={<StatusBadge status={result?.evaluation_status ?? null} />} />
          <KV k="Track" v={<TrackBadge track={result?.final_track ?? null} />} />
          <KV k="Total Score" v={result?.total_score != null ? `${result.total_score}/${result.max_score}` : "—"} />
          <KV k="Evaluated" v={`${result?.questions_evaluated ?? 0}/10`} />
          <KV
            k="Mandatory"
            v={
              result?.mandatory_questions_passed == null
                ? `pending: ${(result?.mandatory_pending || []).join(", ") || "—"}`
                : result.mandatory_questions_passed ? "All passed" : "Failed"
            }
          />
        </div>
      </div>

      <div className="panel">
        <h3>Project Context {project && <span className="muted">({project.analysis_status})</span>}</h3>
        {project?.analysis_error && <div className="muted">Note: {project.analysis_error}</div>}
        <KV k="Repository" v={project?.repository_url ? <a href={project.repository_url} target="_blank" rel="noreferrer">{project.repository_url}</a> : "—"} />
        <KV k="Analyzed commit" v={project?.analyzed_commit_sha} />
        <KV k="Tech stack" v={
          project?.technology_stack?.length
            ? <div className="pill-row">{project.technology_stack.map((t) => <span className="tag" key={String(t)}>{String(t)}</span>)}</div>
            : "—"
        } />
        <KV k="Summary" v={project?.architecture_summary} />
      </div>

      <div className="panel">
        <h3>Assessment Progress</h3>
        <div className="progress-grid">
          {questions.map((q) => <QDot key={q.question_number} q={q} onClick={() => setOpen(open === q.question_number ? null : q.question_number)} />)}
        </div>

        {questions.map((q) => (
          <QuestionCard
            key={q.question_number}
            q={q}
            open={open === q.question_number}
            toggle={() => setOpen(open === q.question_number ? null : q.question_number)}
            onEvaluate={q.answer ? () => evalOne(q.answer!.id) : undefined}
            busy={busy === `ans-${q.answer?.id}`}
            onOverridden={load}
          />
        ))}
      </div>

      <div className="panel">
        <h3>Submission History</h3>
        <table>
          <thead><tr><th>#</th><th>Source</th><th>Submitted</th><th>Questions</th><th>Status</th></tr></thead>
          <tbody>
            {submissions.map((s) => (
              <tr key={s.id}>
                <td>{s.id}</td><td>{s.source}</td><td>{s.submitted_at || "—"}</td>
                <td>{s.question_numbers.map((n) => `Q${n}`).join(", ")}</td><td>{s.status}</td>
              </tr>
            ))}
            {submissions.length === 0 && <tr><td colSpan={5} className="muted">No submissions yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function KV({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="kv"><div className="k">{k}</div><div>{v || "—"}</div></div>;
}

function QDot({ q, onClick }: { q: QuestionAssessment; onClick: () => void }) {
  const score = q.evaluation?.final_score;
  let cls = "pending";
  if (q.status === "EVALUATED") cls = "done";
  else if (q.status === "NEEDS_REVIEW") cls = "review";
  else if (q.status === "ERROR") cls = "err";
  return (
    <div className={`q-dot ${cls}`} onClick={onClick} title={q.title} style={{ cursor: "pointer" }}>
      Q{q.question_number}{score != null ? <span style={{ fontSize: 9 }}>&nbsp;{score}</span> : ""}
    </div>
  );
}

function QuestionCard({
  q, open, toggle, onEvaluate, busy, onOverridden,
}: {
  q: QuestionAssessment; open: boolean; toggle: () => void;
  onEvaluate?: () => void; busy: boolean; onOverridden: () => void;
}) {
  const ev = q.evaluation;
  return (
    <div className="q-item">
      <div className="q-head" onClick={toggle}>
        <div>
          <span className="q-title">Q{q.question_number}. {q.title}</span>
          {q.mandatory && <span className="badge gray" style={{ marginLeft: 8 }}>mandatory ≥{q.mandatory_min}</span>}
        </div>
        <div>
          {ev?.final_score != null && <span className="score-pill">{ev.final_score}/5</span>}
          <span style={{ marginLeft: 10 }}><StatusBadge status={q.status} /></span>
        </div>
      </div>
      {open && (
        <div className="q-body">
          <p className="muted">{q.prompt}</p>
          {q.answer ? (
            <>
              <strong>Transcript</strong>
              <div className="transcript">{q.answer.transcript}</div>
            </>
          ) : (
            <p className="muted">Not submitted.</p>
          )}

          {q.answer && (
            <div className="toolbar">
              <button onClick={onEvaluate} disabled={busy}>{busy ? "Evaluating…" : ev ? "Re-evaluate" : "Evaluate"}</button>
            </div>
          )}

          {ev?.error && <ErrorBox>Evaluation error: {ev.error}</ErrorBox>}

          {ev && !ev.error && (
            <>
              <div className="row">
                <div className="col">
                  <strong>Rubric breakdown</strong>
                  {(ev.rubric_results || []).map((r, i) => (
                    <div className="rubric-line" key={i}>
                      <span className={`mark ${r.met ? "met" : "unmet"}`}>{r.met ? "✓" : "✗"}</span>
                      <span>{r.criterion}{r.evidence && <div className="muted">“{r.evidence}”</div>}</span>
                    </div>
                  ))}
                </div>
                <div className="col">
                  <strong>Project consistency</strong>{" "}
                  <Consistency status={ev.project_consistency?.status} />
                  <p className="muted">{ev.project_consistency?.details}</p>
                  {ev.missing_points && ev.missing_points.length > 0 && (
                    <>
                      <strong>Missing points</strong>
                      <ul>{ev.missing_points.map((m, i) => <li key={i}>{m}</li>)}</ul>
                    </>
                  )}
                  {ev.review_flags && ev.review_flags.length > 0 && (
                    <>
                      <strong>Review flags</strong>
                      <ul>{ev.review_flags.map((m, i) => <li key={i}>{m}</li>)}</ul>
                    </>
                  )}
                </div>
              </div>
              <p><strong>AI reasoning:</strong> {ev.reasoning}</p>
              <p className="muted">
                AI score: {ev.ai_score ?? "—"} &middot; Confidence: {ev.confidence != null ? ev.confidence.toFixed(2) : "—"}
                {ev.is_overridden && ` · Overridden to ${ev.override_score} (${ev.override_reason})`}
              </p>
              <OverrideForm evaluationId={ev.id} current={ev.final_score} onDone={onOverridden} />
            </>
          )}
        </div>
      )}
    </div>
  );
}

function OverrideForm({ evaluationId, current, onDone }: { evaluationId: number; current: number | null; onDone: () => void }) {
  const [score, setScore] = useState<number>(current ?? 3);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async () => {
    if (!reason.trim()) { setErr("A reason is required to override."); return; }
    setBusy(true); setErr(null);
    try {
      await api.override(evaluationId, score, reason);
      setReason("");
      onDone();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="panel" style={{ background: "#f8fafc" }}>
      <strong>Manual override</strong>
      {err && <ErrorBox>{err}</ErrorBox>}
      <div className="toolbar" style={{ marginTop: 8 }}>
        <select value={score} onChange={(e) => setScore(Number(e.target.value))}>
          {[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <input style={{ flex: 1, minWidth: 240 }} placeholder="Reason for override" value={reason} onChange={(e) => setReason(e.target.value)} />
        <button onClick={submit} disabled={busy}>{busy ? "Saving…" : "Override score"}</button>
      </div>
    </div>
  );
}
