from __future__ import annotations

import argparse
import json
from pathlib import Path

import sys

from .db import InputError
from .trace import TraceResult, trace_case

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = ROOT / "cases"
DEFAULT_CASE = "case001"


def available_cases() -> list[str]:
    return sorted(p.parent.name for p in CASES_DIR.glob("*/input") if p.is_dir())


def format_result(result: TraceResult) -> str:
    lines = ["Fault windows:"]
    for w in result.windows:
        end = f"{w.end_ts} ({w.clear_event_id})" if w.end_ts else "open (not cleared)"
        lines.append(f"  {w.equipment_id}: {w.start_ts} ({w.fault_event_id}) -> {end}")
    lines.append("")
    lines.append(f"In-scope lots ({len(result.in_scope)}):")
    width = max((len(lot) for lot in result.in_scope), default=0)
    for lot, chain in result.chains().items():
        lines.append(f"  {lot:<{width}}  {' -> '.join(chain)}")
    return "\n".join(lines)


def to_json(result: TraceResult) -> str:
    return json.dumps({"in_scope": result.chains()}, indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lottrace")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="trace a bundled synthetic case (default: case001)")
    demo.add_argument("--case", default=DEFAULT_CASE, help="bundled case name, e.g. case003")
    demo.add_argument("--json", action="store_true", help="print machine-readable output")

    sub.add_parser("list", help="list bundled cases")

    tr = sub.add_parser("trace", help="trace a case from an input directory of CSVs")
    tr.add_argument("input_dir", type=Path)
    tr.add_argument("--json", action="store_true", help="print machine-readable output")

    args = parser.parse_args(argv)
    if args.command == "list":
        print("\n".join(available_cases()))
        return 0
    if args.command == "demo":
        if args.case not in available_cases():
            parser.error(f"unknown case {args.case!r}; choose from {', '.join(available_cases())}")
        input_dir = CASES_DIR / args.case / "input"
    else:
        input_dir = args.input_dir
    try:
        result = trace_case(input_dir)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.command == "demo" and not args.json:
        print(f"Case: {input_dir.relative_to(ROOT)}\n")
    print(to_json(result) if args.json else format_result(result))
    return 0
