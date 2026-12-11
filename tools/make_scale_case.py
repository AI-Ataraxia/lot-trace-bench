"""Generate a large synthetic case and its answer key.

    python tools/make_scale_case.py --case case012 --seed 12 --start-lots 60 --max-lots 220

Writes cases/<case>/input/*.csv and answer_keys/<case>.json. The key comes from
tools/oracle.py, an implementation independent of lottrace; lottrace is never
run here. The same seed always produces the same files.

The simulated day: starting lots each run through one to three tools, then are
split, merged into pools, or finished. Children and pools go through tools of
their own. A few tools fault: one cleared, one with a repeat alarm cleared by
UP, one never cleared, one faulting late. Rows are shuffled and event IDs are
handed out in random order, so neither row order nor ID order says anything
about time order.
"""

from __future__ import annotations

import argparse
import csv
import heapq
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import oracle  # noqa: E402

TOOLS = ["ETCH-01", "ETCH-02", "ETCH-03", "DEP-01", "DEP-02", "CMP-01", "CMP-02", "LITH-01", "CLEAN-01"]
# (tool, status, hh:mm, note)
FAULT_PLAN = [
    ("ETCH-02", "FAULT", "09:00", "RF match fault"),
    ("ETCH-02", "CLEARED", "10:30", "match network replaced; qual passed"),
    ("DEP-01", "FAULT", "13:00", "showerhead temperature alarm"),
    ("DEP-01", "FAULT", "13:20", "repeat alarm"),
    ("DEP-01", "UP", "14:00", "heater reset; tool released"),
    ("CMP-02", "FAULT", "17:00", "pad conditioner failure; still down"),
    ("LITH-01", "FAULT", "20:00", "reticle stage error"),
    ("LITH-01", "CLEARED", "20:30", "stage recalibrated; overlay qual passed"),
]
FAULTED = {t for t, _, _, _ in FAULT_PLAN}


