"""Scope rules for a fault investigation.

1. Fault window: on one piece of equipment, from a FAULT status event up to the
   next non-FAULT status event (CLEARED or UP), half-open [fault, clear). If no
   clearance has happened yet, the window stays open.
2. Direct exposure: an equipment_use interval [start, end) on that equipment
   that overlaps the window. The lot is exposed from max(start, fault).
3. Forward propagation: a material transfer from an exposed lot passes exposure
   to its destination, but only if the transfer happens at or after the moment
   the source was exposed. Exposure flows from parent to child only and never
   back to co-parents, so a clean lot merged into an exposed pool stays clean.

For each in-scope lot the evidence chain is the list of event IDs from the
FAULT status event to that lot: [fault_status, equipment_use, transfer, ...].
When several chains exist, the one chosen is the earliest exposure, then the
shortest chain, then the lexicographically smallest list of IDs. That makes the
output deterministic and independent of the order of CSV rows.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .db import load_case


@dataclass(frozen=True)
class FaultWindow:
    equipment_id: str
    fault_event_id: str
    start_ts: str
    clear_event_id: str | None
    end_ts: str | None  # None = still faulted


@dataclass
class TraceResult:
    windows: list[FaultWindow]
    # lot_id -> (exposed_at, chain of event IDs)
    in_scope: dict[str, tuple[str, list[str]]] = field(default_factory=dict)

    def chains(self) -> dict[str, list[str]]:
        return {lot: list(chain) for lot, (_, chain) in sorted(self.in_scope.items())}


def fault_windows(conn: sqlite3.Connection) -> list[FaultWindow]:
    rows = conn.execute(
        "SELECT event_id, ts, equipment_id, status FROM equipment_status "
        "ORDER BY equipment_id, ts, event_id"
    ).fetchall()
    windows: list[FaultWindow] = []
    open_fault: dict[str, sqlite3.Row] = {}
    for r in rows:
        eq = r["equipment_id"]
        if r["status"] == "FAULT":
            open_fault.setdefault(eq, r)  # a repeat FAULT while faulted extends nothing
        elif eq in open_fault:
            f = open_fault.pop(eq)
            windows.append(FaultWindow(eq, f["event_id"], f["ts"], r["event_id"], r["ts"]))
    for eq, f in open_fault.items():
        windows.append(FaultWindow(eq, f["event_id"], f["ts"], None, None))
    return sorted(windows, key=lambda w: (w.equipment_id, w.start_ts, w.fault_event_id))


def _better(a: tuple[str, list[str]], b: tuple[str, list[str]] | None) -> bool:
    if b is None:
        return True
    return (a[0], len(a[1]), a[1]) < (b[0], len(b[1]), b[1])


def trace(conn: sqlite3.Connection) -> TraceResult:
    windows = fault_windows(conn)
    conn.execute("DROP TABLE IF EXISTS temp.fault_windows")
    conn.execute(
        "CREATE TEMP TABLE fault_windows (equipment_id TEXT, fault_event_id TEXT, start_ts TEXT, end_ts TEXT)"
    )
    conn.executemany(
        "INSERT INTO temp.fault_windows VALUES (?, ?, ?, ?)",
        [(w.equipment_id, w.fault_event_id, w.start_ts, w.end_ts) for w in windows],
    )

    exposed: dict[str, tuple[str, list[str]]] = {}

    hits = conn.execute(
        """
        SELECT u.lot_id, u.event_id AS use_id, w.fault_event_id,
               MAX(u.start_ts, w.start_ts) AS exposed_at
        FROM equipment_use u
        JOIN temp.fault_windows w
          ON w.equipment_id = u.equipment_id
         AND u.end_ts > w.start_ts
         AND (w.end_ts IS NULL OR u.start_ts < w.end_ts)
        """
    ).fetchall()
    for h in hits:
        cand = (h["exposed_at"], [h["fault_event_id"], h["use_id"]])
        if _better(cand, exposed.get(h["lot_id"])):
            exposed[h["lot_id"]] = cand

    transfers = conn.execute(
        "SELECT event_id, ts, from_lot, to_lot FROM material_transfers ORDER BY ts, event_id"
    ).fetchall()
    # Iterate to a fixpoint so same-timestamp chains (A->B and B->C at one ts) resolve
    # whatever order the rows are in.
    # A best chain never visits a lot twice, so it settles within len(transfers) + 1
    # passes (as in Bellman-Ford). Going past that means a cycle is being chased forever.
    changed, passes = True, 0
    while changed:
        passes += 1
        if passes > len(transfers) + 1:
            raise RuntimeError("exposure propagation did not converge; check the chain comparison")
        changed = False
        for t in transfers:
            src = exposed.get(t["from_lot"])
            if src is None or t["ts"] < src[0]:
                continue
            cand = (t["ts"], src[1] + [t["event_id"]])
            if _better(cand, exposed.get(t["to_lot"])):
                exposed[t["to_lot"]] = cand
                changed = True

    return TraceResult(windows=windows, in_scope=dict(sorted(exposed.items())))


def trace_case(input_dir: str | Path) -> TraceResult:
    conn = load_case(input_dir)
    try:
        return trace(conn)
    finally:
        conn.close()
