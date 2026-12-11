"""Load the three event CSVs into SQLite.

Every table is keyed by its stable event_id, so duplicate IDs are rejected and
nothing downstream depends on the order rows appear in a file.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE equipment_status (
    event_id     TEXT PRIMARY KEY,
    ts           TEXT NOT NULL,
    equipment_id TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('UP', 'FAULT', 'CLEARED')),
    note         TEXT
);
CREATE TABLE equipment_use (
    event_id     TEXT PRIMARY KEY,
    lot_id       TEXT NOT NULL,
    equipment_id TEXT NOT NULL,
    start_ts     TEXT NOT NULL,
    end_ts       TEXT NOT NULL,
    CHECK (start_ts < end_ts)
);
CREATE TABLE material_transfers (
    event_id      TEXT PRIMARY KEY,
    ts            TEXT NOT NULL,
    from_lot      TEXT NOT NULL,
    to_lot        TEXT NOT NULL,
    qty           INTEGER NOT NULL CHECK (qty > 0),
    transfer_type TEXT NOT NULL CHECK (transfer_type IN ('SPLIT', 'MERGE')),
    CHECK (from_lot <> to_lot)
);
"""

TABLES = {
    "equipment_status": ("equipment_status.csv", ["event_id", "ts", "equipment_id", "status", "note"], ["ts"]),
    "equipment_use": ("equipment_use.csv", ["event_id", "lot_id", "equipment_id", "start_ts", "end_ts"], ["start_ts", "end_ts"]),
    "material_transfers": ("material_transfers.csv", ["event_id", "ts", "from_lot", "to_lot", "qty", "transfer_type"], ["ts"]),
}


class InputError(ValueError):
    """Raised when a case's CSVs are malformed. The message names file and row."""


def _normalize_ts(value: str) -> str:
    """Return the instant as naive UTC 'YYYY-MM-DDTHH:MM:SS'.

    Accepts any ISO 8601 form Python understands ('T' or space separator,
    optional seconds, 'Z' or +HH:MM offsets). Offsets are converted to UTC;
    timestamps without one are taken to be UTC already. Re-emitting one fixed
    format makes lexical comparison in SQL equal time comparison.
    """
    dt = datetime.fromisoformat(value.strip())
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def load_case(input_dir: str | Path, db_path: str = ":memory:") -> sqlite3.Connection:
    input_dir = Path(input_dir)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    seen_ids: dict[str, str] = {}  # event_id -> file it first appeared in
    try:
        for table, (filename, columns, ts_cols) in TABLES.items():
            path = input_dir / filename
            if not path.is_file():
                raise InputError(f"{filename}: file not found in {input_dir}")
            insert = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})"
            with path.open(newline="") as fh:
                reader = csv.DictReader(fh)
                missing = set(columns) - set(reader.fieldnames or [])
                if missing:
                    raise InputError(f"{filename}: missing columns {sorted(missing)}")
                for line_no, row in enumerate(reader, start=2):
                    values = {c: (row[c] or "").strip() for c in columns}
                    where = f"{filename} line {line_no} ({values['event_id'] or 'no event_id'})"
                    if not values["event_id"]:
                        raise InputError(f"{where}: empty event_id")
                    if values["event_id"] in seen_ids:
                        raise InputError(f"{where}: duplicate event_id, already used in {seen_ids[values['event_id']]}")
                    seen_ids[values["event_id"]] = filename
                    for c in ts_cols:
                        try:
                            values[c] = _normalize_ts(values[c])
                        except ValueError:
                            raise InputError(f"{where}: invalid timestamp in {c}: {values[c]!r}") from None
                    try:
                        conn.execute(insert, tuple(values[c] for c in columns))
                    except sqlite3.IntegrityError as exc:
                        raise InputError(f"{where}: {exc}") from None
        # Two different statuses for one tool at the same instant make the fault
        # window depend on row order or ID order, so refuse them.
        clash = conn.execute(
            "SELECT equipment_id, ts, group_concat(event_id || '=' || status, ', ') AS events "
            "FROM (SELECT * FROM equipment_status ORDER BY event_id) "
            "GROUP BY equipment_id, ts HAVING COUNT(DISTINCT status) > 1 "
            "ORDER BY equipment_id, ts LIMIT 1"
        ).fetchone()
        if clash:
            raise InputError(
                f"equipment_status.csv: conflicting statuses for {clash['equipment_id']} "
                f"at {clash['ts']}: {clash['events']}"
            )
    except Exception:
        conn.close()
        raise
    conn.commit()
    return conn
