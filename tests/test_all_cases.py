"""Checks that apply to every bundled case."""

import csv
import random
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from conftest import CASES, KEYS_DIR, ROOT, input_dir, load_key
from lottrace import trace_case
from lottrace.db import TABLES, load_case
from tools import oracle


def test_every_case_has_a_key_and_every_key_a_case():
    assert len(CASES) >= 5
    assert sorted(p.stem for p in KEYS_DIR.glob("*.json")) == CASES


@pytest.mark.parametrize("case", CASES)
def test_answer_key_is_outside_input_dir(case):
    key_path = (KEYS_DIR / f"{case}.json").resolve()
    assert not key_path.is_relative_to(input_dir(case).resolve())
    assert sorted(p.name for p in input_dir(case).iterdir()) == sorted(f for f, _, _ in TABLES.values())


def test_event_ids_unique_across_all_cases():
    seen = set()
    for case in CASES:
        for filename, _, _ in TABLES.values():
            with (input_dir(case) / filename).open(newline="") as fh:
                ids = [row["event_id"] for row in csv.DictReader(fh)]
            assert len(ids) == len(set(ids)), (case, filename)
            assert not seen & set(ids), (case, filename, seen & set(ids))
            seen |= set(ids)


@pytest.mark.parametrize("case", CASES)
def test_matches_answer_key(case, traced):
    key = load_key(case)
    result = traced(case)
    assert result.chains() == key["in_scope"]
    assert [asdict(w) for w in result.windows] == key["fault_windows"]


@pytest.mark.parametrize("case", CASES)
def test_independent_oracle_agrees_with_key(case):
    key = load_key(case)
    exposed, windows = oracle.trace(input_dir(case))
    assert {lot: chain for lot, (_, chain) in exposed.items()} == key["in_scope"]
    assert windows == key["fault_windows"]


@pytest.mark.parametrize("case", CASES)
def test_chain_prefixes_are_reported_chains(case, traced):
    """A lot's chain extends its source lot's reported chain, all the way back."""
    conn = load_case(input_dir(case))
    chains = traced(case).chains()
    for lot, chain in chains.items():
        for i in range(3, len(chain)):
            t = conn.execute("SELECT from_lot FROM material_transfers WHERE event_id=?", (chain[i],)).fetchone()
            assert chains[t["from_lot"]] == chain[:i], (lot, t["from_lot"])


@pytest.mark.parametrize("case", CASES)
def test_out_of_scope_lots_exist_in_data_and_are_excluded(case, traced):
    key = load_key(case)
    conn = load_case(input_dir(case))
    lots = {r[0] for r in conn.execute(
        "SELECT lot_id FROM equipment_use UNION SELECT from_lot FROM material_transfers "
        "UNION SELECT to_lot FROM material_transfers")}
    assert set(key["in_scope"]) | set(key["out_of_scope"]) == lots, "key must classify every lot"
    assert not set(key["out_of_scope"]) & set(traced(case).in_scope)


@pytest.mark.parametrize("case", CASES)
def test_chains_are_connected_and_time_ordered(case, traced):
    """Each chain is a real path: fault -> overlapping use -> transfers -> lot, no backdating."""
    conn = load_case(input_dir(case))
    for lot, chain in traced(case).chains().items():
        status = conn.execute("SELECT * FROM equipment_status WHERE event_id=?", (chain[0],)).fetchone()
        use = conn.execute("SELECT * FROM equipment_use WHERE event_id=?", (chain[1],)).fetchone()
        assert status["status"] == "FAULT"
        assert use["equipment_id"] == status["equipment_id"]
        assert use["end_ts"] > status["ts"]
        current, t_prev = use["lot_id"], max(use["start_ts"], status["ts"])
        for tid in chain[2:]:
            t = conn.execute("SELECT * FROM material_transfers WHERE event_id=?", (tid,)).fetchone()
            assert t["from_lot"] == current
            assert t["ts"] >= t_prev
            current, t_prev = t["to_lot"], t["ts"]
        assert current == lot


def _write_permuted(src: Path, dst: Path, order) -> None:
    dst.mkdir()
    for filename, _, _ in TABLES.values():
        with (src / filename).open(newline="") as fh:
            header, *rows = list(csv.reader(fh))
        with (dst / filename).open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(order(rows))


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("seed", ["reversed", 0, 1, 2, 3, 4, 5, 6, 7])
def test_row_order_independence(tmp_path, traced, case, seed):
    if seed == "reversed":
        order = lambda rows: rows[::-1]
    else:
        rng = random.Random(seed)
        order = lambda rows: rng.sample(rows, len(rows))
    dst = tmp_path / f"{case}_{seed}"
    _write_permuted(input_dir(case), dst, order)
    shuffled = trace_case(dst)
    assert shuffled.chains() == traced(case).chains()
    assert shuffled.windows == traced(case).windows


@pytest.mark.parametrize("case", CASES)
def test_demo_cli(case):
    key = load_key(case)
    out = subprocess.run([sys.executable, "-m", "lottrace", "demo", "--case", case],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    printed = {}
    for line in out.split("In-scope lots", 1)[1].splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and "->" in parts:
            printed[parts[0]] = [p for p in parts[1:] if p != "->"]
    assert printed == key["in_scope"]


def test_demo_rejects_unknown_case():
    proc = subprocess.run([sys.executable, "-m", "lottrace", "demo", "--case", "nope"],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode != 0 and "unknown case" in proc.stderr
