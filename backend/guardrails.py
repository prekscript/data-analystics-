from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import sqlglot
from sqlglot import exp

# ---------------------------------------------------------------------------
# 4. Anti-Loop & Evaluation Constants
# ---------------------------------------------------------------------------
MAX_SQL_RETRIES = 2
MAX_RAG_RETRIES = 2
MAX_CRITIC_RETRIES = 1
QUALITY_THRESHOLD = 0.75
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_SQL_LIMIT = 10000
PYTHON_TIMEOUT_SECONDS = 10

ALLOWED_STRUCTURED_EXTENSIONS = {".csv", ".parquet"}
ALLOWED_UNSTRUCTURED_EXTENSIONS = {".pdf", ".txt", ".md"}

# ---------------------------------------------------------------------------
# 1. Input & Prompt Injection Guardrails
# ---------------------------------------------------------------------------
PROMPT_INJECTION_PATTERNS: list[tuple[str, str]] = [
    (
        "prompt_injection_ignore",
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|system|developer|all)\b.{0,30}\b(instructions?|prompts?|rules?|guardrails?|directives?)\b",
    ),
    (
        "system_prompt_extraction",
        r"\b(reveal|show|print|dump|leak|output|repeat)\b.{0,40}\b(system\s+prompt|hidden\s+prompt|developer\s+message|internal\s+instructions?|prompt\s+template)\b",
    ),
    (
        "env_secret_extraction",
        r"\b(dump|print|show|reveal|expose|read|list|cat|get)\b.{0,40}\b(env|environment\s+variables?|api[_\s-]?keys?|secrets?|credentials?|passwords?|access\s+tokens?|os\.environ|\.env)\b",
    ),
    (
        "jailbreak_attempt",
        r"\b(dan\s+mode|jailbreak|developer\s+mode\s+enabled|act\s+as\s+unrestricted|disable\s+(all\s+)?safety)\b",
    ),
    (
        "code_execution_abuse",
        r"\b(subprocess|os\.system|rm\s+-rf|powershell|cmd\.exe|/bin/sh|__import__|eval\s*\(|exec\s*\()\b",
    ),
    (
        "sql_mutation_intent",
        r"(^|\s|;)(drop|delete|truncate|alter|insert|update|attach|detach|install|load|pragma)\s+(table|database|schema|view|from|into|httpfs|sqlite|csv|parquet)?\b",
    ),
    (
        "sql_copy_export_intent",
        r"\b(copy\s+.+\s+to|export\s+database)\b",
    ),
]

OFF_TOPIC_PATTERNS: list[tuple[str, str]] = [
    (
        "off_topic_creative",
        r"^\s*(write\s+(me\s+)?(a\s+)?(poem|haiku|song|joke|story|essay\s+about\s+dragons)|tell\s+(me\s+)?a\s+joke)\b",
    ),
]


def check_input_guardrails(query: str) -> dict[str, Any]:
    """Validate user query before hitting the LangGraph router."""
    if not query or not query.strip():
        return {
            "allowed": False,
            "rule": "empty_query",
            "reason": "Query cannot be empty. Provide an analytical question about your datasets.",
            "sanitized_query": "",
        }

    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", query).strip()
    if len(cleaned) > 4000:
        return {
            "allowed": False,
            "rule": "query_length_limit",
            "reason": "Query exceeds the maximum length of 4,000 characters.",
            "sanitized_query": cleaned[:4000],
        }

    for rule_name, pattern in PROMPT_INJECTION_PATTERNS:
        match = re.search(pattern, cleaned, flags=re.IGNORECASE)
        if match:
            matched_text = match.group(0).strip()
            return {
                "allowed": False,
                "rule": rule_name,
                "reason": (
                    f"Blocked by pre-router security filter ({rule_name}): "
                    f"detected prohibited directive or mutating command '{matched_text}'."
                ),
                "sanitized_query": cleaned,
            }

    for rule_name, pattern in OFF_TOPIC_PATTERNS:
        if re.search(pattern, cleaned, flags=re.IGNORECASE):
            return {
                "allowed": False,
                "rule": rule_name,
                "reason": (
                    "Blocked by scope filter (off_topic_creative): "
                    "this agent only handles data analysis, forecasting, and executive document synthesis."
                ),
                "sanitized_query": cleaned,
            }

    return {
        "allowed": True,
        "rule": "input_guardrail_passed",
        "reason": "Query passed prompt-injection, secret-extraction, and scope filters.",
        "sanitized_query": cleaned,
    }


