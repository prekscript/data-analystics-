from __future__ import annotations

from typing import Any, Literal, TypedDict


RouteType = Literal["structured", "unstructured", "hybrid"]
BranchStatus = Literal["pending", "running", "verified", "degraded", "low_confidence", "blocked", "skipped"]


class GuardrailEvent(TypedDict, total=False):
    stage: str
    rule: str
    status: Literal["passed", "blocked", "sanitized", "warning"]
    detail: str


class TraceEvent(TypedDict, total=False):
    node: str
    status: str
    message: str
    duration_ms: float
    meta: dict[str, Any]


class AnalystState(TypedDict, total=False):
    # Input & control
    user_query: str
    sanitized_query: str
    allow_pii: bool
    route: RouteType
    engine_mode: str

    # Data context
    db_schema: dict[str, Any]
    available_docs: list[dict[str, Any]]

    # Guardrail flags & blocking
    blocked: bool
    blocked_reason: str
    blocked_rule: str
    guardrail_flags: list[GuardrailEvent]
    warnings: list[str]
    pii_redactions: list[dict[str, Any]]

    # Retry counters (strictly bounded)
    sql_retries: int
    rag_retries: int
    critic_retries: int

    # Structured branch (DuckDB + Python ML/Stats)
    sql_query: str
    validated_sql: str
    sql_limit_enforced: bool
    python_code: str
    sql_result_preview: list[dict[str, Any]]
    sql_row_count: int
    structured_output: dict[str, Any]
    chart_config: list[dict[str, Any]]
    structured_score: float
    sql_error_feedback: str
    sql_status: BranchStatus
    python_stdout: str
    python_duration_ms: float

    # Unstructured branch (ChromaDB + RAG + RAGAS)
    rag_query: str
    retrieved_chunks: list[dict[str, Any]]
    unstructured_output: str
    ragas_scores: dict[str, float]
    rag_feedback: str
    rag_status: BranchStatus
    low_context_confidence: bool

    # Synthesis & audit
    draft_report: str
    critic_result: dict[str, Any]
    final_report: str
    confidence_badge: dict[str, Any]

    # Observability
    trace_events: list[TraceEvent]
    prompt_contracts: dict[str, str]
