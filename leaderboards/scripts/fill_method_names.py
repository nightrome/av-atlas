"""Ask for the paper's own method name for every paper that has a row whose label names no method.

A label such as "C+T", "Run 2", "Tiny" or "w/o dist." is a setup of the paper's own method. build.py puts the own name
in front of it as the method (build.split_setup), which needs the name in data/analysis/prod/method_names.json. The
reader asks for it while reading; this fills the gaps for rows read earlier: one cached Haiku call per paper.

    python leaderboards/scripts/fill_method_names.py [--dry-run]
"""
import argparse
import glob
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as bl  # noqa: E402
import read_papers as rp  # noqa: E402


def papers_without_name():
    have = bl.own_names()
    need = {}
    for path in sorted(glob.glob(str(bl.RAW / "*.paper.json"))):
        for e in json.loads(Path(path).read_text(encoding="utf-8")).get("entries", []):
            aid = e.get("arxiv_id")
            if aid and aid not in have and bl.name_quality(bl.clean_name(e.get("name"))) == 2:
                need[aid] = e.get("paper_title") or ""
    return need


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()
    need = papers_without_name()
    print(len(need), "papers have a row that names no method and no own name yet")
    if args.dry_run:
        return

    def ask(item):
        aid, title = item
        try:
            return aid, rp.own_method_name(aid, title, rp.gp.paper_tables(aid).get("abstract"))
        except FileNotFoundError:
            return aid, ""

    with ThreadPoolExecutor(args.workers) as pool:
        got = list(pool.map(ask, need.items()))
    print(sum(1 for _, n in got if n), "names found,", sum(1 for _, n in got if not n), "papers name no method")


if __name__ == "__main__":
    main()
