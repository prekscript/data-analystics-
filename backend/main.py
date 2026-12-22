from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

load_dotenv()

from graph import analyst_graph
from guardrails import (
    ALLOWED_PYTHON_ROOT_MODULES,
    ALLOWED_STRUCTURED_EXTENSIONS,
    ALLOWED_UNSTRUCTURED_EXTENSIONS,
    MAX_CRITIC_RETRIES,
    MAX_RAG_RETRIES,
    MAX_SQL_LIMIT,
    MAX_SQL_RETRIES,
    MAX_UPLOAD_BYTES,
    PYTHON_TIMEOUT_SECONDS,
    QUALITY_THRESHOLD,
    validate_upload_file,
)
from llm import detect_engine_mode
from storage import get_store


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Ensure storage initialized cleanly (seed automatically only if empty)
    store = get_store()
    if not store.get_all_schemas() and store.count_chunks() == 0:
        store.seed_sample_data()
    yield


app = FastAPI(
    title="Hybrid Data Analyst Agent API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    allow_pii: bool = False


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@app.get("/health")
def health() -> dict[str, Any]:
    store = get_store()
    schemas = store.get_all_schemas()
    return {
        "status": "ok",
        "engine_mode": detect_engine_mode(),
        "duckdb_tables": sorted(schemas.keys()),
        "chroma_chunks": store.count_chunks(),
    }


@app.get("/datasets")
def get_datasets() -> dict[str, Any]:
    store = get_store()
    return {
        "structured_tables": list(store.get_all_schemas().values()),
        "unstructured_docs": store.list_unstructured_docs(),
        "guardrails": {
            "max_sql_retries": MAX_SQL_RETRIES,
            "max_rag_retries": MAX_RAG_RETRIES,
            "max_critic_retries": MAX_CRITIC_RETRIES,
            "quality_threshold": QUALITY_THRESHOLD,
            "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
            "max_sql_limit": MAX_SQL_LIMIT,
            "python_timeout_seconds": PYTHON_TIMEOUT_SECONDS,
            "allowed_structured_extensions": sorted(ALLOWED_STRUCTURED_EXTENSIONS),
            "allowed_unstructured_extensions": sorted(ALLOWED_UNSTRUCTURED_EXTENSIONS),
            "allowed_python_modules": sorted(ALLOWED_PYTHON_ROOT_MODULES),
        },
        "engine_mode": detect_engine_mode(),
    }


@app.post("/seed")
def seed_datasets() -> dict[str, Any]:
    store = get_store()
    seeded = store.seed_sample_data()
    return {
        "status": "seeded",
        "seeded": seeded,
        "structured_tables": list(store.get_all_schemas().values()),
        "unstructured_docs": store.list_unstructured_docs(),
    }


@app.post("/upload-structured")
async def upload_structured(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    check = validate_upload_file(file.filename or "", len(content), kind="structured")
    if not check["allowed"]:
        raise HTTPException(status_code=check["status_code"], detail=check["reason"])

    store = get_store()
    try:
        schema = store.load_structured_bytes(
            filename=file.filename or "upload.csv",
            content=content,
            table_name=check["safe_stem"],
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to ingest structured file: {exc}")

    return {
        "status": "ingested",
        "table": schema,
        "guardrail": f"Validated extension '{check['ext']}', size {len(content)} bytes, sanitized table '{schema['table_name']}'.",
    }


@app.post("/upload-unstructured")
async def upload_unstructured(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    check = validate_upload_file(file.filename or "", len(content), kind="unstructured")
    if not check["allowed"]:
        raise HTTPException(status_code=check["status_code"], detail=check["reason"])

    store = get_store()
    try:
        doc_info = store.load_unstructured_bytes(
            filename=file.filename or "document.txt",
            content=content,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to ingest unstructured file: {exc}")

    return {
        "status": "ingested",
        "document": doc_info,
        "guardrail": f"Validated extension '{check['ext']}', size {len(content)} bytes, embedded {doc_info['chunk_count']} chunks into ChromaDB.",
    }


@app.post("/analyze-stream")
async def analyze_stream(req: AnalyzeRequest) -> StreamingResponse:
    async def event_generator() -> AsyncGenerator[str, None]:
        initial_state: dict[str, Any] = {
            "user_query": req.query,
            "allow_pii": req.allow_pii,
            "trace_events": [],
            "guardrail_flags": [],
            "warnings": [],
        }

        final_state: dict[str, Any] = dict(initial_state)

        try:
            yield _sse("start", {"query": req.query, "engine_mode": detect_engine_mode()})

            # Stream each LangGraph node update as SSE
            for update in analyst_graph.stream(initial_state, stream_mode="updates"):
                for node_name, node_payload in update.items():
                    if not isinstance(node_payload, dict):
                        continue
                    final_state.update(node_payload)

                    latest_trace = (node_payload.get("trace_events") or [])[-1:]
                    trace_item = latest_trace[0] if latest_trace else {}

                    yield _sse(
                        "node_complete",
                        {
                            "node": node_name,
                            "status": trace_item.get("status", "passed"),
                            "message": trace_item.get("message", f"{node_name} completed."),
                            "duration_ms": trace_item.get("duration_ms", 0.0),
                            "meta": trace_item.get("meta", {}),
                            "retries": {
                                "sql": int(final_state.get("sql_retries") or 0),
                                "rag": int(final_state.get("rag_retries") or 0),
                                "critic": int(final_state.get("critic_retries") or 0),
                            },
                            "sql_status": final_state.get("sql_status", "pending"),
                            "rag_status": final_state.get("rag_status", "pending"),
                            "structured_score": final_state.get("structured_score"),
                            "ragas_scores": final_state.get("ragas_scores"),
                            "guardrail_flags": final_state.get("guardrail_flags", []),
                        },
                    )

                    if node_name == "input_guardrail" and node_payload.get("blocked"):
                        yield _sse(
                            "blocked",
                            {
                                "rule": node_payload.get("blocked_rule", "input_guardrail"),
                                "reason": node_payload.get("blocked_reason", "Request blocked by security guardrails."),
                                "guardrail_flags": final_state.get("guardrail_flags", []),
                                "trace_events": final_state.get("trace_events", []),
                            },
                        )

            if not final_state.get("blocked"):
                yield _sse(
                    "final",
                    {
                        "query": final_state.get("sanitized_query", req.query),
                        "route": final_state.get("route"),
                        "engine_mode": final_state.get("engine_mode", detect_engine_mode()),
                        "final_report": final_state.get("final_report", ""),
                        "chart_config": final_state.get("chart_config", []),
                        "sql_query": final_state.get("sql_query", ""),
                        "validated_sql": final_state.get("validated_sql", ""),
                        "sql_limit_enforced": bool(final_state.get("sql_limit_enforced")),
                        "sql_result_preview": final_state.get("sql_result_preview", []),
                        "sql_row_count": int(final_state.get("sql_row_count") or 0),
                        "structured_output": final_state.get("structured_output", {}),
                        "structured_score": final_state.get("structured_score"),
                        "sql_status": final_state.get("sql_status", "skipped"),
                        "python_code": final_state.get("python_code", ""),
                        "python_stdout": final_state.get("python_stdout", ""),
                        "python_duration_ms": float(final_state.get("python_duration_ms") or 0.0),
                        "retrieved_chunks": final_state.get("retrieved_chunks", []),
                        "unstructured_output": final_state.get("unstructured_output", ""),
                        "ragas_scores": final_state.get("ragas_scores", {}),
                        "rag_status": final_state.get("rag_status", "skipped"),
                        "low_context_confidence": bool(final_state.get("low_context_confidence")),
                        "critic_result": final_state.get("critic_result", {}),
                        "confidence_badge": final_state.get("confidence_badge", {}),
                        "guardrail_flags": final_state.get("guardrail_flags", []),
                        "warnings": final_state.get("warnings", []),
                        "pii_redactions": final_state.get("pii_redactions", []),
                        "retries": {
                            "sql": int(final_state.get("sql_retries") or 0),
                            "rag": int(final_state.get("rag_retries") or 0),
                            "critic": int(final_state.get("critic_retries") or 0),
                        },
                        "trace_events": final_state.get("trace_events", []),
                        "prompt_contracts": final_state.get("prompt_contracts", {}),
                    },
                )
        except Exception as exc:
            yield _sse("error", {"message": str(exc)})
        finally:
            yield _sse("done", {"blocked": bool(final_state.get("blocked"))})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host="127.0.0.1", port=port, reload=False)
