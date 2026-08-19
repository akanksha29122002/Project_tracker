import type {
  DashboardSummary,
  Evaluation,
  ImportSummary,
  StudentAssessment,
  StudentListItem,
} from "./types";

// In dev this is "" so requests are relative and the Vite proxy forwards /api
// to the backend. In production (Vercel) set VITE_API_BASE_URL to the Render
// backend URL, e.g. https://project-tracker-api.onrender.com
export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

const u = (path: string) => `${API_BASE}${path}`;

async function req<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(u(path), options);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<any>("/api/health"),
  dashboard: () => req<DashboardSummary>("/api/dashboard/summary"),

  students: (params: Record<string, string> = {}) => {
    const q = new URLSearchParams(params).toString();
    return req<StudentListItem[]>(`/api/students${q ? `?${q}` : ""}`);
  },
  studentAssessment: (id: number) => req<StudentAssessment>(`/api/students/${id}/assessment`),
  createStudent: (payload: Record<string, unknown>) =>
    req(`/api/students`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  questions: (track = "Track A") => req<any>(`/api/questions?track=${encodeURIComponent(track)}`),

  analyzeProject: (projectId: number, force = false) =>
    req(`/api/projects/${projectId}/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force }),
    }),

  evaluateAnswer: (answerId: number, force = false) =>
    req<Evaluation>(`/api/answers/${answerId}/evaluate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force }),
    }),

  batchEvaluate: (studentId?: number, force = false) =>
    req<any>(`/api/evaluations/batch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ student_id: studentId ?? null, force }),
    }),

  override: (evaluationId: number, score: number, reason: string, by?: string) =>
    req<Evaluation>(`/api/evaluations/${evaluationId}/override`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ score, reason, overridden_by: by ?? null }),
    }),

  previewImport: (file: File, kind: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("kind", kind);
    return req<ImportSummary>(`/api/import/preview`, { method: "POST", body: fd });
  },
  importSubmissions: (file: File, createMissing: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("create_missing_students", String(createMissing));
    return req<ImportSummary>(`/api/import/submissions`, { method: "POST", body: fd });
  },
  importStudents: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<ImportSummary>(`/api/import/students`, { method: "POST", body: fd });
  },
  importAuto: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<ImportSummary>(`/api/import/auto`, { method: "POST", body: fd });
  },
  exportUrl: u("/api/export/results.csv"),
  exportDetailedUrl: u("/api/export/detailed.csv"),
};
