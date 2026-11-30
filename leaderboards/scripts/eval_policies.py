#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compares decision policies on the cached table analyses against the gold labels.

  python leaderboards/scripts/eval_policies.py dev [--errors 20] [--policy NAME]
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decide as dc  # noqa: E402
import evaluate_gold as eg  # noqa: E402
import gold_prepare as gp  # noqa: E402

LB = HERE.parent

POLICIES = {
    "rules": {"role": [], "cols": ["rules"], "rows": ["rules"], "split": ["rules"]},
    "haiku": {"role": ["haiku"], "cols": ["haiku"], "rows": ["haiku"], "split": ["haiku"]},
    "sonnet": {"role": ["sonnet"], "cols": ["sonnet"], "rows": ["sonnet"], "split": ["sonnet"]},
    "rules+haiku": {"role": ["haiku"], "cols": ["rules", "haiku"], "rows": ["rules", "haiku"], "split": ["rules", "haiku"]},
    "rules+sonnet": {"role": ["sonnet"], "cols": ["rules", "sonnet"], "rows": ["rules", "sonnet"], "split": ["rules", "sonnet"]},
    "haiku+sonnet": {"role": ["haiku", "sonnet"], "cols": ["haiku", "sonnet"], "rows": ["haiku", "sonnet"], "split": ["haiku", "sonnet"]},
    "all three": {"role": ["haiku", "sonnet"], "cols": ["rules", "haiku", "sonnet"], "rows": ["rules", "haiku", "sonnet"],
                  "split": ["rules", "haiku", "sonnet"]},
}


def load_analyses(name):
    out = {}
    for p in sorted((LB / "data" / "analysis" / name).glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out[(d["arxiv_id"], d["board"])] = d
    return out


def predict(analyses, cfg, policy, tiers=None):
    """policy: one policy dict, or a list of dicts tried in order per table (the first one that accepts anything wins)."""
    preds = {}
    for key, a in analyses.items():
        tables = {t["id"]: t for t in gp.paper_tables(a["arxiv_id"])["tables"]}
        results = []
        for rec in a["analyses"]:
            for pol in (policy if isinstance(policy, list) else [policy]):
                res, _ = dc.decide_table(rec, tables[rec["table"]], cfg[a["board"]], pol)
                if res:
                    results += res
                    break
        preds[key] = {"results": results}
    return preds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["dev", "test"])
    ap.add_argument("--errors", type=int, default=0)
    ap.add_argument("--policy", default=None)
    args = ap.parse_args()
    cfg = gp.config()
    gold = eg.load_gold(args.set)
    analyses = {k: v for k, v in load_analyses(args.set).items() if k in gold}
    print(f"{len(gold)} gold pairs, {len(analyses)} analysed; gold values: "
          f"{sum(len(eg.values_of(g.get('results', []))) for g in gold.values())}")
    for name, pol in POLICIES.items():
        if args.policy and name != args.policy:
            continue
        res = eg.evaluate(predict(analyses, cfg, pol), gold)
        print(eg.summary(res, name))
        if args.policy and args.errors:
            for e in res["errors"][:args.errors]:
                print("  FP", e)
            for m in res["misses"][:args.errors]:
                print("  FN", m)


if __name__ == "__main__":
    main()