def generate(seed: int, start_lots: int, max_lots: int, day: datetime):
    rng = random.Random(seed)
    at = lambda hhmm: day.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]))
    end_of_day = day.replace(hour=23, minute=0)
    step = lambda lo, hi: timedelta(minutes=5 * rng.randint(lo // 5, hi // 5))

    status = [(t, "UP", day.replace(hour=6), "shift start check") for t in TOOLS]
    status += [(t, s, at(hhmm), note) for t, s, hhmm, note in FAULT_PLAN]
    # Routine checks only on tools that never fault, so no stray UP closes a window.
    for t in TOOLS:
        if t not in FAULTED:
            for _ in range(rng.randint(1, 3)):
                status.append((t, "UP", day.replace(hour=rng.randint(7, 21), minute=5 * rng.randint(0, 11)), "routine check"))

    uses, transfers = [], []
    queue = [(day.replace(hour=6) + step(0, 120), f"LOT-{i:03d}") for i in range(1, start_lots + 1)]
    heapq.heapify(queue)
    n_lots, n_pools, waiting = start_lots, 0, []
    children = {}

    def route(lot, t):
        for _ in range(rng.randint(1, 3)):
            t += step(5, 90)
            if t >= end_of_day:
                break
            dur = step(20, 60)
            uses.append((lot, rng.choice(TOOLS), t, t + dur))
            t += dur
        return t

    while queue:
        ready, lot = heapq.heappop(queue)
        done = route(lot, ready)
        if done >= end_of_day - timedelta(hours=1) or n_lots >= max_lots:
            continue
        roll = rng.random()
        if roll < 0.40:
            for _ in range(rng.randint(1, 2)):
                children[lot] = children.get(lot, 0) + 1
                child = f"{lot}.{children[lot]}"
                ts = done + step(10, 40)
                transfers.append((lot, child, ts, rng.randint(2, 12), "SPLIT"))
                heapq.heappush(queue, (ts, child))
                n_lots += 1
        elif roll < 0.70:
            waiting.append((done, lot))
            if len(waiting) >= rng.randint(2, 3):
                n_pools += 1
                pool = f"POOL-{n_pools:03d}"
                ts = max(d for d, _ in waiting) + step(10, 30)
                for _, src in waiting:
                    transfers.append((src, pool, ts, rng.randint(2, 12), "MERGE"))
                heapq.heappush(queue, (ts, pool))
                n_lots += 1
                waiting = []

    def ids(prefix, n, width):
        nums = list(range(1, n + 1))
        rng.shuffle(nums)
        return [f"{prefix}-{x:0{width}d}" for x in nums]

    iso = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%S")
    st_rows = [[i, iso(ts), t, s, note] for i, (t, s, ts, note) in zip(ids("ST", len(status), 4), status)]
    eu_rows = [[i, lot, t, iso(a), iso(b)] for i, (lot, t, a, b) in zip(ids("EU", len(uses), 5), uses)]
    mt_rows = [[i, src, dst, iso(ts), q, k] for i, (src, dst, ts, q, k) in zip(ids("MT", len(transfers), 5), transfers)]
    mt_rows = [[i, ts, src, dst, q, k] for i, src, dst, ts, q, k in mt_rows]
    for rows in (st_rows, eu_rows, mt_rows):
        rng.shuffle(rows)
    return st_rows, eu_rows, mt_rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--start-lots", type=int, default=60)
    ap.add_argument("--max-lots", type=int, default=220)
    ap.add_argument("--date", default="2026-12-08")
    ap.add_argument("--root", type=Path, default=ROOT, help="write cases/ and answer_keys/ under this folder")
    args = ap.parse_args(argv)

    day = datetime.fromisoformat(args.date)
    st_rows, eu_rows, mt_rows = generate(args.seed, args.start_lots, args.max_lots, day)
    # Prefix IDs with the case number so they stay unique across all cases.
    tag = args.case.replace("case", "C")
    for rows in (st_rows, eu_rows, mt_rows):
        for r in rows:
            r[0] = r[0].replace("-", f"-{tag}-", 1)

    in_dir = args.root / "cases" / args.case / "input"
    in_dir.mkdir(parents=True, exist_ok=True)
    for name, header, rows in (
        ("equipment_status.csv", ["event_id", "ts", "equipment_id", "status", "note"], st_rows),
        ("equipment_use.csv", ["event_id", "lot_id", "equipment_id", "start_ts", "end_ts"], eu_rows),
        ("material_transfers.csv", ["event_id", "ts", "from_lot", "to_lot", "qty", "transfer_type"], mt_rows),
    ):
        with (in_dir / name).open("w", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    exposed, wins = oracle.trace(in_dir)
    lots = oracle.all_lots(in_dir)
    key = {
        "case": args.case,
        "input_dir": f"cases/{args.case}/input",
        "method": (
            f"Generated by tools/make_scale_case.py --seed {args.seed} --start-lots {args.start_lots} "
            f"--max-lots {args.max_lots}. Key computed by tools/oracle.py (independent of lottrace); "
            "too large to check fully by hand, see hand_check_notes for spot checks."
        ),
        "focus": f"scale: {len(lots)} lots, {len(eu_rows)} uses, {len(mt_rows)} transfers, {len(wins)} fault windows",
        "fault_windows": wins,
        "in_scope": {lot: chain for lot, (_, chain) in exposed.items()},
        "out_of_scope": {lot: "no time-respecting path from any fault window" for lot in sorted(lots - set(exposed))},
        "hand_check_notes": [],
    }
    key_path = args.root / "answer_keys" / f"{args.case}.json"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():  # keep spot checks written by hand on regeneration
        key["hand_check_notes"] = json.loads(key_path.read_text()).get("hand_check_notes", [])
    key_path.write_text(json.dumps(key, indent=2) + "\n")
    depth = max((len(c) for c in key["in_scope"].values()), default=0)
    print(f"{args.case}: {len(lots)} lots, {len(exposed)} in scope, {len(eu_rows)} uses, "
          f"{len(mt_rows)} transfers, longest chain {depth}")


if __name__ == "__main__":
    main()
