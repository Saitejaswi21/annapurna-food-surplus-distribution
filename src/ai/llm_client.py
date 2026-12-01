"""Shared Gemini LLM client with secure credential lookup, timeouts, and Pydantic validation."""

from __future__ import annotations

import json
import os
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def get_gemini_api_key() -> str:
    """Resolve GEMINI_API_KEY securely from environment or Streamlit secrets (never hardcoded)."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        import streamlit as st

        secret_val = st.secrets.get("GEMINI_API_KEY", "")
        if isinstance(secret_val, str) and secret_val.strip():
            return secret_val.strip()
    except Exception:
        pass
    return ""


def get_gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"


def is_llm_configured() -> bool:
    return bool(get_gemini_api_key())


def call_gemini_structured(
    system_prompt: str,
    user_prompt: str,
    response_schema: Type[T],
    timeout_sec: float = 15.0,
    temperature: float = 0.15,
) -> tuple[Optional[T], Optional[str]]:
    """Call Gemini with structured JSON schema output and strict Pydantic validation.

    Returns ``(parsed_model, None)`` on success, or ``(None, error_reason)`` on missing key,
    timeout, invalid JSON, or API failure. Never raises or exposes credentials.
    """
    api_key = get_gemini_api_key()
    if not api_key:
        return None, "GEMINI_API_KEY not configured"

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(max(1, timeout_sec) * 1000)),
        )
        response = client.models.generate_content(
            model=get_gemini_model(),
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=temperature,
            ),
        )
        parsed_obj = getattr(response, "parsed", None)
        if isinstance(parsed_obj, response_schema):
            return parsed_obj, None
        raw_text = (response.text or "").strip()
        if not raw_text:
            return None, "Empty response from Gemini API"
        return response_schema.model_validate(json.loads(raw_text)), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:180]}"


def call_gemini_text(
    system_prompt: str,
    user_prompt: str,
    timeout_sec: float = 15.0,
    temperature: float = 0.25,
) -> tuple[Optional[str], Optional[str]]:
    """Call Gemini for grounded natural-language explanation/summarization."""
    api_key = get_gemini_api_key()
    if not api_key:
        return None, "GEMINI_API_KEY not configured"

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(max(1, timeout_sec) * 1000)),
        )
        response = client.models.generate_content(
            model=get_gemini_model(),
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
            ),
        )
        text = (response.text or "").strip()
        if not text:
            return None, "Empty response from Gemini API"
        return text, None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:180]}"
