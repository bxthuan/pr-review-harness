"""The live model client. OpenRouter gives one key and one format for many vendors."""

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .diff import decode
from .llm import LLMError, Reply, Request, TransientError

URL = "https://openrouter.ai/api/v1/chat/completions"
KEY_NAME = "OPENROUTER_API_KEY"
TIMEOUT_SECONDS = 180
# Includes hidden reasoning. OpenRouter also reserves this much credit while a call runs.
MAX_TOKENS = 8_000
TRANSIENT = {408, 429, 500, 502, 503, 504, 524, 529}


def find_key(env_file: Path) -> str:
    """Return the key from the environment, else from .env, else an empty string."""
    if key := os.environ.get(KEY_NAME, "").strip():
        return key
    if env_file.exists():
        for row in decode(env_file.read_bytes()).splitlines():
            name, _, value = row.partition("=")
            if name.strip() == KEY_NAME:
                return value.strip().strip("\"'")
    return ""


class OpenRouterClient:
    mode = "live"

    def __init__(self, key: str, models: dict[str, list[str]]) -> None:
        self._key = key
        self.models = models

    def complete(self, request: Request) -> Reply:
        payload = {
            "models": self.models[request.role],  # tried in order
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "max_tokens": MAX_TOKENS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.role,
                    "strict": True,
                    "schema": request.schema.model_json_schema(),
                },
            },
            # Only providers that enforce the schema and do not keep the code we send.
            "provider": {"require_parameters": True, "data_collection": "deny"},
        }
        started = time.monotonic()
        body = self._post(payload)
        seconds = time.monotonic() - started

        cost = (body.get("usage") or {}).get("cost")
        if error := body.get("error"):  # can arrive with HTTP 200
            raise _error(error.get("code"), error.get("message"))
        choice = (body.get("choices") or [{}])[0]
        reason = choice.get("finish_reason")
        text = (choice.get("message") or {}).get("content")
        reply = Reply(text or "", body.get("model", "unknown"), cost, seconds)
        if error := choice.get("error"):
            raise _error(error.get("code"), error.get("message"), billed=reply)
        if reason != "stop" or not text:
            message = f"{request.role} answer is incomplete (finish_reason: {reason})"
            raise LLMError(message, billed=reply)
        return reply

    def _post(self, payload: dict) -> dict:
        request = urllib.request.Request(
            URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read())["error"]["message"]
            except (ValueError, KeyError, TypeError, OSError):
                message = error.reason
            raise _error(error.code, message, error.headers.get("Retry-After")) from None
        except urllib.error.URLError as error:  # never connected, so never charged
            raise TransientError(f"OpenRouter could not be reached: {error}") from None
        except (OSError, ValueError, http.client.HTTPException) as error:
            # Timeout or truncated body: the model may have run, so the cost is unknown.
            message = f"OpenRouter did not finish answering: {error!r}"
            raise TransientError(message, billed=Reply("", "unknown")) from None


def _error(code, message, retry_after: str | None = None, billed: Reply | None = None) -> LLMError:
    text = f"OpenRouter error {code}: {str(message)[:300]}"
    # This 402 means credit is held by calls still running, not that it ran out.
    held = code == 402 and "in-flight" in text
    if code not in TRANSIENT and not held:
        return LLMError(text, billed)
    wait = float(retry_after) if (retry_after or "").isdigit() else 10 * held
    return TransientError(text, wait, billed)
