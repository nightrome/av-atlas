#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the official leaderboards that may be read (see docs/source-terms.md for which and why) into
leaderboards/data/raw/<board>.<source>.json.

One module per site in scripts/official/, each with fetch(refresh=False). A rerun reads the cached responses
(data/raw/_cache/<site>/) and makes no request; --refresh fetches again, one request per page or endpoint.

  python leaderboards/scripts/fetch_official.py [--refresh] [site ...]      # carla, hf_competitions, static_boards, evalai
"""
import argparse
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "official"))
SITES = ("carla", "hf_competitions", "static_boards", "evalai")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sites", nargs="*", help="default: all")
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    for name in args.sites or SITES:
        if name not in SITES:
            raise SystemExit("unknown site %r (known: %s)" % (name, ", ".join(SITES)))
        mod = importlib.import_module(name)
        print("== " + name, flush=True)
        mod.fetch(refresh=args.refresh)


if __name__ == "__main__":
    main()
