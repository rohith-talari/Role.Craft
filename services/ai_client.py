"""
Backend-only AI client with:
- Provider-independent routing (AI_PROVIDER=openai|gemini, auto-detect fallback)
- Secure env-var API key handling (never exposed to frontend, never logged)
- Retry with exponential backoff and strict timeout
- Defensive JSON extraction & validation
- Token usage tracking to `ai_usage` table (zero PII / zero resume text logged)
- Optional embeddings endpoint (OpenAI / Gemini) for semantic similarity
- Sliding-window rate limiter per user/IP
"""

import json
import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

import requests

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS = defaultdict(deque)
_DEFAULT_RATE_LIMIT = int(os.environ.get("AI_RATE_LIMIT_PER_MIN", "30"))
_DEFAULT_RATE_WINDOW = 60.0

_OPENAI_DEFAULT_MODEL = "gpt-4o-mini"
_OPENAI_EMBED_MODEL = "text-embedding-3-small"
_GEMINI_DEFAULT_MODEL = "gemini-2.5-flash"
_GEMINI_FALLBACK_MODELS = ("gemini-2.5-flash", "gemini-2.0-flash")
_GEMINI_EMBED_MODEL = "gemini-embedding-001"


def _get_gemini_api_key():
    """Return configured Gemini API key checking common Vercel env var names."""
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_API_KEY", "GEMINI_KEY"):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _preferred_provider():
    pref = (os.environ.get("AI_PROVIDER") or "").strip().lower()
    if pref in ("openai", "gemini"):
        return pref
    return ""


def get_ai_status():
    """Return safe, key-free status describing the active AI provider (Gemini-first when configured)."""
    pref = _preferred_provider()
    has_gemini = bool(_get_gemini_api_key())
    has_openai = bool((os.environ.get("OPENAI_API_KEY") or "").strip())

    def _openai_info():
        return {
            "configured": True,
            "provider": "openai",
            "model": (os.environ.get("OPENAI_MODEL") or _OPENAI_DEFAULT_MODEL).strip(),
            "embeddings_available": True,
        }

    def _gemini_info():
        return {
            "configured": True,
            "provider": "gemini",
            "model": (os.environ.get("GEMINI_MODEL") or _GEMINI_DEFAULT_MODEL).strip(),
            "embeddings_available": True,
        }

    if pref == "gemini" and has_gemini:
        return _gemini_info()
    if pref == "openai" and has_openai:
        return _openai_info()
    if has_gemini:
        return _gemini_info()
    if has_openai:
        return _openai_info()
    return {
        "configured": False,
        "provider": "deterministic",
        "model": "local-rule-engine",
        "embeddings_available": False,
    }


def check_rate_limit(bucket_key, limit=None, window=None):
    """Return (allowed: bool, retry_after_seconds: int) using an in-memory sliding window."""
    max_hits = int(limit if limit is not None else _DEFAULT_RATE_LIMIT)
    win = float(window if window is not None else _DEFAULT_RATE_WINDOW)
    now = time.monotonic()
    key = str(bucket_key or "anon")
    with _RATE_LOCK:
        q = _RATE_BUCKETS[key]
        while q and now - q[0] > win:
            q.popleft()
        if len(q) >= max_hits:
            retry_after = max(1, int(win - (now - q[0])))
            return False, retry_after
        q.append(now)
    return True, 0


def _log_ai_usage(user_id, provider, model, endpoint, prompt_tokens=0, completion_tokens=0, status="ok", latency_ms=0):
    """Persist metadata-only AI call metrics (NEVER logs prompts, resumes, or JDs)."""
    try:
        from db import get_connection, init_db
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO ai_usage (
                    user_id, provider, model, endpoint,
                    prompt_tokens, completion_tokens, status, latency_ms, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id) if user_id else None,
                    str(provider or "deterministic")[:40],
                    str(model or "")[:80],
                    str(endpoint or "")[:80],
                    int(prompt_tokens or 0),
                    int(completion_tokens or 0),
                    str(status or "ok")[:40],
                    int(latency_ms or 0),
                    now,
                ),
            )
            conn.commit()
    except Exception:
        pass


def _extract_json_object(raw_text):
    """Extract and parse a strict JSON object from model output safely."""
    if not raw_text or not isinstance(raw_text, str):
        return None
    text = raw_text.strip()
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