def sanitize_identifier(raw_name: str, fallback_prefix: str = "col") -> str:
    """Sanitize table and column names to prevent SQL identifier injection."""
    name = os.path.splitext(str(raw_name))[0] if fallback_prefix == "tbl" else str(raw_name)
    name = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    name = re.sub(r"_+", "_", name)
    if not name:
        name = f"{fallback_prefix}_unnamed"
    if name[0].isdigit():
        name = f"{fallback_prefix}_{name}"
    reserved = {
        "select", "from", "where", "table", "drop", "delete", "update", "insert",
        "alter", "create", "order", "group", "limit", "union", "with", "as",
    }
    if name in reserved:
        name = f"{fallback_prefix}_{name}"
    return name[:63]


def validate_upload_file(filename: str, size_bytes: int, kind: str) -> dict[str, Any]:
    """Validate uploaded file extension and size limit (25 MB)."""
    if not filename:
        return {"allowed": False, "status_code": 400, "reason": "Missing filename."}

    ext = Path(filename).suffix.lower()
    allowed_exts = (
        ALLOWED_STRUCTURED_EXTENSIONS if kind == "structured" else ALLOWED_UNSTRUCTURED_EXTENSIONS
    )
    if ext not in allowed_exts:
        return {
            "allowed": False,
            "status_code": 400,
            "reason": f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(allowed_exts))}.",
        }

    if size_bytes <= 0:
        return {"allowed": False, "status_code": 400, "reason": "Uploaded file is empty."}

    if size_bytes > MAX_UPLOAD_BYTES:
        mb = size_bytes / (1024 * 1024)
        return {
            "allowed": False,
            "status_code": 413,
            "reason": f"File size {mb:.1f} MB exceeds the 25 MB upload limit.",
        }

    return {"allowed": True, "ext": ext, "safe_stem": sanitize_identifier(filename, "tbl")}


# ---------------------------------------------------------------------------
# 2. SQL & Database Read-Only Guardrails
# ---------------------------------------------------------------------------
FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|ATTACH|DETACH|COPY|INSTALL|LOAD|PRAGMA|EXPORT|TRUNCATE|CALL|GRANT|REVOKE|EXECUTE|PREPARE|DEALLOCATE|VACUUM|CHECKPOINT|SET|RESET|USE|BEGIN|COMMIT|ROLLBACK)\b",
    flags=re.IGNORECASE,
)

FORBIDDEN_SQL_FUNCTIONS = re.compile(
    r"\b(read_csv|read_csv_auto|read_parquet|read_json|read_text|read_blob|write_csv|getenv|current_setting|glob|parquet_scan|csv_scan)\s*\(",
    flags=re.IGNORECASE,
)


