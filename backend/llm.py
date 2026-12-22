from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx


def detect_engine_mode() -> str:
    """Detect whether an external LLM provider key is configured."""
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "deterministic-local"


def call_configured_llm(prompt: str, json_mode: bool = False) -> str | None:
    """Call an external LLM API if credentials are configured; otherwise return None."""
    mode = detect_engine_mode()
    if mode == "deterministic-local":
        return None

    try:
        if mode == "openai":
            key = os.getenv("OPENAI_API_KEY", "")
            model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
            body: dict[str, Any] = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=body,
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

        if mode == "gemini":
            key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
            model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
            gen_cfg: dict[str, Any] = {"temperature": 0.1}
            if json_mode:
                gen_cfg["responseMimeType"] = "application/json"
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": gen_cfg,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

        if mode == "anthropic":
            key = os.getenv("ANTHROPIC_API_KEY", "")
            model = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": model,
                    "max_tokens": 2048,
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]
    except Exception:
        return None
    return None


def extract_json_object(raw: str) -> dict[str, Any] | None:
    """Safely parse JSON object possibly wrapped in markdown code fences."""
    if not raw:
        return None
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None
