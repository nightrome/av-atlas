#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Multi-year NeurIPS pull (title+authors+abstract per paper). Loops the given
year range, skips years with no listing, saves progress per-year to
neurips<year>.json.partial. The real file is only written when nearly every
listed paper was fetched; otherwise the exit status is 1.

Usage: python fetch_neurips_history.py 2013 2023
"""
import json
import sys
import time
from pathlib import Path

import fetch_neurips as fn

BASE = Path(__file__).resolve().parent.parent
OUT_DIR = BASE / "data" / "venues"
# The share of a listing that must be fetched for the year to count.
MIN_COMPLETE = 0.99


def main():
    if len(sys.argv) < 3:
        raise SystemExit("Usage: python fetch_neurips_history.py <START_YEAR> <END_YEAR>")
    start, end = int(sys.argv[1]), int(sys.argv[2])

    incomplete = [year for year in range(start, end + 1) if not fetch_year(year)]
    if incomplete:
        print(f"INCOMPLETE: NeurIPS {', '.join(map(str, incomplete))} -- rerun those years", flush=True)
        sys.exit(1)
    print(f"ALL DONE: NeurIPS {start}-{end}", flush=True)


def _write(path, results):
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")


def fetch_year(year):
    """False if the year's listing couldn't be fetched nearly completely."""
    try:
        papers = fn.list_papers(year)
    except Exception as e:
        print(f"NeurIPS{year}: listing failed ({e}), skipping", flush=True)
        return True
    if not papers:
        print(f"NeurIPS{year}: empty listing, skipping", flush=True)
        return True

    print(f"NeurIPS{year}: {len(papers)} papers found, fetching...", flush=True)
    out_file = OUT_DIR / f"neurips{year}.json"
    partial_file = out_file.with_name(out_file.name + ".partial")
    results, failed = [], []

    def add(p):
        try:
            detail = fn.fetch_paper(p["path"])
        except Exception as e:
            print(f"  FAILED {p['path']}: {e}", flush=True)
            return False
        results.append({"conference": "NeurIPS", "year": year, "path": p["path"], **detail})
        time.sleep(0.2)
        return True

    for i, p in enumerate(papers, 1):
        if not add(p):
            failed.append(p)
        if i % 200 == 0:
            _write(partial_file, results)
            print(f"  [NeurIPS{year} {i}/{len(papers)}] progress saved", flush=True)
    for p in failed:  # one more try for the pages that dropped out
        add(p)

    if len(results) < MIN_COMPLETE * len(papers):
        _write(partial_file, results)
        print(f"NeurIPS{year}: only {len(results)} of {len(papers)} papers fetched; "
              f"{out_file.name} left as it was", flush=True)
        return False
    _write(out_file, results)
    partial_file.unlink(missing_ok=True)
    print(f"NeurIPS{year}: done, {len(results)} papers", flush=True)
    return True


if __name__ == "__main__":
    main()