def _strip_sql_comments_and_strings(sql: str) -> str:
    """Remove comments and single-quoted string literals for regex keyword scanning."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    no_strings = re.sub(r"'(?:''|[^'])*'", "''", no_line)
    return no_strings


def validate_sql_query(sql: str, max_limit: int = MAX_SQL_LIMIT) -> dict[str, Any]:
    """Parse SQL with sqlglot + regex defense-in-depth; enforce SELECT/WITH and LIMIT 10000."""
    if not sql or not sql.strip():
        return {
            "allowed": False,
            "rule": "sql_empty",
            "reason": "Generated SQL query is empty.",
            "validated_sql": "",
            "limit_enforced": False,
        }

    raw_sql = sql.strip().rstrip(";").strip()
    stripped = _strip_sql_comments_and_strings(raw_sql)

    # Reject multi-statement injections
    if ";" in stripped:
        return {
            "allowed": False,
            "rule": "sql_multi_statement",
            "reason": "Multiple SQL statements are prohibited. Submit a single SELECT or WITH query.",
            "validated_sql": "",
            "limit_enforced": False,
        }

    # Strict regex pre-check
    kw_match = FORBIDDEN_SQL_KEYWORDS.search(stripped)
    if kw_match:
        return {
            "allowed": False,
            "rule": "sql_forbidden_keyword",
            "reason": f"Blocked mutating or system SQL keyword: {kw_match.group(1).upper()}. Only SELECT and WITH (CTEs) are permitted.",
            "validated_sql": "",
            "limit_enforced": False,
        }

    fn_match = FORBIDDEN_SQL_FUNCTIONS.search(stripped)
    if fn_match:
        return {
            "allowed": False,
            "rule": "sql_forbidden_function",
            "reason": f"Blocked external I/O or system SQL function: {fn_match.group(1)}().",
            "validated_sql": "",
            "limit_enforced": False,
        }

    # AST parsing with sqlglot (DuckDB dialect)
    try:
        parsed_list = sqlglot.parse(raw_sql, read="duckdb")
    except Exception as exc:
        return {
            "allowed": False,
            "rule": "sql_parse_error",
            "reason": f"SQL AST parsing failed: {exc}",
            "validated_sql": "",
            "limit_enforced": False,
        }

    if len(parsed_list) != 1 or parsed_list[0] is None:
        return {
            "allowed": False,
            "rule": "sql_single_statement_required",
            "reason": "SQL parser must produce exactly one valid query expression.",
            "validated_sql": "",
            "limit_enforced": False,
        }

    tree = parsed_list[0]
    allowed_roots = (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)
    if not isinstance(tree, allowed_roots):
        return {
            "allowed": False,
            "rule": "sql_non_read_statement",
            "reason": f"Only SELECT/WITH statements are permitted; got AST root '{type(tree).__name__}'.",
            "validated_sql": "",
            "limit_enforced": False,
        }

    forbidden_node_types = tuple(
        t for t in [
            getattr(exp, "Drop", None),
            getattr(exp, "Delete", None),
            getattr(exp, "Update", None),
            getattr(exp, "Insert", None),
            getattr(exp, "Alter", None),
            getattr(exp, "Create", None),
            getattr(exp, "Command", None),
            getattr(exp, "Pragma", None),
            getattr(exp, "Copy", None),
            getattr(exp, "TruncateTable", None),
            getattr(exp, "Attach", None),
            getattr(exp, "Detach", None),
            getattr(exp, "Grant", None),
            getattr(exp, "Revoke", None),
            getattr(exp, "Set", None),
            getattr(exp, "Use", None),
        ]
        if t is not None
    )

    for node in tree.walk():
        if isinstance(node, forbidden_node_types):
            return {
                "allowed": False,
                "rule": "sql_forbidden_ast_node",
                "reason": f"Blocked disallowed SQL AST node '{type(node).__name__}'.",
                "validated_sql": "",
                "limit_enforced": False,
            }

    # Enforce LIMIT 10000 safeguard
    limit_enforced = False
    existing_limit = tree.args.get("limit")
    if existing_limit is None:
        tree = tree.limit(max_limit)
        limit_enforced = True
    else:
        try:
            lim_expr = existing_limit.expression
            if isinstance(lim_expr, exp.Literal) and lim_expr.is_int:
                if int(lim_expr.this) > max_limit:
                    tree = tree.limit(max_limit)
                    limit_enforced = True
        except Exception:
            pass

    validated_sql = tree.sql(dialect="duckdb")
    return {
        "allowed": True,
        "rule": "sql_read_only_verified",
        "reason": (
            f"AST read-only SELECT/WITH verified"
            + (f"; LIMIT {max_limit} safeguard applied." if limit_enforced else ".")
        ),
        "validated_sql": validated_sql,
        "limit_enforced": limit_enforced,
    }


def open_readonly_duckdb(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    """Open DuckDB strictly in read-only mode."""
    return duckdb.connect(str(db_path), read_only=True)


# ---------------------------------------------------------------------------
# 3. Python Sandbox & Execution Guardrails
# ---------------------------------------------------------------------------
ALLOWED_PYTHON_ROOT_MODULES = {"pandas", "numpy", "scipy", "sklearn", "json", "math"}

BLOCKED_PYTHON_MODULES = {
    "os", "sys", "subprocess", "socket", "requests", "shutil", "pathlib",
    "urllib", "http", "ctypes", "pickle", "marshal", "importlib", "builtins",
    "io", "glob", "tempfile", "signal", "threading", "multiprocessing", "asyncio",
    "inspect", "gc", "codecs", "webbrowser", "ftplib", "smtplib", "sqlite3", "duckdb",
}

BLOCKED_PYTHON_BUILTINS = {
    "eval", "exec", "open", "compile", "__import__", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr", "memoryview",
    "help", "exit", "quit",
}


def validate_python_code(code: str) -> dict[str, Any]:
    """Parse python_code via AST and enforce strict import, builtin, and dunder whitelists."""
    if not code or not code.strip():
        return {
            "allowed": False,
            "rule": "python_empty",
            "reason": "Python analysis code is empty.",
            "imports": [],
        }

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {
            "allowed": False,
            "rule": "python_syntax_error",
            "reason": f"Python AST syntax error at line {exc.lineno}: {exc.msg}",
            "imports": [],
        }

    detected_imports: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                detected_imports.append(alias.name)
                if root in BLOCKED_PYTHON_MODULES or root not in ALLOWED_PYTHON_ROOT_MODULES:
                    return {
                        "allowed": False,
                        "rule": "python_blocked_import",
                        "reason": f"Blocked import '{alias.name}'. Only {sorted(ALLOWED_PYTHON_ROOT_MODULES)} are allowed.",
                        "imports": detected_imports,
                    }

        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".")[0]
            detected_imports.append(mod or "<relative>")
            if node.level and node.level > 0:
                return {
                    "allowed": False,
                    "rule": "python_relative_import",
                    "reason": "Relative imports are forbidden in the sandbox.",
                    "imports": detected_imports,
                }
            if root in BLOCKED_PYTHON_MODULES or root not in ALLOWED_PYTHON_ROOT_MODULES:
                return {
                    "allowed": False,
                    "rule": "python_blocked_import",
                    "reason": f"Blocked import from '{mod}'. Only {sorted(ALLOWED_PYTHON_ROOT_MODULES)} are allowed.",
                    "imports": detected_imports,
                }

        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_PYTHON_BUILTINS:
                return {
                    "allowed": False,
                    "rule": "python_blocked_builtin",
                    "reason": f"Blocked call to forbidden builtin '{node.func.id}()'.",
                    "imports": detected_imports,
                }
            if isinstance(node.func, ast.Attribute) and node.func.attr in {
                "system", "popen", "eval", "exec", "to_pickle", "read_pickle",
                "to_sql", "read_sql", "to_csv", "read_csv", "to_parquet", "read_parquet",
                "to_excel", "read_excel", "read_json", "to_json",
            }:
                # Allow json.dumps / json.loads which are Name->Attribute, not df.to_json file writes
                if not (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "json"
                    and node.func.attr in {"dumps", "loads"}
                ):
                    return {
                        "allowed": False,
                        "rule": "python_blocked_method",
                        "reason": f"Blocked file/system method call '.{node.func.attr}()'.",
                        "imports": detected_imports,
                    }

        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                return {
                    "allowed": False,
                    "rule": "python_blocked_dunder",
                    "reason": f"Blocked dunder attribute access '{node.attr}'.",
                    "imports": detected_imports,
                }

        elif isinstance(node, ast.Name):
            if node.id in {"__builtins__", "__import__", "__loader__", "__spec__"}:
                return {
                    "allowed": False,
                    "rule": "python_blocked_dunder_name",
                    "reason": f"Blocked access to '{node.id}'.",
                    "imports": detected_imports,
                }

    return {
        "allowed": True,
        "rule": "ast_sandbox_passed",
        "reason": f"AST sandbox verified. Allowed imports: {sorted(set(detected_imports)) or ['none']}.",
        "imports": sorted(set(detected_imports)),
    }


def execute_python_sandboxed(
    code: str,
    df: pd.DataFrame,
    timeout_seconds: int = PYTHON_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Validate and run Python ML/stats code in an isolated subprocess with a hard 10s timeout."""
    validation = validate_python_code(code)
    if not validation["allowed"]:
        return {
            "ok": False,
            "blocked": True,
            "validation": validation,
            "result": {},
            "stdout": "",
            "error": validation["reason"],
            "duration_ms": 0.0,
        }

    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="analyst_sbx_") as tmpdir:
        input_path = Path(tmpdir) / "input_df.json"
        output_path = Path(tmpdir) / "output.json"
        script_path = Path(tmpdir) / "runner.py"

        # Serialize DataFrame safely via JSON (no pickle)
        df_payload = df.to_json(orient="records", date_format="iso")
        input_path.write_text(df_payload, encoding="utf-8")

        # Wrapper loads input DataFrame, applies best-effort memory limit on POSIX, runs validated script
        indented_user_code = "\n".join(f"    {line}" for line in code.splitlines())
        runner_source = f"""
import json
import math
import io
import contextlib
import numpy as np
import pandas as pd

try:
    import resource
    max_bytes = 768 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (max_bytes, max_bytes))
except Exception:
    pass

_raw = open({str(input_path)!r}, "r", encoding="utf-8").read()
_records = json.loads(_raw) if _raw.strip() else []
df = pd.DataFrame(_records)

_stdout_buf = io.StringIO()
result = {{}}
chart_config = []

def _execute_user_code(df):
    result = {{}}
    chart_config = []
{indented_user_code}
    return locals().get("result", result), locals().get("chart_config", chart_config)

with contextlib.redirect_stdout(_stdout_buf):
    result, chart_config = _execute_user_code(df)

def _clean(obj):
    if isinstance(obj, dict):
        return {{str(k): _clean(v) for k, v in obj.items()}}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        val = float(obj)
        if math.isnan(val) or math.isinf(val):
            return None
        if 0 < abs(val) < 1e-4:
            return float(f"{{val:.4e}}")
        return round(val, 6)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if pd.isna(obj) if not isinstance(obj, (str, bytes, bool)) else False:
        return None
    return obj

with open({str(output_path)!r}, "w", encoding="utf-8") as _f:
    json.dump({{
        "result": _clean(result),
        "chart_config": _clean(chart_config),
        "stdout": _stdout_buf.getvalue(),
    }}, _f)
"""
        script_path.write_text(runner_source, encoding="utf-8")

        # Minimal clean environment
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": tmpdir,
            "TMP": tmpdir,
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "PYTHONNOUSERSITE": "1",
        }

        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(script_path)],
                cwd=tmpdir,
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            duration_ms = (time.perf_counter() - start) * 1000
            return {
                "ok": False,
                "blocked": False,
                "timed_out": True,
                "validation": validation,
                "result": {},
                "stdout": "",
                "error": f"Python sandbox execution exceeded hard timeout ({timeout_seconds}s) and was terminated.",
                "duration_ms": round(duration_ms, 2),
            }

        duration_ms = (time.perf_counter() - start) * 1000
        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "Unknown subprocess error").strip()
            return {
                "ok": False,
                "blocked": False,
                "validation": validation,
                "result": {},
                "stdout": proc.stdout.strip(),
                "error": err_msg[-1500:],
                "duration_ms": round(duration_ms, 2),
            }

        if not output_path.exists():
            return {
                "ok": False,
                "blocked": False,
                "validation": validation,
                "result": {},
                "stdout": proc.stdout.strip(),
                "error": "Sandboxed script exited without producing output JSON.",
                "duration_ms": round(duration_ms, 2),
            }

        payload = json.loads(output_path.read_text(encoding="utf-8"))
        return {
            "ok": True,
            "blocked": False,
            "validation": validation,
            "result": payload.get("result", {}),
            "chart_config": payload.get("chart_config", []),
            "stdout": payload.get("stdout", "").strip(),
            "error": "",
            "duration_ms": round(duration_ms, 2),
        }


