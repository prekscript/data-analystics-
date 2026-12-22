export interface ColumnSchema {
  name: string;
  type: string;
  nullable: boolean;
}

export interface TableSchema {
  table_name: string;
  row_count: number;
  columns: ColumnSchema[];
  preview: Record<string, unknown>[];
}

export interface UnstructuredDoc {
  doc_name: string;
  chunk_count: number;
  sections: string[];
  chunk_ids: string[];
}

export interface GuardrailLimits {
  max_sql_retries: number;
  max_rag_retries: number;
  max_critic_retries: number;
  quality_threshold: number;
  max_upload_mb: number;
  max_sql_limit: number;
  python_timeout_seconds: number;
  allowed_structured_extensions: string[];
  allowed_unstructured_extensions: string[];
  allowed_python_modules: string[];
}

export interface DatasetsResponse {
  structured_tables: TableSchema[];
  unstructured_docs: UnstructuredDoc[];
  guardrails: GuardrailLimits;
  engine_mode: string;
}

export interface GuardrailEvent {
  stage: string;
  rule: string;
  status: 'passed' | 'blocked' | 'sanitized' | 'warning';
  detail: string;
}

export interface TraceEvent {
  node: string;
  status: string;
  message: string;
  duration_ms: number;
  meta?: Record<string, unknown>;
}

export interface RagasScores {
  faithfulness?: number;
  answer_relevancy?: number;
  context_precision?: number;
  overall?: number;
}

export interface ChartSeries {
  key: string;
  label: string;
  color: string;
}

export interface ChartConfig {
  id: string;
  type: 'line' | 'bar' | 'scatter' | 'bar_line';
  title: string;
  subtitle?: string;
  xKey: string;
  yKey?: string;
  lineKey?: string;
  series?: ChartSeries[];
  data: Record<string, unknown>[];
}

export interface RagChunk {
  chunk_id: string;
  text: string;
  doc_name: string;
  section: string;
  similarity: number;
}

export interface CriticResult {
  approved?: boolean;
  critique_notes?: string[];
}

export interface ConfidenceBadge {
  sql_validation?: string;
  sql_score?: number | null;
  rag_status?: string;
  ragas_score?: number | null;
  sandbox_status?: string;
  fallback_triggered?: boolean;
  pii_redacted_count?: number;
  retries?: { sql: string; rag: string; critic: string };
}

export interface PiiRedaction {
  type: string;
  count: number;
}

export interface AnalysisResult {
  query: string;
  route: string;
  engine_mode: string;
  final_report: string;
  chart_config: ChartConfig[];
  sql_query: string;
  validated_sql: string;
  sql_limit_enforced: boolean;
  sql_result_preview: Record<string, unknown>[];
  sql_row_count: number;
  structured_output: Record<string, unknown>;
  structured_score: number | null;
  sql_status: string;
  python_code: string;
  python_stdout: string;
  python_duration_ms: number;
  retrieved_chunks: RagChunk[];
  unstructured_output: string;
  ragas_scores: RagasScores;
  rag_status: string;
  low_context_confidence: boolean;
  critic_result: CriticResult;
  confidence_badge: ConfidenceBadge;
  guardrail_flags: GuardrailEvent[];
  warnings: string[];
  pii_redactions: PiiRedaction[];
  retries: { sql: number; rag: number; critic: number };
  trace_events: TraceEvent[];
  prompt_contracts: Record<string, string>;
}

export interface BlockedPayload {
  rule: string;
  reason: string;
  guardrail_flags: GuardrailEvent[];
  trace_events: TraceEvent[];
}

export interface NodeCompleteEvent {
  node: string;
  status: string;
  message: string;
  duration_ms: number;
  meta: Record<string, unknown>;
  retries: { sql: number; rag: number; critic: number };
  sql_status: string;
  rag_status: string;
  structured_score: number | null;
  ragas_scores: RagasScores | null;
  guardrail_flags: GuardrailEvent[];
}
