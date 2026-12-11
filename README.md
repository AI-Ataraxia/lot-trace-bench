# lot-trace-bench

A small benchmark for fault traceability. An equipment fault occurs, and the
question is which lots are in scope and which event IDs prove it. The data is
fully synthetic. It is loaded into SQLite and traced with the Python standard
library only.

## Quick start

```bash
python -m lottrace demo                  # case001, human-readable
python -m lottrace demo --case case004   # any bundled case
python -m lottrace demo --json           # machine-readable
python -m lottrace list                  # bundled cases
python -m lottrace trace path/to/input_dir
python -m pytest                         # needs pytest
```

Demo output:

```
Fault windows:
  ETCH-07: 2026-03-02T10:15:00 (ST-0002) -> 2026-03-02T14:30:00 (ST-0003)

In-scope lots (4):
  LOT-A    ST-0002 -> EU-0002
  LOT-A1   ST-0002 -> EU-0002 -> MT-0001
  LOT-A2   ST-0002 -> EU-0002 -> MT-0002
  POOL-P   ST-0002 -> EU-0002 -> MT-0002 -> MT-0003
```

## Layout

```
cases/caseNNN/input/        <- the only thing an agent under test should see
  equipment_status.csv      event_id, ts, equipment_id, status (UP|FAULT|CLEARED), note
  equipment_use.csv         event_id, lot_id, equipment_id, start_ts, end_ts
  material_transfers.csv    event_id, ts, from_lot, to_lot, qty, transfer_type (SPLIT|MERGE)
answer_keys/caseNNN.json    hand-checked expected answer (kept outside input/)
lottrace/                   reference tracer (db.py loads CSVs into SQLite, trace.py applies the rules)
tests/test_all_cases.py     generic checks run on every case
tests/test_case001.py       case001 traps
tests/test_scenarios.py     case002-case005 traps
```

Event IDs (`ST-`, `EU-`, `MT-`) are stable and unique across all three files
and across all cases (case001 uses `x-00NN`, case002 `x-01NN`, and so on).
Each one is the primary key of its SQLite table.

## Scope rules

1. **Fault window.** On one piece of equipment, the window runs from a `FAULT`
   status event to the next `CLEARED`/`UP` event, half-open: `[fault, clear)`.
   With no clearance the window stays open.
2. **Direct exposure.** A use `[start, end)` on that equipment that overlaps the
   window exposes the lot from `max(start, fault)`. A repeat `FAULT` while
   already faulted does not start a new window; chains cite the first alarm.
3. **Forward propagation.** A transfer out of an exposed lot exposes its
   destination, if the transfer happens at or after the source was exposed
   (so a relay A->B->C at a single timestamp carries exposure all the way).
   Exposure never flows backward, so the clean co-parent of a pool stays clean.
4. **Evidence chain.** `[fault status, use, transfer, ...]`. When several chains
   exist, the tracer picks the earliest exposure, then the shortest chain, then
   the lexicographically smallest list of IDs. The answer therefore does not
   depend on row order.

## Cases

Every key gives in-scope chains, the fault windows, and a reason for each
out-of-scope lot. Every lot in the data is classified.

| Case | Focus | In scope | Traps (out of scope) |
|---|---|---|---|
| case001 | fault, split, pool with clean co-parent, post-clearance use | LOT-A, LOT-A1, LOT-A2, POOL-P | LOT-C clean co-parent (ran on the tool *before* the fault); LOT-L ran after clearance; LOT-L1 |
| case002 | uncleared fault, repeat alarm, `UP` as clearance, boundaries | LOT-E, LOT-E1, LOT-F (runs hours later, tool still faulted), LOT-H (overlaps release) | LOT-D ends exactly at fault start; LOT-G starts exactly at release; LOT-G1 |
| case003 | transfers made before exposure | LOT-M, POOL-Q, LOT-Q1 | LOT-M0 split off before LOT-M ran on the tool; LOT-Q0 split from the pool before LOT-M was merged in |
| case004 | two tools, two windows on one tool, double exposure | LOT-R (earliest of two exposures), LOT-S (starts exactly at fault), LOT-U (second window), POOL-V (via first arrival, not earliest parent), LOT-V1 | LOT-T ran in the gap between windows and is a clean co-parent |
| case005 | same-timestamp relay with IDs against data flow; tie-break | LOT-W, LOT-X1, LOT-X2, POOL-Y (shorter of two equal-time chains) | LOT-Z clean co-parent; LOT-Z0 |

## Tests

Run on every case (`tests/test_all_cases.py`):
- output matches the answer key (chains and fault windows)
- the key classifies every lot in the data, and no out-of-scope lot is reported
- every chain is a connected, time-ordered path in the data
- row-order independence: every CSV reversed and shuffled with 8 seeds gives identical output
- answer keys are not under `input/`; event IDs are unique across all cases
- `python -m lottrace demo --case ...` prints each expected chain

Targeted tests cover each case's traps (`test_case001.py`, `test_scenarios.py`).
Each scope rule was checked by breaking it in a copy of the tracer and confirming
the suite fails.

## Adding a case

1. Create `cases/caseNNN/input/` with the three CSVs, using fresh event IDs.
2. Work out the answer by hand and write `answer_keys/caseNNN.json` (same shape
   as the existing keys: `fault_windows`, `in_scope`, `out_of_scope` with a
   reason for every lot, `hand_check_notes`).
3. Run `python -m pytest`. Generic tests pick the case up automatically. Add a
   targeted test for its trap. If the tracer disagrees with your key, recheck
   the key before changing the code.

## Possible further cases

Lots that re-enter a faulted tool after a merge, long multi-generation
genealogies, faults on tools that sit downstream of an already exposed lot,
and malformed input (duplicate IDs, bad timestamps, `end <= start`), which the
loader already rejects but no case exercises yet.
