import pytest
from conftest import ROOT

from reviewbot.__main__ import main
from reviewbot.diff import parse
from reviewbot.intake import prepare
from reviewbot.redact import Redactor

SAMPLE = ROOT / "sample_diff.txt"
LIMIT = 60_000

# Built from parts so secret scanners do not flag this file.
GITHUB = "ghp_" + "a1B2" * 9
AWS = "AKIA" + "ABCDEFGH12345678"
OPENROUTER = "sk-or-v1-" + "0f" * 32


def added(path, *rows):
    body = "".join(f"+{row}\n" for row in rows)
    header = f"diff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n"
    return f"{header}@@ -0,0 +1,{len(rows)} @@\n{body}"


@pytest.mark.parametrize(
    ("line", "secret"),
    [
        (f"x = '{GITHUB}'", GITHUB),
        (f"# {AWS}", AWS),
        (f"key: {OPENROUTER}", OPENROUTER),
        ('password = "hunter2!"', "hunter2!"),
        ('{"api_key": "abc123xyz"}', "abc123xyz"),
        ("DB_PASSWORD=correcthorse", "correcthorse"),
        ("postgres://app:s3cr3tpw@db/x", "s3cr3tpw"),
        ("Authorization: Bearer abcdef1234567890abcd", "abcdef1234567890abcd"),
    ],
)
def test_secrets_never_reach_the_model(line, secret):
    intake = prepare(parse(added("a.py", line)), LIMIT)
    assert secret not in intake.text
    assert "[REDACTED:" in intake.text
    assert intake.redactions == 1


@pytest.mark.parametrize(
    "line",
    [
        "token = request.headers.get('X-Token')",
        "API_KEY=os.getenv('API_KEY')",
        "def reset_password(self, user):",
        "https://example.com/a:b",
    ],
)
def test_ordinary_code_is_left_alone(line):
    assert Redactor().line(line) == line


def test_private_key_block_is_masked_but_later_hunks_are_not():
    key = ["-----BEGIN RSA PRIVATE " + "KEY-----", "MIIEowIBAAKC"]
    intake = prepare(parse(added("k.pem", *key) + "@@ -9,0 +9 @@\n+visible = 1\n"), LIMIT)
    assert "MIIEow" not in intake.text
    assert "visible = 1" in intake.text


def test_files_left_out_are_named_with_the_reason():
    text = added("yarn.lock", "x") + added("big.py", "y" * 500) + added("ok.py", "z = 1")
    intake = prepare(parse(text), max_chars=100)
    assert [f.path for f in intake.files] == ["ok.py"]
    assert [(s.path, s.reason) for s in intake.skipped] == [
        ("yarn.lock", "generated"),
        ("big.py", "too large"),
    ]


def test_inspect_command(capsys, tmp_path):
    assert main(["inspect", str(SAMPLE)]) == 0
    assert "   14 +         return subtotal * (1 + self.tax_rate)" in capsys.readouterr().out
    assert main(["inspect", str(tmp_path / "missing.txt")]) == 2


@pytest.mark.parametrize(("path", "limit"), [("dist/app.js", LIMIT), ("big.py", 5)])
def test_secret_in_a_skipped_file_is_still_reported(path, limit):
    intake = prepare(parse(added(path, 'password = "hunter2!"')), limit)
    assert intake.files == []
    assert [secret[:2] for secret in intake.added_secrets] == [(path, 1)]
    assert intake.redactions == 0  # counts only what was masked in text the model sees


def test_inspect_uses_the_limit_from_the_policy(capsys, tmp_path):
    policy = tmp_path / "policy.toml"
    text = (ROOT / "policy.toml").read_text(encoding="utf-8")
    policy.write_text(text.replace("max_diff_chars = 60000", "max_diff_chars = 5"), "utf-8")
    assert main(["inspect", str(SAMPLE), "--policy", str(policy)]) == 0
    assert "billing/invoice.py (too large)" in capsys.readouterr().out
