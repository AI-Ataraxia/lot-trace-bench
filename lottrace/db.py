"""Load the three event CSVs into SQLite.

Every table is keyed by its stable event_id, so duplicate IDs are rejected and
nothing downstream depends on the order rows appear in a file.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime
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
    qty           INTEGER NOT NULL,
    transfer_type TEXT NOT NULL CHECK (transfer_type IN ('SPLIT', 'MERGE')),
    CHECK (from_lot <> to_lot)
);
"""

TABLES = {
    "equipment_status": ("equipment_status.csv", ["event_id", "ts", "equipment_id", "status", "note"], ["ts"]),
    "equipment_use": ("equipment_use.csv", ["event_id", "lot_id", "equipment_id", "start_ts", "end_ts"], ["start_ts", "end_ts"]),
    "material_transfers": ("material_transfers.csv", ["event_id", "ts", "from_lot", "to_lot", "qty", "transfer_type"], ["ts"]),
}


def _normalize_ts(value: str) -> str:
    # Parse then re-emit so lexical comparison in SQL equals time comparison.
    return datetime.fromisoformat(value.strip()).strftime("%Y-%m-%dT%H:%M:%S")


def load_case(input_dir: str | Path, db_path: str = ":memory:") -> sqlite3.Connection:
    input_dir = Path(input_dir)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    for table, (filename, columns, ts_cols) in TABLES.items():
        path = input_dir / filename
        with path.open(newline="") as fh:
            reader = csv.DictReader(fh)
            missing = set(columns) - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"{path}: missing columns {sorted(missing)}")
            rows = []
            for row in reader:
                values = {c: (row[c] or "").strip() for c in columns}
                for c in ts_cols:
                    values[c] = _normalize_ts(values[c])
                rows.append(tuple(values[c] for c in columns))
        placeholders = ", ".join("?" for _ in columns)
        try:
            conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", rows)
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    conn.commit()
    return conn