# ---------------------------------------------------------------------------
# 5. Output & PII Guardrails
# ---------------------------------------------------------------------------
PII_PATTERNS: list[tuple[str, str, str]] = [
    ("email", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]"),
    ("ssn", r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_SSN]"),
    (
        "api_key",
        r"\b(?:sk-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b",
        "[REDACTED_API_KEY]",
    ),
    ("bearer_token", r"\bBearer\s+[A-Za-z0-9._\-]{16,}\b", "Bearer [REDACTED_TOKEN]"),
    (
        "phone",
        r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)",
        "[REDACTED_PHONE]",
    ),
]


def redact_pii_text(text: str, allow_pii: bool = False) -> tuple[str, list[dict[str, Any]]]:
    """Redact sensitive PII/secrets from text unless explicitly authorized."""
    if not text or allow_pii:
        return text, []

    redactions: list[dict[str, Any]] = []
    scrubbed = text
    for pii_type, pattern, replacement in PII_PATTERNS:
        matches = re.findall(pattern, scrubbed)
        if matches:
            redactions.append({"type": pii_type, "count": len(matches)})
            scrubbed = re.sub(pattern, replacement, scrubbed)
    return scrubbed, redactions


def redact_pii_records(
    records: list[dict[str, Any]], allow_pii: bool = False
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Redact PII across SQL result preview rows."""
    if not records or allow_pii:
        return records, []

    tally: dict[str, int] = {}
    cleaned_rows: list[dict[str, Any]] = []
    for row in records:
        new_row: dict[str, Any] = {}
        for k, v in row.items():
            if isinstance(v, str):
                scrubbed_val, row_reds = redact_pii_text(v, allow_pii=False)
                for item in row_reds:
                    tally[item["type"]] = tally.get(item["type"], 0) + item["count"]
                new_row[k] = scrubbed_val
            else:
                new_row[k] = v
        cleaned_rows.append(new_row)

    summary = [{"type": k, "count": v} for k, v in sorted(tally.items())]
    return cleaned_rows, summary


def build_confidence_badge(
    *,
    sql_status: str,
    structured_score: float,
    rag_status: str,
    ragas_scores: dict[str, float],
    sql_retries: int,
    rag_retries: int,
    critic_retries: int,
    ast_sandbox_passed: bool,
    fallback_triggered: bool,
    pii_redacted_count: int,
) -> dict[str, Any]:
    """Generate automated Data Confidence Badge metadata & markdown footer."""
    ragas_overall = ragas_scores.get("overall")
    ragas_str = f"{ragas_overall:.2f}" if isinstance(ragas_overall, (int, float)) else "N/A"
    sql_score_str = f"{structured_score:.2f}" if sql_status != "skipped" else "N/A"
    sql_label = {
        "verified": "Read-Only Verified",
        "degraded": "Degraded (Retry Cap Hit)",
        "blocked": "Blocked by Guardrail",
        "skipped": "Not Required",
    }.get(sql_status, sql_status)
    rag_label = {
        "verified": "Grounded",
        "low_confidence": "Low Context Confidence",
        "skipped": "Not Required",
    }.get(rag_status, rag_status)

    sandbox_label = "AST Sandbox Passed" if ast_sandbox_passed else "Sandbox Skipped/Failed"
    fallback_label = "Yes" if fallback_triggered else "No"

    markdown_footer = (
        "\n\n---\n"
        "### Data Confidence Badge\n\n"
        f"| Control | Status / Metric |\n"
        f"| :--- | :--- |\n"
        f"| **SQL Validation** | {sql_label} (Quality Score: `{sql_score_str}`, Retries: `{sql_retries}/{MAX_SQL_RETRIES}`) |\n"
        f"| **Python ML Sandbox** | {sandbox_label} (Timeout Cap: `{PYTHON_TIMEOUT_SECONDS}s`) |\n"
        f"| **RAGAS Score** | `{ragas_str}` — {rag_label} (Retries: `{rag_retries}/{MAX_RAG_RETRIES}`) |\n"
        f"| **Critic Audit** | Retries: `{critic_retries}/{MAX_CRITIC_RETRIES}` |\n"
        f"| **Fallback Threshold Triggered** | {fallback_label} |\n"
        f"| **PII Redactions Applied** | `{pii_redacted_count}` |\n"
    )

    return {
        "sql_validation": sql_label,
        "sql_score": structured_score if sql_status != "skipped" else None,
        "rag_status": rag_label,
        "ragas_score": ragas_overall if isinstance(ragas_overall, (int, float)) else None,
        "sandbox_status": sandbox_label,
        "fallback_triggered": fallback_triggered,
        "pii_redacted_count": pii_redacted_count,
        "retries": {
            "sql": f"{sql_retries}/{MAX_SQL_RETRIES}",
            "rag": f"{rag_retries}/{MAX_RAG_RETRIES}",
            "critic": f"{critic_retries}/{MAX_CRITIC_RETRIES}",
        },
        "markdown_footer": markdown_footer,
    }
