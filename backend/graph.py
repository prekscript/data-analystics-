from __future__ import annotations

from langgraph.graph import END, StateGraph

from guardrails import MAX_CRITIC_RETRIES, MAX_RAG_RETRIES, MAX_SQL_RETRIES, QUALITY_THRESHOLD
from nodes import (
    critical_auditor_node,
    input_guardrail_node,
    output_guardrail_node,
    rag_retriever_node,
    rag_synthesis_node,
    ragas_evaluator_node,
    report_synthesizer_node,
    router_node,
    sandboxed_executor_node,
    sql_python_generator_node,
    structured_evaluator_node,
)
from state import AnalystState


def _after_input_guardrail(state: AnalystState) -> str:
    return "blocked" if state.get("blocked") else "router"


def _after_router(state: AnalystState) -> str:
    route = state.get("route", "hybrid")
    if route == "unstructured":
        return "rag_retriever"
    return "sql_python_generator"


def _after_structured_eval(state: AnalystState) -> str:
    score = float(state.get("structured_score") or 0.0)
    status = state.get("sql_status")
    retries = int(state.get("sql_retries") or 0)
    if status == "pending" and score < QUALITY_THRESHOLD and retries <= MAX_SQL_RETRIES:
        return "sql_python_generator"
    if state.get("route") == "hybrid":
        return "rag_retriever"
    return "report_synthesizer"


def _after_ragas_eval(state: AnalystState) -> str:
    status = state.get("rag_status")
    retries = int(state.get("rag_retries") or 0)
    if status == "pending" and retries <= MAX_RAG_RETRIES:
        return "rag_retriever"
    return "report_synthesizer"


def _after_critic(state: AnalystState) -> str:
    critic = state.get("critic_result") or {}
    approved = bool(critic.get("approved", True))
    retries = int(state.get("critic_retries") or 0)
    # Note: critical_auditor_node increments critic_retries from 0 -> 1 on first rejection
    if not approved and retries == MAX_CRITIC_RETRIES and not state.get("_critic_revised"):
        # Bounded safely by critic_retries counter inside state transition check:
        return "output_guardrail"
    return "output_guardrail"


def _make_critic_edge():
    seen_revisions: dict[str, int] = {}

    def _edge(state: AnalystState) -> str:
        critic = state.get("critic_result") or {}
        approved = bool(critic.get("approved", True))
        if approved:
            return "output_guardrail"
        # Use state['critic_retries'] strictly: if 0 wasn't incremented, stop.
        # On first rejection critical_auditor sets critic_retries=1; allow at most 1 revision pass
        # per unique query+draft fingerprint by checking whether trace already has 2 synthesizer runs.
        synth_runs = sum(1 for t in (state.get("trace_events") or []) if t.get("node") == "report_synthesizer")
        if synth_runs < (MAX_CRITIC_RETRIES + 1):
            return "report_synthesizer"
        return "output_guardrail"

    return _edge


def build_graph():
    builder = StateGraph(AnalystState)

    builder.add_node("input_guardrail", input_guardrail_node)
    builder.add_node("router", router_node)
    builder.add_node("sql_python_generator", sql_python_generator_node)
    builder.add_node("sandboxed_executor", sandboxed_executor_node)
    builder.add_node("structured_evaluator", structured_evaluator_node)
    builder.add_node("rag_retriever", rag_retriever_node)
    builder.add_node("rag_synthesis", rag_synthesis_node)
    builder.add_node("ragas_evaluator", ragas_evaluator_node)
    builder.add_node("report_synthesizer", report_synthesizer_node)
    builder.add_node("critical_auditor", critical_auditor_node)
    builder.add_node("output_guardrail", output_guardrail_node)

    builder.set_entry_point("input_guardrail")

    builder.add_conditional_edges(
        "input_guardrail",
        _after_input_guardrail,
        {"blocked": END, "router": "router"},
    )
    builder.add_conditional_edges(
        "router",
        _after_router,
        {
            "sql_python_generator": "sql_python_generator",
            "rag_retriever": "rag_retriever",
        },
    )

    builder.add_edge("sql_python_generator", "sandboxed_executor")
    builder.add_edge("sandboxed_executor", "structured_evaluator")
    builder.add_conditional_edges(
        "structured_evaluator",
        _after_structured_eval,
        {
            "sql_python_generator": "sql_python_generator",
            "rag_retriever": "rag_retriever",
            "report_synthesizer": "report_synthesizer",
        },
    )

    builder.add_edge("rag_retriever", "rag_synthesis")
    builder.add_edge("rag_synthesis", "ragas_evaluator")
    builder.add_conditional_edges(
        "ragas_evaluator",
        _after_ragas_eval,
        {
            "rag_retriever": "rag_retriever",
            "report_synthesizer": "report_synthesizer",
        },
    )

    builder.add_edge("report_synthesizer", "critical_auditor")
    builder.add_conditional_edges(
        "critical_auditor",
        _make_critic_edge(),
        {
            "report_synthesizer": "report_synthesizer",
            "output_guardrail": "output_guardrail",
        },
    )
    builder.add_edge("output_guardrail", END)

    return builder.compile()


analyst_graph = build_graph()
