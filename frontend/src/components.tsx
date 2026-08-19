import type { ReactNode } from "react";

export function StatusBadge({ status }: { status: string | null }) {
  if (!status) return <span className="badge gray">—</span>;
  const cls = status.toLowerCase();
  const known = ["a1", "a2", "incomplete", "needs_review", "evaluated"];
  return <span className={`badge ${known.includes(cls) ? cls : "gray"}`}>{status}</span>;
}

export function TrackBadge({ track }: { track: string | null }) {
  if (!track) return <span className="badge gray">—</span>;
  return <span className={`badge ${track.toLowerCase()}`}>{track}</span>;
}

export function Consistency({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  return <span className={`consistency ${status}`}>{status.replace(/_/g, " ")}</span>;
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="error-box">{children}</div>;
}

export function SuccessBox({ children }: { children: ReactNode }) {
  return <div className="success-box">{children}</div>;
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return <div className="spinner">{label}</div>;
}
