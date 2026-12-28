from pathlib import Path

import pytest

from reviewbot.diff import DiffError, decode, parse

SAMPLE = Path(__file__).parent.parent / "sample_diff.txt"


def lines(text):
    return [(x.kind, x.text) for f in parse(text).files for h in f.hunks for x in h.lines]


def test_sample_is_read_in_full_despite_wrong_hunk_headers():
    diff = parse(decode(SAMPLE.read_bytes()))
    assert [f.path for f in diff.files] == ["billing/invoice.py"]
    first, second = diff.files[0].hunks
    assert [x.new_no for x in first.lines if x.kind == "+"] == [14]
    assert [(x.new_no, x.text.strip()) for x in second.lines if "except" in x.text] == [
        (35, "except Exception:")
    ]
    assert second.lines[-1].text == "        return path"
    assert len(diff.warnings) == 2


def test_correct_header_gives_no_warning():
    assert parse("--- a/x\n+++ b/x\n@@ -1,2 +1,2 @@\n a\n-b\n+c\n").warnings == []


def test_changed_lines_that_look_like_file_headers_stay_content():
    text = "--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1,2 @@\n a\n--- old\n+++ new\n"
    assert lines(text) == [(" ", "a"), ("-", "-- old"), ("+", "++ new")]
    assert len(parse(text + "@@ -9 +9 @@\n-x\n+y\n").files) == 1


def test_plain_diff_with_two_files_and_overstated_header():
    text = "--- a/x\n+++ b/x\n@@ -1,9 +1,9 @@\n-a\n+b\n--- a/y\n+++ b/y\n@@ -1 +1 @@\n-c\n+d\n"
    diff = parse(text)
    assert [f.path for f in diff.files] == ["x", "y"]
    assert len(diff.warnings) == 1


def test_new_deleted_renamed_and_binary_files():
    text = (
        "diff --git a/new.py b/new.py\n--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+x\n"
        "diff --git a/old.py b/old.py\n--- a/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
        "diff --git a/a.py b/b.py\nrename from a.py\nrename to b.py\n"
        "diff --git a/my logo.png b/my logo.png\nBinary files a/x and b/x differ\n"
    )
    diff = parse(text)
    assert [f.path for f in diff.files] == ["new.py", "old.py", "b.py", "my logo.png"]
    assert [f.binary for f in diff.files] == [False, False, False, True]
    assert diff.warnings == []


def test_quoted_unicode_path():
    text = '--- "a/t\\303\\240u.py"\n+++ "b/t\\303\\240u.py"\n@@ -1 +1 @@\n-a\n+b\n'
    assert parse(text).files[0].path == "tàu.py"


def test_crlf_missing_newline_marker_and_patch_signature():
    text = "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n\\ No newline at end of file\n-- \n2.5\n"
    text = text.replace("\n", "\r\n")
    assert lines(text) == [("-", "a"), ("+", "b")]


def test_unusual_line_separators_do_not_split_a_line():
    assert lines("--- a/x\n+++ b/x\n@@ -0,0 +1 @@\n+a\x0cb\u2028c\n") == [("+", "a\x0cb\u2028c")]


def test_powershell_utf16_file():
    assert decode("diff --git".encode("utf-16")) == "diff --git"


@pytest.mark.parametrize("text", ["", " \n\n", "hello\nworld\n", "@@ -1 +1 @@\n-a\n+b\n"])
def test_input_that_is_not_a_diff_is_refused(text):
    with pytest.raises(DiffError):
        parse(text)
