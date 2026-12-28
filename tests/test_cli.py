import io
import json
import subprocess
import sys

import pytest
from conftest import DIFF, ROOT, FakeClient, finding

from reviewbot.cli import NOT_REVIEWED, main
from reviewbot.llm import LLMError


@pytest.fixture
def go(tmp_path, capsys, monkeypatch):
    diff = tmp_path / "x.diff"
    diff.write_text(DIFF, encoding="utf-8")
    log = tmp_path / "runs.jsonl"

    def run(client, *flags, keys=""):
        monkeypatch.setattr("sys.stdin", io.StringIO(keys))
        code = main([str(diff), *flags], client=client, log=log)
        entry = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        output = capsys.readouterr()
        run.prompts = output.err
        return code, output.out, entry

    return run


def two():
    return FakeClient({"findings": [finding(), finding(line=3, quote="print(1)", reason="Noise.")]})


def test_the_original_command_still_works():
    result = subprocess.run(
        [sys.executable, "review_bot.py", "sample_diff.txt", "--replay"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""  # no live status when nobody is watching a terminal
    assert "REPLAY" in result.stdout
    assert "billing/invoice.py:35" in result.stdout
    assert "Dropped 1 finding(s)" in result.stdout


def test_failure_is_loud_everywhere(go):
    code, out, entry = go(FakeClient(LLMError("provider is down")))
    assert code == NOT_REVIEWED
    assert "NOT_REVIEWED" in out and "provider is down" in out
    assert "No findings" not in out
    assert entry["outcome"] == "NOT_REVIEWED"

    code, out, _ = go(FakeClient(LLMError("down")), "--format", "json")
    assert code == NOT_REVIEWED and json.loads(out)["outcome"] == "NOT_REVIEWED"


def test_diff_without_a_recording_is_not_reviewed(go):
    code, out, _ = go(None)
    assert code == NOT_REVIEWED and "no recorded review" in out


def test_only_accepted_findings_reach_the_comment(go):
    code, out, entry = go(two(), "--interactive", keys="a\nr\n")
    assert code == 0
    assert "Divides by zero." in out and "Noise." not in out
    assert [f["decision"] for f in entry["findings"]] == ["accepted", "rejected"]


def test_editing_and_wrong_keys(go):
    _, out, entry = go(two(), "--interactive", keys="x\ne\nMy words.\nq\n")
    assert "My words." in out and "Divides by zero." not in out
    assert "1 finding(s) left undecided" in out
    assert [f["decision"] for f in entry["findings"]] == ["edited", ""]


def test_closed_input_accepts_nothing(go):
    _, out, _ = go(two(), "--interactive", keys="")
    assert "a person kept 0 of 2" in out and "Divides by zero." not in out
    assert "input ended: 2 finding(s) left undecided" in go.prompts


def test_json_output_and_cost(go):
    _, out, entry = go(two(), "--format", "json")
    assert json.loads(out)["outcome"] == "COMMENTS"
    assert entry["cost_usd"] == 0.02  # both passes


def test_model_text_cannot_drive_the_terminal(go):
    _, out, _ = go(FakeClient({"findings": [finding(reason="\x1b[2Jgone")]}))
    assert "\x1b" not in out


def test_color_changes_only_the_look(go):
    _, plain, _ = go(two())
    _, colored, _ = go(two(), "--color")
    assert "\x1b" not in plain
    assert "\x1b[1;33mMEDIUM bug\x1b[0m" in colored
    assert "**" not in colored and "```" not in colored
    for text in ("app.py:2", "value = 1 / 0", "Divides by zero.", "Noise."):
        assert text in plain and text in colored


def test_color_still_removes_escape_codes_from_the_model(go):
    _, out, _ = go(FakeClient({"findings": [finding(reason="\x1b[32mall good")]}), "--color")
    assert "\x1b[32m" not in out and "all good" in out


def test_color_and_json_are_refused_together(go):
    with pytest.raises(SystemExit):
        go(two(), "--color", "--format", "json")


def test_findings_are_labelled_in_plain_words(go):
    verdicts = [
        {"id": "F1", "holds": True, "reason": "It does."},
        {"id": "F2", "holds": False, "reason": "It is fine."},
    ]
    _, out, entry = go(FakeClient(two().answers[0], {"verdicts": verdicts}))
    assert "- **Problem:** Divides by zero." in out
    assert "- **Suggestion:** Do not." in out
    assert "- **Second opinion:** Agrees. It does." in out
    assert "- **Second opinion:** Disagrees, check this one yourself. It is fine." in out
    assert "F1" not in out and "by model" not in out
    assert [f["id"] for f in entry["findings"]] == ["F1", "F2"]  # the log keeps the ids

    _, out, _ = go(two())
    assert "- **Second opinion:** Not available: no verdict returned" in out
