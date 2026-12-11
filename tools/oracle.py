"""Independent reference tracer, used to cross-check lottrace and to produce
answer keys for generated cases too large to check by hand.

It shares no code with the lottrace package: its own CSV reading and timestamp
parsing, no SQLite, and a different algorithm. lottrace relaxes every transfer
repeatedly until nothing changes. This walks forward through time once: once
every event up to time T is handled, no later event can give a lot an earlier
exposure, so labels set at or before T are final. Events that share a timestamp
are settled together.

Same scope rules as the README:
- window per tool: FAULT up to the next non-FAULT status, half-open
- a use overlapping a window exposes its lot from max(use start, fault)
- a transfer at or after its source's exposure exposes the destination with
  the source's chain plus the transfer
- per lot: earliest exposure, then shortest chain, then smallest IDs
"""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def _utc(text: str) -> datetime:
    dt = datetime.fromisoformat(text.strip())
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _rows(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def _fmt(dt: datetime | None) -> str | None:
    return None if dt is None else dt.strftime("%Y-%m-%dT%H:%M:%S")


def windows(input_dir: Path) -> list[dict]:
    by_tool = defaultdict(list)
    for r in _rows(input_dir / "equipment_status.csv"):
        by_tool[r["equipment_id"]].append((_utc(r["ts"]), r["event_id"], r["status"]))
    out = []
    for tool, events in by_tool.items():
        fault = None
        for ts, eid, status in sorted(events):
            if status == "FAULT":
                if fault is None:
                    fault = (ts, eid)
            elif fault is not None:
                out.append({"equipment_id": tool, "fault_event_id": fault[1], "start_ts": fault[0],
                            "clear_event_id": eid, "end_ts": ts})
                fault = None
        if fault is not None:
            out.append({"equipment_id": tool, "fault_event_id": fault[1], "start_ts": fault[0],
                        "clear_event_id": None, "end_ts": None})
    out.sort(key=lambda w: (w["equipment_id"], w["start_ts"], w["fault_event_id"]))
    return out


def trace(input_dir: str | Path) -> tuple[dict[str, tuple[str, list[str]]], list[dict]]:
    """Return ({lot: (exposed_at, chain)}, fault windows), times as UTC strings."""
    input_dir = Path(input_dir)
    wins = windows(input_dir)

    # Everything that can happen, bucketed by the instant it happens.
    direct = defaultdict(list)     # t -> [(lot, chain)]
    transfers = defaultdict(list)  # t -> [(from, to, id)]
    for u in _rows(input_dir / "equipment_use.csv"):
        start, end = _utc(u["start_ts"]), _utc(u["end_ts"])
        for w in wins:
            if w["equipment_id"] != u["equipment_id"]:
                continue
            if end > w["start_ts"] and (w["end_ts"] is None or start < w["end_ts"]):
                direct[max(start, w["start_ts"])].append((u["lot_id"], [w["fault_event_id"], u["event_id"]]))
    for t in _rows(input_dir / "material_transfers.csv"):
        transfers[_utc(t["ts"])].append((t["from_lot"], t["to_lot"], t["event_id"]))

    best: dict[str, tuple[datetime, list[str]]] = {}

    def offer(lot, at, chain):
        cur = best.get(lot)
        if cur is None or (at, len(chain), chain) < (cur[0], len(cur[1]), cur[1]):
            best[lot] = (at, chain)
            return True
        return False

    for now in sorted(set(direct) | set(transfers)):
        for lot, chain in direct.get(now, []):
            offer(lot, now, chain)
        # Transfers at this instant may feed each other (A->B and B->C at once).
        pending = transfers.get(now, [])
        changed = True
        while changed:
            changed = False
            for src, dst, eid in pending:
                if src in best and best[src][0] <= now:
                    changed |= offer(dst, now, best[src][1] + [eid])

    exposed = {lot: (_fmt(at), chain) for lot, (at, chain) in sorted(best.items())}
    for w in wins:
        w["start_ts"], w["end_ts"] = _fmt(w["start_ts"]), _fmt(w["end_ts"])
    return exposed, wins


def all_lots(input_dir: str | Path) -> set[str]:
    input_dir = Path(input_dir)
    lots = {u["lot_id"] for u in _rows(input_dir / "equipment_use.csv")}
    for t in _rows(input_dir / "material_transfers.csv"):
        lots |= {t["from_lot"], t["to_lot"]}
    return lots
