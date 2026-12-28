import http.client
import io
import json
import urllib.error
from email.message import Message

import pytest

from reviewbot.llm import LLMError, Request, TransientError
from reviewbot.openrouter import OpenRouterClient, find_key
from reviewbot.schema import Review

KEY = "test-key-value"
REQUEST = Request("review", "diff", "system", "user", Review)
CLIENT = OpenRouterClient(KEY, {"review": ["a/one", "a/two"], "verify": ["b/one"]})


@pytest.fixture
def server(monkeypatch):
    """Answer the next call with a dict (HTTP 200), a (status, headers) pair or an exception."""
    sent = []

    def answer_with(answer):
        def urlopen(request, timeout):
            sent.append(json.loads(request.data))
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, tuple):
                status, headers = answer
                message = Message()
                for name, value in headers.items():
                    message[name] = value
                body = io.BytesIO(b'{"error": {"message": "nope"}}')
                raise urllib.error.HTTPError(request.full_url, status, "bad", message, body)
            return io.BytesIO(json.dumps(answer).encode())

        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        return sent

    return answer_with


def ok(**changes):
    choice = {"finish_reason": "stop", "message": {"content": '{"findings": []}'}} | changes
    return {"model": "a/two", "usage": {"cost": 0.02}, "choices": [choice]}


def test_request_and_reply(server):
    sent = server(ok())
    reply = CLIENT.complete(REQUEST)
    assert (reply.text, reply.model, reply.cost) == ('{"findings": []}', "a/two", 0.02)
    assert sent[0]["models"] == ["a/one", "a/two"]
    assert sent[0]["provider"] == {"require_parameters": True, "data_collection": "deny"}
    assert sent[0]["response_format"]["json_schema"]["strict"] is True


def test_missing_cost_is_unknown_not_zero(server):
    server(ok() | {"usage": {}})
    assert CLIENT.complete(REQUEST).cost is None


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_busy_server_is_worth_a_retry(server, status):
    server((status, {"Retry-After": "7"}))
    with pytest.raises(TransientError) as caught:
        CLIENT.complete(REQUEST)
    assert caught.value.wait == 7


@pytest.mark.parametrize("status", [400, 401, 402, 403])
def test_our_own_mistakes_are_not_retried_and_do_not_leak_the_key(server, status):
    server((status, {}))
    with pytest.raises(LLMError) as caught:
        CLIENT.complete(REQUEST)
    assert not isinstance(caught.value, TransientError)
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    "answer",
    [
        {"error": {"code": 400, "message": "error inside HTTP 200"}},
        ok(finish_reason="length"),
        ok(finish_reason="content_filter"),
        ok(message={"content": None}),
        ok(error={"code": 400, "message": "broke halfway"}),
        {"choices": []},
    ],
)
def test_incomplete_answers_are_errors(server, answer):
    server(answer)
    with pytest.raises(LLMError):
        CLIENT.complete(REQUEST)


@pytest.mark.parametrize(
    "problem",
    [TimeoutError("slow"), urllib.error.URLError("offline"), http.client.IncompleteRead(b"")],
)
def test_network_problems_are_transient(server, problem):
    server(problem)
    with pytest.raises(TransientError):
        CLIENT.complete(REQUEST)


def test_key_lookup(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# note\nOPENROUTER_API_KEY="from-file"\n', encoding="utf-8")
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-environment")
    assert find_key(env) == "from-environment"
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert find_key(env) == "from-file"
    assert find_key(tmp_path / "missing") == ""


def test_credit_held_by_running_calls_is_worth_a_retry(server):
    server({"error": {"code": 402, "message": "exceeds credits given your in-flight requests"}})
    with pytest.raises(TransientError) as caught:
        CLIENT.complete(REQUEST)
    assert caught.value.wait == 10


def test_a_cut_off_answer_still_reports_what_it_cost(server):
    server(ok(finish_reason="length"))
    with pytest.raises(LLMError) as caught:
        CLIENT.complete(REQUEST)
    assert caught.value.billed.cost == 0.02


def test_env_file_written_by_powershell(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=abc\n", encoding="utf-16")
    assert find_key(tmp_path / ".env") == "abc"
