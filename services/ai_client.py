"""
Backend-only AI client with:
- Secure env-var API key handling (never exposed to frontend, never logged)
- Support for Google Gemini (GEMINI_API_KEY / GOOGLE_API_KEY) and OpenAI (OPENAI_API_KEY)
- Retry with exponential backoff and strict timeout
- Defensive JSON extraction & validation
- Graceful fallback when no API key is configured or provider fails
"""

import json
import os
import re
import time
import requests


def get_ai_status():
    """Return safe, key-free status describing whether an AI provider is configured."""
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return {
            "configured": True,
            "provider": "gemini",
            "model": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
        }
    if os.environ.get("OPENAI_API_KEY"):
        return {
            "configured": True,
            "provider": "openai",
            "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        }
    return {
        "configured": False,
        "provider": "deterministic",
        "model": "local-rule-engine",
    }


def _extract_json_object(raw_text):
    """Extract and parse a strict JSON object from model output safely."""
    if not raw_text or not isinstance(raw_text, str):
        return None
    text = raw_text.strip()
    # Strip optional markdown code fences if a model ignores instructions
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except ValueError:
            return None
    return None


def _call_gemini(system_prompt, user_prompt, timeout=20):
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    resp = requests.post(url, params={"key": api_key}, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Empty Gemini response candidates")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if isinstance(p, dict))


def _call_openai(system_prompt, user_prompt, timeout=20):
    api_key = os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    url = os.environ.get("OPENAI_API_BASE", "https://api.openai.com/v1") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("Empty OpenAI choices")
    return (choices[0].get("message") or {}).get("content") or ""


def generate_json(system_prompt, user_prompt, validator=None, max_retries=2, timeout=20):
    """
    Call the configured AI provider and return (parsed_dict, meta_dict).
    Returns (None, {"used_ai": False, "reason": ...}) on missing key, failure,
    malformed JSON, or schema validation failure.
    """
    status = get_ai_status()
    if not status["configured"]:
        return None, {"used_ai": False, "provider": "deterministic", "reason": "no_api_key"}

    provider = status["provider"]
    caller = _call_gemini if provider == "gemini" else _call_openai
    last_error = "unknown_error"

    for attempt in range(max_retries + 1):
        try:
            raw = caller(system_prompt, user_prompt, timeout=timeout)
            parsed = _extract_json_object(raw)
            if parsed is None:
                last_error = "malformed_json"
            elif validator and not validator(parsed):
                last_error = "validation_failed"
            else:
                return parsed, {
                    "used_ai": True,
                    "provider": provider,
                    "model": status["model"],
                }
        except Exception as exc:
            last_error = type(exc).__name__

        if attempt < max_retries:
            time.sleep(0.5 * (2 ** attempt))

    return None, {"used_ai": False, "provider": "deterministic", "reason": last_error}
