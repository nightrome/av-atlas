#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Measures the current reader (policy final4, and final5 with the scan of the whole paper) on the frozen gold sets.

The analyses of a set were made with Haiku and Sonnet (and Opus on the tables the arbiter read). This step copies them to
data/analysis/<set>_final, asks Opus for the tables Sonnet claims (arbitrate.add_models with the Sonnet gate: where Sonnet
claims nothing, two agreeing readers cannot either), scans the whole paper for the split of the tables that have none
(find_splits.py) and scores the policies against the gold labels. Nothing in the reader is changed here and nothing is tuned on
the result. Safe to stop and start again: copies, answers and scans are cached.

  python leaderboards/scripts/measure_reader.py [test test2 test3] [--max-cost 30]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arbitrate as ab  # noqa: E402
import decide as dc  # noqa: E402
import eval_policies as ep  # noqa: E402
import evaluate_gold as eg  # noqa: E402
import find_splits as fs  # noqa: E402
import gold_prepare as gp  # noqa: E402
import llm  # noqa: E402

LB = HERE.parent
ANALYSIS = LB / "data" / "analysis"
SOURCE = {"dev": "dev_cmp", "test": "test_triage_v3", "test2": "test2_triage_v3", "test3": "test3_triage"}
MODELS = ("sonnet", "opus")
POLICIES = ("sonnet", "haiku+sonnet", "final3", "final4", "final5")


def prepare(name, cfg, log):
    """The analyses of a set with the answers of both readers, in data/analysis/<set>_final."""
    dst = ANALYSIS / f"{name}_final"
    dst.mkdir(parents=True, exist_ok=True)
    asked = 0
    for src in sorted((ANALYSIS / SOURCE[name]).glob("*.json")):
        out = dst / src.name
        d = json.loads((out if out.exists() else src).read_text(encoding="utf-8"))
        if "analyses" not in d:
            continue
        before = json.dumps(d, ensure_ascii=False)
        asked += ab.add_models(d, cfg[d["board"]], MODELS, gate="sonnet")
        d.setdefault("read_by", sorted(MODELS))
        if not out.exists() or json.dumps(d, ensure_ascii=False) != before:
            out.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    log(f"{name}: {asked} tables needed a call")
    return f"{name}_final"


def score(name, folder, cfg, gold, lines):
    analyses = {k: v for k, v in ep.load_analyses(folder).items() if k in gold}
    lines.append(f"### {name}: {len(gold)} gold pairs, {len(analyses)} analysed, gold values "
                 f"{sum(len(eg.values_of(g.get('results', []))) for g in gold.values())}")
    results = {}
    for pol in POLICIES:
        res = eg.evaluate(ep.predict(analyses, cfg, ep.POLICIES[pol], scan=folder), gold)
        results[pol] = res
        try:
            lines.append("    " + eg.summary(res, pol))
        except TypeError:                                    # a policy that writes nothing on this set has no precision
            lines.append(f"    {pol:28s} no result written")
    for pol in ("final4", "final5"):
        kinds = {}
        for e in results[pol]["errors"]:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        lines.append(f"    {pol} false-positive kinds: {kinds}")
        lines.append(f"    {pol} false positives: " + "; ".join(f"{e['pair'][0]}/{e['pair'][1]} {e['where'][0]} row {e['where'][1]}" for e in results[pol]["errors"][:30]))
    lines.append("")
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sets", nargs="*", default=["test", "test2", "test3"])
    ap.add_argument("--max-cost", type=float, default=0.0)
    args = ap.parse_args()
    start = llm.total_usage()["cost"]
    lines = ["# Reader measurement on the frozen gold sets", ""]
    for name in args.sets:
        cfg = gp.config(name)
        folder = prepare(name, cfg, lambda m: print(m, flush=True))
        analyses = {k: v for k, v in ep.load_analyses(folder).items() if k in eg.load_gold(name)}
        fs.run(analyses, cfg, folder, workers=4, max_cost=args.max_cost, log=lambda m: print(m, flush=True))
        score(name, folder, cfg, eg.load_gold(name), lines)
        print("\n".join(lines[-12:]), flush=True)
        if args.max_cost and llm.total_usage()["cost"] - start > args.max_cost:
            lines.append(f"stopped: the cost cap of {args.max_cost} was reached")
            break
    lines.append(f"spent ${llm.total_usage()['cost'] - start:.2f}")
    out = LB / "data" / "measure_report.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"report in {out}")


if __name__ == "__main__":
    main()
