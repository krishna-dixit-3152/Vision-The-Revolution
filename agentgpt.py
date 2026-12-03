import os
from openai import OpenAI

# Paste your OpenAI API key below (or set the OPENAI_API_KEY environment variable)
API_KEY = ""
DEFAULT_MODEL = "gpt-6-luna"

DEFAULT_SYSTEM_INSTRUCTION = (
    "You are an accurate, thorough AI analyst. Follow instructions strictly, "
    "ground every conclusion in provided data without fabricating facts, and "
    "produce clean, well-structured outputs."
)

_client = None


def _get_client():
    """Initializes and caches the OpenAI client safely."""
    global _client
    if _client is not None:
        return _client

    key = (API_KEY or os.getenv("OPENAI_API_KEY", "")).strip()
    if not key:
        raise ValueError(
            "OpenAI API key is missing. Set API_KEY in agentgpt.py or the OPENAI_API_KEY environment variable."
        )
    _client = OpenAI(api_key=key)
    return _client


def ans(prompt, instructions=None, model=DEFAULT_MODEL, store=True):
    """
    Reusable OpenAI Responses API helper (`gpt-6-luna`).
    Can be called from any module via:
        import agentgpt
        reply = agentgpt.ans("your prompt")
    """
    if not prompt or not str(prompt).strip():
        return ""

    try:
        client = _get_client()
        sys_instruction = (
            instructions.strip()
            if isinstance(instructions, str) and instructions.strip()
            else DEFAULT_SYSTEM_INSTRUCTION
        )

        response = client.responses.create(
            model=model,
            instructions=sys_instruction,
            input=str(prompt),
            store=store,
        )

        text = getattr(response, "output_text", None)
        if text and text.strip():
            return text.strip()

        # Fallback extraction if output_text is empty
        parts = []
        for item in getattr(response, "output", []) or []:
            for content in getattr(item, "content", []) or []:
                chunk = getattr(content, "text", None)
                if chunk:
                    parts.append(chunk)
        return "\n".join(parts).strip()

    except Exception as e:
        print(f"OpenAI ({model}) Error:", e)
        return f"OpenAI API Error: {e}"