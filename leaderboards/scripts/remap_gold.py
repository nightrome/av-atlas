#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Re-points gold label rows at the current table parse. The labels were written against an earlier parse
whose row numbering differed in 40 tables (nested cell tables counted as rows, sub-table ids). A result is
moved to the row of the current parse that prints all its values (same table id preferred, similar method
name preferred). Results that cannot be found are listed; nothing else in a label file is changed.

  python leaderboards/scripts/remap_gold.py [--dry-run]
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gold_prepare as gp  # noqa: E402
import read_tables as rt  # noqa: E402

LB = HERE.parent
SETS = ["dev", "test", "dev_b", "test_b"]


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def similar(a, b):
    a, b = norm(a), norm(b)
    return bool(a) and bool(b) and (a in b or b in a)


def row_similar(method, row):
    """The method name is usually the first cell, sometimes the second or third (rank, group columns)."""
    return any(similar(method, c["t"]) for c in row[:4])


def has_values(row, values):
    nums = gp.row_numbers(row)
    return all(any(abs(n - v) < 1e-9 for n in nums) for v in values)


def locate(res, tables):
    """(table id, row) in the current parse for one gold result, or None."""
    values = list((res.get("values") or {}).values())
    tid, row = res.get("table"), res.get("row")
    by_id = {t["id"]: t for t in tables}
    if tid in by_id and 0 <= row < len(by_id[tid]["grid"]):
        r = by_id[tid]["grid"][row]
        if (not values or has_values(r, values)) and (row_similar(res.get("method"), r) or not values):
            return tid, row
    if not values:
        return None
    best = None
    for t in tables:
        for i, r in enumerate(t["grid"]):
            if not has_values(r, values):
                continue
            score = (2 if row_similar(res.get("method"), r) else 0) + (1 if t["id"] == tid else 0)
            if score >= 2 and (best is None or score > best[0]):
                best = (score, t["id"], i)
    return (best[1], best[2]) if best else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    backup = LB / "data" / "gold_labels_orig"
    moved = kept = lost = 0
    unresolved = []
    for name in SETS:
        d = LB / "gold" / "labels" / name
        if not args.dry_run and not (backup / name).exists():
            shutil.copytree(d, backup / name)
        for p in sorted(d.glob("*.json")):
            lab = json.loads(p.read_text(encoding="utf-8"))
            tables = gp.paper_tables(lab["arxiv_id"])["tables"]
            changed = False
            for res in lab.get("results", []):
                loc = locate(res, tables)
                if loc is None:
                    lost += 1
                    unresolved.append((name, p.name, res.get("table"), res.get("row"), res.get("method")))
                elif loc != (res["table"], res["row"]):
                    moved += 1
                    res["table"], res["row"] = loc
                    changed = True
                else:
                    kept += 1
            if changed and not args.dry_run:
                p.write_text(json.dumps(lab, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"results kept {kept}, re-pointed {moved}, not found in the current parse {lost}")
    for u in unresolved[:40]:
        print("  not found:", u)


if __name__ == "__main__":
    main()
