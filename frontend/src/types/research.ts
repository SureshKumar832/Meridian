export type ResearchDepth = 'quick' | 'standard' | 'deep';

export type SessionStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export type VerificationStatus =
  | 'verified'
  | 'partially_verified'
  | 'unverified'
  | 'contradicted'
  | 'pending';

export interface ResearchPlan {
  research_goal: string;
  scope_summary?: string;
  subtopics: string[];
  research_questions: string[];
  completion_criteria: string[];
}

export interface ResearchFinding {
  finding_id: string;
  question: string;
  claim: string;
  claim_type: 'fact' | 'estimate' | 'opinion' | 'prediction';
  source_ids: string[];
  confidence: number;
  evidence_note?: string;
  published_date?: string | null;
  verification_status: VerificationStatus;
}

export interface ContradictionItem {
  topic: string;
  description: string;
  source_ids: string[];
  severity: 'low' | 'medium' | 'high';
}

export interface AgentEvent {
  id: number;
  session_id?: string;
  agent: string;
  event_type: string;
  message: string;
  progress_percent?: number;
  metadata?: Record<string, unknown> | null;
  created_at: string;
}

export interface ResearchIteration {
  iteration_number: number;
  questions_targeted: string[];
  queries_executed: string[];
  sources_collected: number;
  findings_added: number;
  supervisor_decision?: string | null;
  decision_rationale?: string | null;
  missing_dimensions: string[];
  started_at: string;
  completed_at?: string | null;
}

export interface SourceItem {
  id: number;
  source_code: string;
  title: string;
  url: string;
  domain: string;
  source_tier: 'primary' | 'secondary' | 'unknown' | string;
  published_date?: string | null;
  retrieved_at: string;
  snippet?: string | null;
  summary?: string | null;
  relevant_findings: string[];
  relevance_score: number;
  verification_status: VerificationStatus;
  verification_notes?: string | null;
  is_outdated_or_undated: boolean;
}

export interface ReportSection {
  id: string;
  heading: string;
  markdown: string;
  source_ids: string[];
}

export interface ReportData {
  research_id: string;
  title: string;
  executive_summary: string;
  sections: ReportSection[];
  markdown_content: string;
  references: Array<{
    source_code: string;
    title: string;
    url: string;
    domain: string;
    source_tier: string;
    published_date?: string | null;
    verification_status: string;
    relevance_score: number;
  }>;
  word_count: number;
  created_at: string;
}

export interface ResearchSessionSummary {
  research_id: string;
  query: string;
  scope?: string | null;
  depth: ResearchDepth | string;
  status: SessionStatus;
  progress_percent: number;
  sources_count: number;
  iteration_count: number;
  max_iterations: number;
  word_count: number;
  model_used?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface ResearchSessionDetail {
  research_id: string;
  query: string;
  scope?: string | null;
  depth: ResearchDepth | string;
  status: SessionStatus;
  current_agent?: string | null;
  current_step_message?: string | null;
  progress_percent: number;
  research_plan?: ResearchPlan | null;
  completed_questions: string[];
  pending_questions: string[];
  findings: ResearchFinding[];
  verified_claims: ResearchFinding[];
  contradictions: ContradictionItem[];
  iteration_count: number;
  max_iterations: number;
  search_request_count: number;
  llm_call_count: number;
  prompt_tokens_used: number;
  completion_tokens_used: number;
  estimated_cost_usd: number;
  model_used?: string | null;
  error_message?: string | null;
  sources_count: number;
  iterations: ResearchIteration[];
  has_report: boolean;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
}

export interface ResearchProgressResponse {
  research_id: string;
  status: SessionStatus;
  progress_percent: number;
  current_agent?: string | null;
  events: AgentEvent[];
  iterations: ResearchIteration[];
}

export interface DashboardStats {
  total_sessions: number;
  completed_sessions: number;
  running_sessions: number;
  total_sources_collected: number;
  total_tokens_used: number;
  avg_sources_per_report: number;
  llm_configured: boolean;
  search_configured: boolean;
  configured_model: string;
  search_provider: string;
  database_backend: 'sqlite' | 'postgresql';
  max_context_tokens: number;
  max_output_tokens: number;
}
