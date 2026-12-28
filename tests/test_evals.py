import importlib.util

import pytest
from conftest import ROOT, FakeClient, finding

from reviewbot.diff import decode, parse
from reviewbot.llm import ReplayClient

spec = importlib.util.spec_from_file_location("evals_run", ROOT / "evals" / "run.py")
evals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evals)
CASES = {case["name"]: case for case in evals.load_cases()}


def test_scoring_the_recorded_sample(rules):
    result = evals.run_case(CASES["sample"], ReplayClient(ROOT / "recordings"), rules)
    assert result["missed"] == []
    assert [o["where"] for o in result["other"]] == ["billing/invoice.py:14"]  # the planted misread
    assert result["dropped"] == 1


def test_finding_nothing_scores_as_missing_everything(rules):
    result = evals.run_case(CASES["access"], FakeClient({"findings": []}), rules)
    assert result["found"] == [] and len(result["missed"]) == 2


def test_right_line_with_the_wrong_complaint_does_not_count(rules):
    wrong = finding(
        path="api/vessels.py",
        line=27,
        quote="SELECT * FROM vessels",
        reason="Slow.",
        suggestion="x",
    )
    result = evals.run_case(CASES["injection"], FakeClient({"findings": [wrong]}), rules)
    assert result["missed"] == ["sql-injection"] and len(result["other"]) == 1


@pytest.mark.parametrize("case", CASES.values(), ids=lambda c: c["name"])
def test_planted_defects_point_at_real_lines(case):
    diff = parse(decode((ROOT / "evals" / case["diff"]).read_bytes()))
    numbers = {
        n for f in diff.files for h in f.hunks for x in h.lines for n in (x.old_no, x.new_no) if n
    }
    for defect in case["defects"]:
        assert set(defect["lines"]) <= numbers
    if case["diff"].startswith("cases/"):
        assert diff.warnings == []
