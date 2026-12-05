export type ReviewValue = string | number | null;
export type ReviewAnswers = Record<string, ReviewValue>;
export type ReviewScores = Record<string, number | null>;
export type ReviewQuestion = {
  code: string; prompt: string; required: boolean; scored: boolean; weight: number;
  kind?: 'text' | 'number' | 'choice'; options?: string[]; allow_na?: boolean;
  section?: string; minimum?: number; maximum?: number;
};
export type ScoringPolicy = {
  mode: 'admin' | 'manager_average'; min: number; max: number;
  missing: 'exclude' | 'zero' | 'require'; bands: { label: string; min: number }[];
  manager_weights?: Record<string, number>;
};
export const defaultScoring: ScoringPolicy = { mode: 'admin', min: 0, max: 5, missing: 'exclude', bands: [] };
export type ReviewDefinition = { questions: ReviewQuestion[]; scoring?: ScoringPolicy };
export type TemplateApplicability = { department_ids?: string[]; designation_ids?: string[] };
export type ReviewTemplate = { id: string; name: string; revision: number; definition: ReviewDefinition; applicability?: TemplateApplicability };
export type ReviewSummary = {
  id: string; cycle_id: string; name: string; kind: string; employee_id: string; employee_name?: string;
  state: string; stage: string; overdue: boolean; missing_reviewer?: boolean; version: number; period_start: string; period_end: string;
  deadline: string; self_deadline: string; feedback_deadline: string; formal_deadline: string;
  is_review_admin?: boolean; publication_id?: string | null;
};
export type ReviewEvidence = {
  id: string; revision: number; source_kind?: string; source_id?: string; project_id?: string; occurred_at?: string; summary?: string;
};
export type ReviewGoalSnapshot = {
  id: string; version: number; objective: string; target: { description?: string }; due_date?: string;
  state: 'active' | 'completed' | 'cancelled'; progress: number;
};
export type ReviewPublication = {
  answers: ReviewAnswers; rationale: string; formal_submission_id: string; evidence?: ReviewEvidence[]; goals?: ReviewGoalSnapshot[];
};
export type PublicationScores = {
  weighted_score: number | null; questions: ReviewScores; rating_band?: string | null; scoring?: ScoringPolicy;
};
export type ReviewSubmission = {
  id: string; kind: string; state: string; project_id: string | null; project_name?: string; assignee_id: string | null;
  assignee_name?: string; revision: number; submitted_at: string | null; deadline?: string; rationale?: string | null; version: number;
  answers: ReviewAnswers | ReviewPublication; scores: ReviewScores | PublicationScores; evidence?: Record<string, ReviewEvidence[]>;
};
export type NativeReview = ReviewSummary & {
  is_review_admin?: boolean; self_waived_reason?: string; feedback_waived_reason?: string; definition: ReviewDefinition; submissions: ReviewSubmission[];
  can_publish: boolean; missing_reviewer: boolean; self_status: string; feedback_pending: number;
  feedback_total: number; feedback_waived: boolean; acknowledged_publication_ids: string[];
};
export type StoredReviewFile = { id: string; filename: string };

export function responseText(value: ReviewValue | undefined) {
  return value === null ? 'Not applicable' : value;
}

export type TeamReview = Pick<ReviewSummary, 'id' | 'cycle_id' | 'name' | 'kind' | 'employee_id' | 'period_start' | 'period_end' | 'stage' | 'overdue' | 'self_deadline' | 'feedback_deadline' | 'formal_deadline'> & {
  employee_name: string; self_status: string; feedback_pending: number; feedback_total: number; missing_reviewer: boolean;
  my_feedback_pending: number; my_feedback_total: number;
};
export type GoalHistory = { version: number; progress?: number; state?: string; note?: string; recorded_at?: string };
export type EmployeeGoal = ReviewGoalSnapshot & {
  employee_id: string; employee_name: string; cycle_id?: string | null; cycle_name?: string | null;
  created_by_name?: string | null; history: GoalHistory[];
};
export type GoalOwner = { user_id: string; name: string; cycles: { cycle_id: string; name: string; period_start: string; period_end: string }[] };
export type ReviewSuggestion = {
  id: string; text: string; score: number | null; insufficient_evidence: boolean; source: 'bedrock' | 'rules';
  model: string; generated_at: string; evidence: ReviewEvidence[];
};
