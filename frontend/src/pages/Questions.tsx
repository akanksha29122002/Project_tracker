import { useEffect, useState } from "react";
import { api } from "../api";
import { Spinner } from "../components";

export default function Questions() {
  const [data, setData] = useState<any>(null);
  useEffect(() => { api.questions().then(setData); }, []);
  if (!data) return <Spinner />;

  return (
    <div>
      <h2 className="page-title">Questions &amp; Rubric</h2>
      <p className="page-sub">
        {data.track} · {data.questions.length} questions · pass threshold {data.pass_threshold}/{data.max_total} ·
        mandatory: {data.mandatory_questions.map((n: number) => `Q${n}`).join(", ")}
      </p>

      <div className="panel">
        <h3>Scoring bands</h3>
        {Object.entries(data.scoring_bands).map(([k, v]) => (
          <div className="kv" key={k}><div className="k">Score {k}</div><div>{String(v)}</div></div>
        ))}
        <p className="muted" style={{ marginTop: 10 }}>If uncertain between two adjacent scores, the lower score is chosen.</p>
      </div>

      {data.questions.map((q: any) => (
        <div className="panel" key={q.number}>
          <h3>Q{q.number}. {q.title} {q.mandatory && <span className="badge gray">mandatory ≥{q.mandatory_min}</span>}</h3>
          <p>{q.prompt}</p>
          <strong>Rubric ({q.max_score} marks)</strong>
          <ol>{q.rubric.map((r: any) => <li key={r.key}>{r.text}</li>)}</ol>
        </div>
      ))}
    </div>
  );
}
