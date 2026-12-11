import json
from pathlib import Path

import pytest

from lottrace import trace_case

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = ROOT / "cases"
KEYS_DIR = ROOT / "answer_keys"
CASES = sorted(p.parent.name for p in CASES_DIR.glob("*/input"))


def input_dir(case: str) -> Path:
    return CASES_DIR / case / "input"


def load_key(case: str) -> dict:
    return json.loads((KEYS_DIR / f"{case}.json").read_text())


@pytest.fixture(scope="session")
def traced():
    cache = {}

    def get(case: str):
        if case not in cache:
            cache[case] = trace_case(input_dir(case))
        return cache[case]

    return get
