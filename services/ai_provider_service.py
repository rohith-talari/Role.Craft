"""
AIProviderService — Clean provider-independent facade over ai_client,
exposing status, structured JSON generation, embeddings, rate limiting,
and privacy-safe usage metrics.
"""

from db import get_connection, init_db
from services.ai_client import check_rate_limit, embed_texts, generate_chat_json, generate_json, get_ai_status


class AIProviderService:
    """Facade used by RoleCraft AI 2.0 intelligence services."""

    @staticmethod
    def status():
        return get_ai_status()

    @staticmethod
    def check_rate(key, limit=None):
        return check_rate_limit(key, limit=limit)

    @staticmethod
    def complete_json(system_prompt, user_prompt, validator=None, user_id=None, endpoint="", timeout=20):
        return generate_json(
            system_prompt,
            user_prompt,
            validator=validator,
            user_id=user_id,
            endpoint=endpoint,
            timeout=timeout,
        )

    @staticmethod
    def chat_json(system_prompt, messages, validator=None, user_id=None, endpoint="", timeout=25, temperature=0.45):
        return generate_chat_json(
            system_prompt,
            messages,
            validator=validator,
            user_id=user_id,
            endpoint=endpoint,
            timeout=timeout,
            temperature=temperature,
        )

    @staticmethod
    def embeddings(texts):
        return embed_texts(texts)

    @staticmethod
    def get_usage_summary(user_id=None, limit=25):
        init_db()
        with get_connection(readonly=True) as conn:
            if user_id:
                totals = conn.execute(
                    """
                    SELECT COUNT(*) AS calls,
                           COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                           COALESCE(SUM(completion_tokens), 0) AS completion_tokens
                    FROM ai_usage WHERE user_id = ?
                    """,
                    (int(user_id),),
                ).fetchone()
                recent = conn.execute(
                    """
                    SELECT provider, model, endpoint, prompt_tokens, completion_tokens, status, latency_ms, created_at
                    FROM ai_usage WHERE user_id = ? ORDER BY id DESC LIMIT ?
                    """,
                    (int(user_id), int(limit)),
                ).fetchall()
            else:
                totals = conn.execute(
                    """
                    SELECT COUNT(*) AS calls,
                           COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                           COALESCE(SUM(completion_tokens), 0) AS completion_tokens
                    FROM ai_usage
                    """
                ).fetchone()
                recent = conn.execute(
                    """
                    SELECT provider, model, endpoint, prompt_tokens, completion_tokens, status, latency_ms, created_at
                    FROM ai_usage ORDER BY id DESC LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
        return {
            "status": get_ai_status(),
            "totals": {
                "calls": int(totals["calls"] or 0),
                "prompt_tokens": int(totals["prompt_tokens"] or 0),
                "completion_tokens": int(totals["completion_tokens"] or 0),
            },
            "recent": [dict(r) for r in recent],
        }
