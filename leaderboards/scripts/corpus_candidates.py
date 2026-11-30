#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Which AV Atlas papers could report results on a board: AV papers with an arXiv id whose title or abstract names
the board's dataset and a word of its task. Cheap, board-agnostic string matching on the board's own `dataset`
and `task` fields in benchmarks.json (no per-board lists in code); the model then decides on the real tables.

  python leaderboards/scripts/corpus_candidates.py [--since 2019] [--out leaderboards/data/corpus_candidates.json]
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LB = HERE.parent
BASE = LB.parent
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)
GENERIC = {"open", "dataset", "leaderboard", "track", "challenge", "test", "val", "privileged", "map", "long", "short",
           "unsupervised", "zero-shot", "aligned", "relative", "train", "video", "weather", "version", "overall", "scene",
           "flow", "prediction", "bench", "depth", "protocol", "virtual", "odometry", "stereo", "vistas", "gaze", "town05"}


GENERIC_TASK = {"lidar", "scene", "multi", "objec", "close", "loop", "open", "point", "cloud", "seman", "estim", "monoc", "futur"}


def dataset_words(bench):
    words = set()
    for field in (bench["dataset"], bench.get("dataset_match", "")):
        for w in re.split(r"[\s/()\-]+", field or ""):
            if len(w) >= 4 and w.lower() not in GENERIC and not re.fullmatch(r"v?\d[\d.]*", w):
                words.add(w.lower())
    return words


def task_stems(bench):
    stems = set()
    for w in re.split(r"[\s/()\-]+", bench["task"]):
        if len(w) >= 4 and w.lower() not in ("3d", "based", "with", "from", "and") and w.lower()[:5] not in GENERIC_TASK:
            stems.add(w.lower()[:5])
    return stems


def candidates(bench, papers, since):
    dw, ts = dataset_words(bench), task_stems(bench)
    out = []
    for aid, year, text in papers:
        if year < since:
            continue
        if any(w in text for w in dw) and (not ts or any(t in text for t in ts)):
            out.append(aid)
    return out


def load_papers():
    out = []
    for p in json.loads((BASE / "data" / "papers_full.json").read_text(encoding="utf-8")):
        if p.get("av_relevance") == "non-AV":
            continue
        m = ARXIV_RE.search(p.get("arxiv_url") or "")
        if not m:
            continue
        out.append((m.group(1), p.get("year") or 0, ((p.get("title") or "") + " " + (p.get("abstract") or "")).lower()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", type=int, default=2019)
    ap.add_argument("--out", default=str(LB / "data" / "corpus_candidates.json"))
    args = ap.parse_args()
    import gold_prepare as gp
    cfg = {b["id"]: b for b in json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]}
    papers = load_papers()
    out = {bid: candidates(cfg[bid], papers, args.since) for bid in gp.BOARDS}     # the boards whose reading was measured
    Path(args.out).write_text(json.dumps(out), encoding="utf-8")
    total_pairs = sum(len(v) for v in out.values())
    uniq = {a for v in out.values() for a in v}
    print(f"{len(papers)} AV papers with an arXiv id; {total_pairs} (paper, board) candidate pairs over {len(uniq)} papers")
    for bid, v in sorted(out.items(), key=lambda x: -len(x[1]))[:22]:
        print(f"  {bid:34s} {len(v):5d}  words {sorted(dataset_words(cfg[bid]))[:3]} tasks {sorted(task_stems(cfg[bid]))[:3]}")


if __name__ == "__main__":
    main()