def _call_gemini(system_prompt, user_prompt, timeout=20, json_mode=True, contents=None, temperature=0.2):
    api_key = _get_gemini_api_key()
    explicit_model = (os.environ.get("GEMINI_MODEL") or "").strip()
    candidates_models = [explicit_model] if explicit_model else list(_GEMINI_FALLBACK_MODELS)
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    gen_cfg = {"temperature": temperature}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"
    gem_contents = contents if contents else [{"role": "user", "parts": [{"text": user_prompt}]}]
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": gem_contents,
        "generationConfig": gen_cfg,
    }

    last_exc = None
    resp = None
    for model in candidates_models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            resp.raise_for_status()
            break
        except requests.HTTPError as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            last_exc = exc
            if code == 404 and model != candidates_models[-1]:
                continue  # Try next supported Gemini Flash model
            raise
    if resp is None:
        raise last_exc or ValueError("Gemini request failed")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Empty Gemini response candidates")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    # Skip Gemini 2.5 thinking parts so internal reasoning never breaks JSON parsing
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
    usage = data.get("usageMetadata") or {}
    return text, int(usage.get("promptTokenCount") or 0), int(usage.get("candidatesTokenCount") or 0)


def _call_openai(system_prompt, user_prompt, timeout=20, json_mode=True, messages=None, temperature=0.2):
    api_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    model = (os.environ.get("OPENAI_MODEL") or _OPENAI_DEFAULT_MODEL).strip()
    base = (os.environ.get("OPENAI_API_BASE") or "https://api.openai.com/v1").rstrip("/")
    url = f"{base}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    oa_messages = [{"role": "system", "content": system_prompt}]
    if messages:
        oa_messages.extend(messages)
    else:
        oa_messages.append({"role": "user", "content": user_prompt})
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": oa_messages,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("Empty OpenAI choices")
    text = (choices[0].get("message") or {}).get("content") or ""
    usage = data.get("usage") or {}
    return text, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


def generate_json(
    system_prompt,
    user_prompt,
    validator=None,
    max_retries=2,
    timeout=20,
    user_id=None,
    endpoint="",
):
    """
    Call the configured AI provider and return (parsed_dict, meta_dict).
    Returns (None, {"used_ai": False, "reason": ...}) on missing key, failure,
    malformed JSON, or schema validation failure.
    """
    status = get_ai_status()
    if not status["configured"]:
        return None, {"used_ai": False, "provider": "deterministic", "model": "local-rule-engine", "reason": "no_api_key"}

    provider = status["provider"]
    caller = _call_gemini if provider == "gemini" else _call_openai
    last_error = "unknown_error"
    t0 = time.perf_counter()

    for attempt in range(max_retries + 1):
        try:
            raw, p_tok, c_tok = caller(system_prompt, user_prompt, timeout=timeout, json_mode=True)
            parsed = _extract_json_object(raw)
            if parsed is None:
                last_error = "malformed_json"
            elif validator and not validator(parsed):
                last_error = "validation_failed"
            else:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if endpoint:
                    _log_ai_usage(user_id, provider, status["model"], endpoint, p_tok, c_tok, "ok", latency_ms)
                return parsed, {
                    "used_ai": True,
                    "provider": provider,
                    "model": status["model"],
                    "prompt_tokens": p_tok,
                    "completion_tokens": c_tok,
                    "latency_ms": latency_ms,
                }
        except requests.HTTPError as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            last_error = f"http_{code}" if code else "http_error"
            if code in (400, 401, 403):
                break  # Do not retry non-transient auth/request errors
        except Exception as exc:
            last_error = type(exc).__name__

        if attempt < max_retries:
            time.sleep(0.5 * (2 ** attempt))

    latency_ms = int((time.perf_counter() - t0) * 1000)
    if endpoint:
        _log_ai_usage(user_id, provider, status["model"], endpoint, 0, 0, last_error, latency_ms)
    return None, {"used_ai": False, "provider": "deterministic", "model": "local-rule-engine", "reason": last_error}


