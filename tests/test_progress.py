import io

import pytest
from conftest import DIFF, FakeClient, finding

from reviewbot.llm import LLMError
from reviewbot.pipeline import run
from reviewbot.progress import STEPS, Progress


class Terminal(io.StringIO):
    def isatty(self):
        return True

    def lines(self):
        """What stays on screen: the last redraw of each line."""
        return [row.split("\r")[-1].rstrip() for row in self.getvalue().split("\n")[:-1]]


def test_every_step_is_shown_with_its_result(rules):
    screen = Terminal()
    run(DIFF, FakeClient({"findings": [finding()]}), rules, Progress(screen))
    lines = screen.lines()
    assert [line[:8] for line in lines] == [f"ok [{n}/{STEPS}]" for n in range(1, STEPS + 1)]
    assert "1 from fake, $0.0100" in lines[1]
    assert "COMMENTS" in lines[-1]
    assert "looking for defects..." in screen.getvalue()  # drawn before the answer arrived
    assert "\x1b" not in screen.getvalue()


def test_a_failed_step_says_so(rules):
    screen = Terminal()
    with pytest.raises(LLMError):
        run(DIFF, FakeClient(LLMError("down")), rules, Progress(screen))
    assert screen.lines()[-1].startswith("!! [2/5]") and "failed" in screen.lines()[-1]


def test_silent_when_not_on_a_terminal(rules):
    stream = io.StringIO()
    run(DIFF, FakeClient({"findings": []}), rules, Progress(stream))
    assert stream.getvalue() == ""
