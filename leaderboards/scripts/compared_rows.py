#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Writes, per board, the methods each paper compares with: the other rows of the tables the reader accepted as the paper's
results on that benchmark (leaderboards/data/raw/<board>.compared.json, {arXiv id: [{table, row, method, split, values}]}).

No model is called: the stored readings of data/analysis/prod/<board>/ are decided again with the same policy (a paper that
was read with the earlier readers and not yet again with the current ones, with the earlier policy; see
read_papers.policy_for) and the rows that are not the paper's own are kept. paper_results.py turns them, with the own results, into the paper pages'
"Benchmarks" panel.

  python leaderboards/scripts/compared_rows.py [board ...]
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_policies as ep  # noqa: E402
import gold_prepare as gp  # noqa: E402
import read_papers as rpap  # noqa: E402

LB = HERE.parent
RAW = LB / "data" / "raw"
PROD = LB / "data" / "analysis" / "prod"


def board_compared(board, cfg, policy_name=rpap.DEFAULT_POLICY):
    bench = cfg[board]
    refs = ep.refs_for(bench)
    raw_file = RAW / f"{board}.paper.json"
    by_paper = {}
    if raw_file.exists():
        for e in json.loads(raw_file.read_text(encoding="utf-8")).get("entries", []):
            by_paper.setdefault(e["arxiv_id"], []).append(e)
    out = {}
    for f in sorted((PROD / board).glob("*.json")):
        aid = f.stem
        try:
            analysis = json.loads(f.read_text(encoding="utf-8"))
            cmp = []
            policy = ep.POLICIES[rpap.policy_for(analysis, policy_name)]
            results = rpap.decide_results(analysis, bench, policy, refs + rpap.other_papers_refs(bench, by_paper, aid), compared=cmp)
        except Exception as exc:           # one broken reading must not stop the others
            print(f"  {board}/{aid}: {str(exc)[:80]}")
            continue
        if results and cmp:
            out[aid] = cmp
    (RAW / f"{board}.compared.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def main():
    cfg = gp.config()
    boards = sys.argv[1:] or sorted(p.name for p in PROD.iterdir() if p.is_dir() and p.name in cfg)
    for b in boards:
        res = board_compared(b, cfg)
        print(f"{b}: {len(res)} papers, {sum(len(v) for v in res.values())} compared rows", flush=True)


if __name__ == "__main__":
    main()
