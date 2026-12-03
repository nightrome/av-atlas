#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds new boards in the downloaded papers and brings them onto the site, with a spending limit:

  1. discover_benchmarks.py   the papers without an answer yet are analysed; candidates are grouped
  2. define_boards.py         each new candidate is judged and drafted
  3. define_boards.py --apply the valid drafts that were not rejected are added to benchmarks.json
  4. read_papers.py <board>   the papers of every board added in this run are read
  5. build.py

Steps 2 to 4 stop when the model spending of the run reaches --max-cost. Every step is resumable: answers are cached, so
running the script again continues where a limit or an error stopped it.

  python leaderboards/scripts/grow_boards.py [--min-papers 4] [--max-cost 30]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LB = HERE.parent
REPO = LB.parent
sys.path.insert(0, str(HERE))
import llm  # noqa: E402

PY = [sys.executable, "-X", "utf8", "-u"]


def run(script, *args):
    print("run:", script, *args, flush=True)
    r = subprocess.run(PY + [str(HERE / script)] + list(args), cwd=str(REPO), capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = (r.stdout or "").strip().splitlines()[-2:] or (r.stderr or "").strip().splitlines()[-2:]
    print("  ->", r.returncode, " | ".join(tail)[:200], flush=True)
    return r.returncode


def boards():
    return {b["id"] for b in json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-papers", type=int, default=4)
    ap.add_argument("--max-cost", type=float, default=30.0)
    args = ap.parse_args()
    start = llm.total_usage()["cost"]
    spent = lambda: llm.total_usage()["cost"] - start        # noqa: E731
    before = boards()
    run("discover_benchmarks.py", "--min-papers", "3")
    if spent() >= args.max_cost:
        print("stopped: the limit of %.2f is reached (%.2f)" % (args.max_cost, spent()))
        return
    run("define_boards.py", "--min-papers", str(args.min_papers))
    run("define_boards.py", "--apply")
    new = sorted(boards() - before)
    print(len(new), "boards added:", new, flush=True)
    for b in new:
        if spent() >= args.max_cost:
            print("stopped before reading", b, ": the limit of %.2f is reached (%.2f)" % (args.max_cost, spent()))
            break
        run("read_papers.py", b, "--max-cost", "3")
    run("build.py")
    print("spent %.2f" % spent())


if __name__ == "__main__":
    main()
