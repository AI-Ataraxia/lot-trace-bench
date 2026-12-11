"""Malformed inputs must be refused with an error naming the file and row."""

import json
import subprocess
import sys

import pytest

from conftest import KEYS_DIR, ROOT
from lottrace.db import InputError, _normalize_ts, load_case

INVALID_DIR = ROOT / "invalid_cases"
INVALID_KEY = json.loads((KEYS_DIR / "invalid" / "invalid_cases.json").read_text())["cases"]


def test_every_invalid_case_has_an_expected_error():
    assert sorted(p.name for p in INVALID_DIR.iterdir()) == sorted(INVALID_KEY)


@pytest.mark.parametrize("name", sorted(INVALID_KEY))
def test_loader_rejects(name):
    with pytest.raises(InputError) as exc:
        load_case(INVALID_DIR / name / "input")
    assert INVALID_KEY[name]["error_contains"] in str(exc.value)


@pytest.mark.parametrize("name", sorted(INVALID_KEY))
def test_cli_reports_error_without_traceback(name):
    proc = subprocess.run([sys.executable, "-m", "lottrace", "trace", str(INVALID_DIR / name / "input")],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert proc.stderr.startswith("error: ") and "Traceback" not in proc.stderr


@pytest.mark.parametrize("raw, expected", [
    ("2026-11-03T10:00:00", "2026-11-03T10:00:00"),
    ("2026-11-03 10:00", "2026-11-03T10:00:00"),
    ("2026-11-03T10:00:00Z", "2026-11-03T10:00:00"),
    ("2026-11-03T12:00:00+02:00", "2026-11-03T10:00:00"),
    ("2026-11-02T23:30:00-10:30", "2026-11-03T10:00:00"),
    ("  2026-11-03T10:00:00  ", "2026-11-03T10:00:00"),
])
def test_normalize_ts(raw, expected):
    assert _normalize_ts(raw) == expected