def generate_chat_json(
    system_prompt,
    messages,
    validator=None,
    max_retries=1,
    timeout=25,
    temperature=0.45,
    user_id=None,
    endpoint="",
):
    """
    True multi-turn structured JSON chat call routed to Gemini (`contents`) or OpenAI (`messages`).
    Each item in `messages` is {"role": "user" | "assistant", "content": "..."}.
    """
    status = get_ai_status()
    if not status["configured"]:
        return None, {"used_ai": False, "provider": "deterministic", "model": "local-smart-coach", "reason": "no_api_key"}

    clean_msgs = []
    for m in (messages or [])[-12:]:
        if not isinstance(m, dict):
            continue
        role = "assistant" if str(m.get("role") or "").lower() in ("assistant", "model", "coach") else "user"
        content = str(m.get("content") or "").strip()
        if content:
            clean_msgs.append({"role": role, "content": content[:2500]})
    if not clean_msgs:
        return None, {"used_ai": False, "provider": "deterministic", "model": "local-smart-coach", "reason": "empty_messages"}

    # Gemini requires conversation turns starting with "user"
    while clean_msgs and clean_msgs[0]["role"] != "user":
        clean_msgs.pop(0)
    if not clean_msgs:
        return None, {"used_ai": False, "provider": "deterministic", "model": "local-smart-coach", "reason": "empty_messages"}

    provider = status["provider"]
    gem_contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in clean_msgs
    ]

    last_error = "unknown_error"
    t0 = time.perf_counter()
    for attempt in range(max_retries + 1):
        try:
            if provider == "gemini":
                raw, p_tok, c_tok = _call_gemini(
                    system_prompt, "", timeout=timeout, json_mode=True, contents=gem_contents, temperature=temperature
                )
            else:
                raw, p_tok, c_tok = _call_openai(
                    system_prompt, "", timeout=timeout, json_mode=True, messages=clean_msgs, temperature=temperature
                )
            parsed = _extract_json_object(raw)
            if parsed is None:
                last_error = "malformed_json"
            elif validator and not validator(parsed):
                last_error = "validation_failed"
            else:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if endpoint:
                    _log_ai_usage(user_id, provider, status["model"], endpoint, p_tok, c_tok, "ok", latency_ms)
                return parsed, {
                    "used_ai": True,
                    "provider": provider,
                    "model": status["model"],
                    "prompt_tokens": p_tok,
                    "completion_tokens": c_tok,
                    "latency_ms": latency_ms,
                }
        except requests.HTTPError as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            last_error = f"http_{code}" if code else "http_error"
            if code in (400, 401, 403):
                break
        except Exception as exc:
            last_error = type(exc).__name__

        if attempt < max_retries:
            time.sleep(0.4 * (2 ** attempt))

    latency_ms = int((time.perf_counter() - t0) * 1000)
    if endpoint:
        _log_ai_usage(user_id, provider, status["model"], endpoint, 0, 0, last_error, latency_ms)
    return None, {"used_ai": False, "provider": "deterministic", "model": "local-smart-coach", "reason": last_error}


def embed_texts(texts, timeout=15):
    """
    Generate dense embeddings via configured OpenAI or Gemini API.
    Returns list of float vectors, or None when unconfigured or unavailable.
    """
    status = get_ai_status()
    clean_texts = [str(t or "")[:4000] for t in (texts or []) if str(t or "").strip()]
    if not status["configured"] or not clean_texts:
        return None
    try:
        if status["provider"] == "openai":
            api_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
            base = (os.environ.get("OPENAI_API_BASE") or "https://api.openai.com/v1").rstrip("/")
            model = (os.environ.get("OPENAI_EMBED_MODEL") or _OPENAI_EMBED_MODEL).strip()
            resp = requests.post(
                f"{base}/embeddings",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "input": clean_texts},
                timeout=timeout,
            )
            resp.raise_for_status()
            items = sorted(resp.json().get("data") or [], key=lambda x: x.get("index", 0))
            return [it["embedding"] for it in items if isinstance(it.get("embedding"), list)]
        if status["provider"] == "gemini":
            api_key = _get_gemini_api_key()
            model = (os.environ.get("GEMINI_EMBED_MODEL") or _GEMINI_EMBED_MODEL).strip()
            headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
            payload = {
                "requests": [
                    {"model": f"models/{model}", "content": {"parts": [{"text": t}]}}
                    for t in clean_texts
                ]
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            resp.raise_for_status()
            embs = resp.json().get("embeddings") or []
            return [e["values"] for e in embs if isinstance(e.get("values"), list)]
    except Exception:
        return None
    return None
