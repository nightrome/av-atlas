#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Runs the table analysis (rules + model answers, all cached) for a set of (paper, board) pairs and stores
the analysis next to the other study data, so decision policies can be compared without new calls.

  python leaderboards/scripts/run_pairs.py dev  --models haiku sonnet
  python leaderboards/scripts/run_pairs.py test --models haiku sonnet

Output: leaderboards/data/analysis/<set>/<arxiv>__<board>.json
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decide as dc  # noqa: E402
import gold_prepare as gp  # noqa: E402
import read_tables as rt  # noqa: E402
import triage as tr  # noqa: E402

LB = HERE.parent
OUT = LB / "data" / "analysis"


def candidate_tables(paper, bench):
    out = []
    for t in paper["tables"]:
        grid = t["grid"]
        hrows = rt.header_rows(grid)
        if not hrows:
            continue
        cols = rt.rule_columns(bench, rt.column_headers(grid, hrows))
        if cols or dc.dataset_signal(t, bench) == "yes":
            out.append(t)
    return out


def analyse_pair(arxiv_id, bench, models, tables_mode="triage"):
    paper = gp.paper_tables(arxiv_id)
    words = [w.lower() for w in {bench["dataset"].split()[0], bench.get("dataset_match", bench["dataset"]).split()[0]} if w]
    ctx = rt.context_sentences(paper.get("body", ""), words)
    recs = []
    triage_usage = {}
    if tables_mode == "triage":
        ids, triage_usage = tr.triage(paper, bench)
        chosen = [t for t in paper["tables"] if t["id"] in set(ids)]
    elif tables_mode == "numeric":
        chosen = tr.numeric_tables(paper)
    else:
        chosen = candidate_tables(paper, bench)
    for t in chosen:
        recs.append(rt.analyse_table(t, bench, paper["title"], ctx, models=models))
    return {"arxiv_id": arxiv_id, "board": bench["id"], "title": paper["title"], "tables_total": len(paper["tables"]),
            "tables_mode": tables_mode, "triage_usage": triage_usage, "analyses": recs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["dev", "test", "test2", "test3"])
    ap.add_argument("--models", nargs="+", default=["haiku"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--tables", choices=["triage", "numeric", "rules"], default="triage")
    ap.add_argument("--suffix", default="", help="added to the output folder name, so an earlier analysis is not overwritten")
    args = ap.parse_args()
    cfg = gp.config(args.set)
    sample = json.loads((gp.GOLD / "sample.json").read_text(encoding="utf-8"))
    pairs = sample[args.set]
    d = OUT / ((args.set if args.tables == "rules" else f"{args.set}_{args.tables}") + args.suffix)
    d.mkdir(parents=True, exist_ok=True)

    def work(p):
        arxiv_id, bid = p
        rec = analyse_pair(arxiv_id, cfg[bid], tuple(args.models), args.tables)
        (d / f"{arxiv_id}__{bid}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return len(rec["analyses"])

    with ThreadPoolExecutor(args.workers) as pool:
        counts = list(pool.map(work, pairs))
    print(f"{len(pairs)} pairs, {sum(counts)} candidate tables analysed with {args.models}")


if __name__ == "__main__":
    main()
