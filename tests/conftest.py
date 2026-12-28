import json
from pathlib import Path

import pytest

from reviewbot.llm import Reply
from reviewbot.policy import load

ROOT = Path(__file__).parent.parent


class FakeClient:
    """Plays back a list of answers; an exception in the list is raised.

    A second check the test did not script gets no verdicts.
    """

    mode = "fake"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        if request.role == "verify" and not self.answers:
            return Reply('{"verdicts": []}', "fake", 0.01)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer if isinstance(answer, str) else json.dumps(answer), "fake", 0.01)


@pytest.fixture
def rules():
    return load(ROOT / "policy.toml")


@pytest.fixture(autouse=True)
def no_waiting_and_no_paid_calls(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr("urllib.request.urlopen", refuse)
    monkeypatch.setattr("reviewbot.cli.find_key", lambda env_file: "")
    monkeypatch.setattr("time.sleep", lambda _: None)


def finding(**changes):
    base = {
        "path": "app.py",
        "line": 2,
        "quote": "value = 1 / 0",
        "severity": "medium",
        "category": "bug",
        "reason": "Divides by zero.",
        "suggestion": "Do not.",
    }
    return base | changes


DIFF = "--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,3 @@\n import os\n+value = 1 / 0\n print(1)\n"
