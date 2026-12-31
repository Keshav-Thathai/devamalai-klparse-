"""Command-line entry point: python -m klparse EXPORTS_DIR --growers growers.csv --out out"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from .models import REJECT_REASONS, Record, Reject
from .parser import load_growers, parse_file


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="klparse", description="Parse KL-3 analyser export files.")
    p.add_argument("exports_dir", type=Path, help="folder that contains the .kl3 files")
    p.add_argument("--growers", type=Path, required=True, help="path to growers.csv")
    p.add_argument("--out", type=Path, default=Path("out"), help="output folder (created if missing)")
    return p


def run(exports_dir: Path, growers_path: Path, out_dir: Path) -> int:
    if not exports_dir.is_dir():
        print(f"Error: exports directory does not exist: {exports_dir}")
        return 1
    if not growers_path.is_file():
        print(f"Error: growers file does not exist: {growers_path}")
        return 1

    growers = load_growers(growers_path)
    kl3_files = sorted(exports_dir.glob("*.kl3"), key=lambda p: p.name)

    all_records: list[Record] = []
    all_rejects: list[Reject] = []
    rejected_counts = {reason: 0 for reason in REJECT_REASONS}
    ignored_lines = 0
    truncated_files: list[str] = []
    count_mismatch_files: list[str] = []

    for fpath in kl3_files:
        res = parse_file(fpath, growers)
        all_records.extend(res.records)
        all_rejects.extend(res.rejects)
        ignored_lines += res.ignored_lines
        if res.truncated:
            truncated_files.append(res.source_file)
        if res.count_mismatch:
            count_mismatch_files.append(res.source_file)
        for rj in res.rejects:
            rejected_counts[rj.reason] += 1

    # Sort collections: centre_id, date, shift (M before E), token
    shift_order = {"M": 0, "E": 1}
    all_records.sort(
        key=lambda r: (r.centre_id, r.date, shift_order.get(r.shift, 2), r.token)
    )
    all_rejects.sort(key=lambda rj: (rj.source_file, rj.line_no))

    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write collections.jsonl
    with open(out_dir / "collections.jsonl", mode="w", encoding="utf-8") as f:
        for rec in all_records:
            f.write(json.dumps(rec.to_json_dict()) + "\n")

    # 2. Write rejects.csv
    with open(out_dir / "rejects.csv", mode="w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["source_file", "line_no", "reason", "raw_line"])
        for rj in all_rejects:
            writer.writerow(rj.to_row())

    # 3. Write summary.json
    total_kg = sum((r.kg for r in all_records), Decimal("0.00")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    summary = {
        "files_read": len(kl3_files),
        "records_accepted": len(all_records),
        "kg_accepted": float(total_kg),
        "rejected": rejected_counts,
        "ignored_lines": ignored_lines,
        "truncated_files": sorted(truncated_files),
        "count_mismatch_files": sorted(count_mismatch_files),
    }
    with open(out_dir / "summary.json", mode="w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(
        f"Parsed {len(kl3_files)} files: {len(all_records)} accepted "
        f"({float(total_kg):.2f} kg), {len(all_rejects)} rejected."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    return run(args.exports_dir, args.growers, args.out)


if __name__ == "__main__":
    sys.exit(main())
