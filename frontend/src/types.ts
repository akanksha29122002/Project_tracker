export interface DashboardSummary {
  total_students: number;
  completed: number;
  incomplete: number;
  a1: number;
  a2: number;
  needs_review: number;
  pending_evaluations: number;
  not_started: number;
}

export interface StudentListItem {
  id: number;
  email: string;
  name: string | null;
  university: string | null;
  mentor_email: string | null;
  track: string | null;
  deadline: string | null;
  project_name: string | null;
  repository_url: string | null;
  questions_completed: number;
  total_questions: number;
  total_score: number | null;
  max_score: number;
  final_track: string | null;
  evaluation_status: string | null;
  last_submission: string | null;
}

export interface RubricResult {
  criterion: string;
  key: string;
  met: boolean;
  evidence: string;
}

export interface Evaluation {
  id: number;
  question_number: number;
  ai_score: number | null;
  final_score: number | null;
  band: string | null;
  rubric_results: RubricResult[] | null;
  evidence: Record<string, string> | null;
  missing_points: string[] | null;
  reasoning: string | null;
  project_consistency: { status: string; details: string } | null;
  review_flags: string[] | null;
  confidence: number | null;
  is_overridden: boolean;
  override_score: number | null;
  override_reason: string | null;
  override_by: string | null;
  error: string | null;
  evaluated_at: string | null;
}

export interface AnswerOut {
  id: number;
  question_number: number;
  transcript: string;
  evaluation_status: string;
  is_latest: boolean;
}

export interface QuestionAssessment {
  question_number: number;
  title: string;
  prompt: string;
  mandatory: boolean;
  mandatory_min: number | null;
  status: string;
  answer: AnswerOut | null;
  evaluation: Evaluation | null;
}

export interface ProjectOut {
  id: number;
  name: string | null;
  repository_url: string | null;
  drive_url: string | null;
  technology_stack: string[] | null;
  architecture_summary: string | null;
  analysis_status: string;
  analysis_error: string | null;
  analyzed_commit_sha: string | null;
  last_analyzed_at: string | null;
  project_context: Record<string, unknown> | null;
}

export interface AssessmentResult {
  total_score: number | null;
  max_score: number;
  questions_evaluated: number;
  questions_submitted: number;
  mandatory_questions_passed: boolean | null;
  mandatory_pending: number[] | null;
  final_track: string | null;
  evaluation_status: string;
  per_question: Record<string, unknown> | null;
}

export interface SubmissionOut {
  id: number;
  source: string;
  submitted_at: string | null;
  status: string;
  created_at: string | null;
  question_numbers: number[];
}

export interface StudentAssessment {
  student: StudentListItem;
  project: ProjectOut | null;
  result: AssessmentResult | null;
  questions: QuestionAssessment[];
  submissions: SubmissionOut[];
}

export interface ImportSummary {
  batch_id: number | null;
  kind: string;
  summary: Record<string, any>;
  unmatched: Record<string, any>[];
  column_map: Record<string, any>;
  duplicate_file?: boolean;
}
