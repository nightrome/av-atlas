#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Answers the model calls of a step by hand when `claude -p` cannot be used (a usage limit of the account it is logged in to).

A step run with LLM_EXPORT=<folder> does not call a model: every prompt it would send goes to <folder>/pending.jsonl and the
step carries on as if the call had failed. `pack` cuts the pending prompts into batch files, one model each, that another
Claude session (a sub-agent of a desktop session, for example) can read and answer; `unpack` puts its answers into the call
cache (data/llm_cache, the same key as a real call), so the step, run again, finds them there and spends nothing. A step can
need several rounds (the second reader is asked only about what the first found).

  LLM_EXPORT=<folder> python leaderboards/scripts/find_splits.py all     # collect the prompts
  python leaderboards/scripts/llm_bridge.py pack <folder> [--per 12]     # batch_NN_<model>.json
  (the answers go to <folder>/answers_NN_<model>.json: {"<key>": <the JSON object the prompt asks for>, ...})
  python leaderboards/scripts/llm_bridge.py unpack <folder>              # into the call cache
  python leaderboards/scripts/llm_bridge.py status <folder>
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LB = HERE.parent
CACHE = LB / "data" / "llm_cache"
USAGE_LOG = LB / "data" / "llm_usage.jsonl"


def pending(folder):
    path = Path(folder) / "pending.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
    return [r for r in rows if not (CACHE / f"{r['key']}.json").exists()]


def pack(folder, per):
    folder = Path(folder)
    todo = pending(folder)
    by_model = {}
    for r in todo:
        by_model.setdefault(r["model"], []).append(r)
    made = []
    for model, rows in by_model.items():
        for i in range(0, len(rows), per):
            name = f"{len(list(folder.glob('batch_*_' + model + '.json'))) + 1:03d}"
            f = folder / f"batch_{name}_{model}.json"
            f.write_text(json.dumps([{"key": r["key"], "prompt": r["prompt"]} for r in rows[i:i + per]], ensure_ascii=False, indent=1), encoding="utf-8")
            made.append(f.name)
    print(f"{len(todo)} prompts not answered yet, {len(made)} batch files written")
    for n in made:
        print(" ", n)


def unpack(folder):
    folder = Path(folder)
    meta = {r["key"]: r for r in (json.loads(l) for l in (folder / "pending.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}
    stored = bad = 0
    CACHE.mkdir(parents=True, exist_ok=True)
    for f in sorted(folder.glob("answers_*.json")):
        try:
            answers = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            print(f"  {f.name}: not valid JSON")
            continue
        for key, ans in (answers or {}).items():
            if key not in meta or not isinstance(ans, dict):
                bad += 1
                continue
            path = CACHE / f"{key}.json"
            if path.exists():
                continue
            usage = {"model": meta[key]["model"], "tag": meta[key]["tag"], "in": 0, "out": 0, "cost": 0.0, "via": "bridge"}
            path.write_text(json.dumps({"answer": ans, "usage": usage}, ensure_ascii=False), encoding="utf-8")
            stored += 1
    print(f"{stored} answers stored, {bad} unusable; {len(pending(folder))} prompts still without an answer")


def status(folder):
    folder = Path(folder)
    rows = pending(folder)
    print(f"{len(rows)} prompts without an answer;", {m: sum(1 for r in rows if r['model'] == m) for m in {r['model'] for r in rows}})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pack", "unpack", "status"])
    ap.add_argument("folder")
    ap.add_argument("--per", type=int, default=12)
    args = ap.parse_args()
    {"pack": lambda: pack(args.folder, args.per), "unpack": lambda: unpack(args.folder), "status": lambda: status(args.folder)}[args.cmd]()


if __name__ == "__main__":
    main()
