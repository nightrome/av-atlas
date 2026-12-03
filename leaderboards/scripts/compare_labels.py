#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compares two annotations of the same pairs (labels/<set> and labels/<set>_b) and lists the disagreements
for adjudication; show-row prints a table row with its header so a disagreement can be settled.

  python leaderboards/scripts/compare_labels.py compare dev
  python leaderboards/scripts/compare_labels.py show 2408.05945 S4.T1 21
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_gold as eg  # noqa: E402
import gold_prepare as gp  # noqa: E402

LB = HERE.parent


def load(dirname):
    out = {}
    for p in sorted((LB / "gold" / "labels" / dirname).glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out[(d["arxiv_id"], d["board"])] = d
    return out


def cmd_compare(args):
    a, b = load(args.set), load(args.set + "_b")
    common = {k: a[k] for k in a if k in b}
    bb = {k: b[k] for k in common}
    res = eg.evaluate(bb, common)
    print(f"{len(common)} pairs labelled twice; values in A {res['tp'] + res['fn']}, in B {res['tp'] + res['fp']}, "
          f"agree {res['tp']}; B-only {res['fp']}, A-only {res['fn']}")
    rb = [k for k in common if bool(common[k].get("reports_benchmark")) != bool(bb[k].get("reports_benchmark"))]
    print("pairs where the two disagree on whether the paper reports the benchmark:", rb)
    for e in res["errors"]:
        print("  B only:", e["pair"], e["pred"], e["where"])
    for m in res["misses"]:
        print("  A only:", m["pair"], m["gold"], m["where"])


def cmd_show(args):
    t = next(t for t in gp.paper_tables(args.arxiv)["tables"] if t["id"] == args.table)
    import html_tables as ht
    lines = ht.render(t, max_rows=len(t["grid"])).split("\n")
    hdr = lines[:4]
    row = [l for l in lines if l.startswith(f"{args.row}: ")]
    print("\n".join(hdr + ["..."] + row))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare")
    c.add_argument("set")
    c.set_defaults(fn=cmd_compare)
    s = sub.add_parser("show")
    s.add_argument("arxiv")
    s.add_argument("table")
    s.add_argument("row", type=int)
    s.set_defaults(fn=cmd_show)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
