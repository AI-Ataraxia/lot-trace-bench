"""The generated cases must be reproducible from their recorded seeds."""

import filecmp
import json
import re
import subprocess
import sys

import pytest

from conftest import KEYS_DIR, ROOT, input_dir

GENERATED = sorted(p.stem for p in KEYS_DIR.glob("case*.json")
                   if "make_scale_case.py" in json.loads(p.read_text())["method"])


def test_there_are_generated_cases():
    assert len(GENERATED) >= 2


@pytest.mark.parametrize("case", GENERATED)
def test_regenerating_reproduces_committed_files(tmp_path, case):
    method = json.loads((KEYS_DIR / f"{case}.json").read_text())["method"]
    args = re.search(r"make_scale_case\.py (.*?)\. Key", method).group(1).split()
    first_ts = (input_dir(case) / "equipment_status.csv").read_text().splitlines()[1].split(",")[1]
    subprocess.run([sys.executable, "tools/make_scale_case.py", "--case", case, *args,
                    "--date", first_ts[:10], "--root", str(tmp_path)],
                   cwd=ROOT, check=True, capture_output=True)
    for name in ("equipment_status.csv", "equipment_use.csv", "material_transfers.csv"):
        assert filecmp.cmp(tmp_path / "cases" / case / "input" / name, input_dir(case) / name, shallow=False), name
    fresh = json.loads((tmp_path / "answer_keys" / f"{case}.json").read_text())
    committed = json.loads((KEYS_DIR / f"{case}.json").read_text())
    for field in ("fault_windows", "in_scope", "out_of_scope"):
        assert fresh[field] == committed[field], field


@pytest.mark.parametrize("case", GENERATED)
def test_generated_case_has_hand_spot_checks(case):
    notes = json.loads((KEYS_DIR / f"{case}.json").read_text())["hand_check_notes"]
    assert len(notes) >= 3
