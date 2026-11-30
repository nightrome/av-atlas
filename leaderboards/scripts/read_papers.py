#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the papers behind a leaderboard and writes their own results to leaderboards/data/raw/<board>.paper.json,
the file build.py reads as the "paper" source.

Per paper (arXiv HTML must be downloaded, see fetch_html.py):
  1. triage     one cheap model call keeps the tables that could report the benchmark;
  2. read       the reader model(s) read each kept table: which columns are which metrics, which split, which
                rows are the paper's own method and its variants (with tags such as test-time augmentation);
  3. decide     a result is written only where the decision policy accepts it (see decide.py).
Numbers are copied from the table cells as printed, never typed by a model.

  python leaderboards/scripts/read_papers.py nuscenes-detection [--limit 20] [--models haiku sonnet]
"""
import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decide as dc  # noqa: E402
import eval_policies as ep  # noqa: E402
import fetch_html as fh  # noqa: E402
import gold_prepare as gp  # noqa: E402
import llm  # noqa: E402
import run_pairs as rp  # noqa: E402

LB = HERE.parent
RAW = LB / "data" / "raw"
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)
DEFAULT_POLICY = "final"


def board_papers(bench):
    ids = {x["arxiv_id"]: x.get("title") for x in bench.get("extra_papers", [])}
    path = LB / "data" / "built" / f"{bench['id']}.json"
    if path.exists():
        for e in json.loads(path.read_text(encoding="utf-8"))["entries"]:
            aid = e.get("arxiv_id")
            if not aid:
                m = ARXIV_RE.search(e.get("paper_url") or "")
                aid = m.group(1) if m else None
            if aid:
                ids.setdefault(aid, e.get("paper_title"))
    return ids


def acronym(title):
    head = re.split(r"[:–—]", title or "", 1)[0].strip()
    return head if 2 < len(head) < 40 else ""


def to_entries(paper_title, arxiv_id, results, policy):
    out = []
    for r in results:
        name = re.sub(r"\s+", " ", r["method"]).strip()
        tags = {k: v for k, v in (r.get("tags") or {}).items() if v is not None}
        out.append({
            "name": name, "paper_title": paper_title, "arxiv_id": arxiv_id,
            "date": f"20{arxiv_id[:2]}-{arxiv_id[2:4]}-01", "split": r["split"], "values": r["values"],
            "table": r["table"], "row": r["row"], "paper_url": f"https://arxiv.org/abs/{arxiv_id}",
            "tags": tags, "external_data": tags.get("extra_data"), "anchored": bool(r.get("anchored")),
            "acronym": acronym(paper_title),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("--models", nargs="+", default=["haiku", "sonnet"])
    ap.add_argument("--policy", default=DEFAULT_POLICY)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    cfg = gp.config()
    bench = cfg[args.board]
    policy = ep.POLICIES[args.policy]
    papers = board_papers(bench)
    ok = gp.html_ok()
    todo = [a for a in papers if a in ok]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{args.board}: {len(papers)} papers, {len(todo)} with HTML (no HTML: {len(papers) - len(todo)})", flush=True)
    refs = ep.refs_for(bench)

    def work(aid):
        analysis = rp.analyse_pair(aid, bench, tuple(args.models), "triage")
        tables = {t["id"]: t for t in gp.paper_tables(aid)["tables"]}
        results = []
        for rec in analysis["analyses"]:
            dc.normalise_analysis(rec)
            seen = {}
            for pol in (policy if isinstance(policy, list) else [policy]):
                res, _ = dc.decide_table(rec, tables[rec["table"]], bench, pol, refs=refs)
                for r in res:
                    seen.setdefault((r["row"], r["split"]), r)
            results += list(seen.values())
        return aid, to_entries(analysis["title"], aid, results, args.policy)

    rows = []
    with ThreadPoolExecutor(args.workers) as pool:
        for i, (aid, entries) in enumerate(pool.map(work, todo), 1):
            rows.extend(entries)
            if i % 10 == 0:
                print(f"  {i}/{len(todo)} papers, {len(rows)} results", flush=True)
    out_file = RAW / f"{bench['id']}.paper.json"
    RAW.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps({"entries": rows, "policy": args.policy, "models": args.models}, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} results written to {out_file}; usage so far {llm.total_usage()}")


if __name__ == "__main__":
    main()
