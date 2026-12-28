"""Talking to a model: one small interface, retries, and schema enforcement."""

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

BACKOFF_SECONDS = (1, 4)
MAX_WAIT_SECONDS = 30
T = TypeVar("T", bound=BaseModel)


@dataclass
class Reply:
    text: str
    model: str
    cost: float | None = None  # None means unknown, which is not the same as free
    seconds: float = 0


class LLMError(Exception):
    """No usable answer. The run must end as NOT_REVIEWED."""

    def __init__(self, message: str, billed: Reply | None = None) -> None:
        super().__init__(message)
        self.billed = billed  # the call that failed, if it may have been charged
        self.replies: list[Reply] = []


class TransientError(LLMError):
    """Timeout, rate limit or server error: worth another try."""

    def __init__(self, message: str, wait: float = 0, billed: Reply | None = None) -> None:
        super().__init__(message, billed)
        self.wait = wait  # what the server asked for, in seconds


@dataclass
class Request:
    role: str  # "review" or "verify"
    diff: str
    system: str
    user: str
    schema: type[BaseModel]


class Client(Protocol):
    mode: str

    def complete(self, request: Request) -> Reply: ...


class ReplayClient:
    """Answers from recordings/, so the pipeline runs without a key or a network."""

    mode = "replay"

    def __init__(self, folder: Path) -> None:
        self.recordings = {}
        for path in sorted(folder.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.recordings[data["diff_id"]] = data
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise LLMError(f"recording {path.name} is unusable: {error!r}") from error

    def complete(self, request: Request) -> Reply:
        recording = self.recordings.get(diff_id(request.diff))
        if recording is None or request.role not in recording:
            raise LLMError(f"no recorded {request.role} answer for diff {diff_id(request.diff)}")
        return Reply(json.dumps(recording[request.role]), f"recording ({recording['source']})")


def diff_id(diff: str) -> str:
    return hashlib.sha256(diff.encode("utf-8")).hexdigest()[:12]


def ask(client: Client, request: Request, schema: type[T], replies: list[Reply]) -> T:
    """Return a validated answer or raise LLMError. Each reply is kept, including bad ones."""
    user = request.user
    error = ""
    for _ in range(2):
        attempt = Request(request.role, request.diff, request.system, user, request.schema)
        reply = _complete(client, attempt, replies)
        try:
            return schema.model_validate_json(reply.text)
        except ValidationError as invalid:
            error = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'output'}: {e['msg']}"
                for e in invalid.errors()[:5]
            )
            user = (
                f"{request.user}\n\nYour previous answer was rejected: {error}\n"
                "Answer again with JSON that matches the schema."
            )
    raise LLMError(f"{request.role} output did not match the schema twice ({error})")


def _complete(client: Client, request: Request, replies: list[Reply]) -> Reply:
    for delay in (*BACKOFF_SECONDS, None):
        try:
            reply = client.complete(request)
        except LLMError as error:
            if error.billed:
                replies.append(error.billed)
            if delay is None or not isinstance(error, TransientError):
                raise
            time.sleep(min(max(delay, error.wait), MAX_WAIT_SECONDS))
        else:
            replies.append(reply)
            return reply
    raise AssertionError("unreachable")
