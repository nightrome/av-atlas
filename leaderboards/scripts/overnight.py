#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unattended run of the whole paper-reading pipeline. Phases, each logged and summarised in
leaderboards/data/overnight_report.md as soon as it finishes (a stopped run still leaves a report):

  1. validate   run the frozen reader once on the fresh held-out set (test2) and on the first test set, score it;
  2. boards     read the papers behind every board (the entries' arXiv papers);
  3. staging    rebuild the leaderboard data and refresh the STAGING site (never production);
  4. corpus     read further AV Atlas papers that name a board's dataset and task: download their arXiv HTML
                (two polite shards), read each paper as soon as its HTML is there, until the candidates are done,
                the spend cap is reached or the deadline passes;
  5. staging    rebuild and refresh staging again, write the final report.

Safe to stop and start again: finished papers are cached and skipped. Model calls wait out rate limits.

  python leaderboards/scripts/overnight.py [--hours 10] [--cap-boards 120] [--cap-corpus 260] [--skip-validate]
"""
import argparse
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import corpus_candidates as cc  # noqa: E402
import eval_policies as ep  # noqa: E402
import evaluate_gold as eg  # noqa: E402
import gold_prepare as gp  # noqa: E402
import llm  # noqa: E402
import read_papers as rp  # noqa: E402

LB = HERE.parent
BASE = LB.parent
PDFS = Path("C:/Users/hcaesar/av-atlas-pdfs")
LOG = PDFS / "overnight.log"
REPORT = LB / "data" / "overnight_report.md"
PY = sys.executable


def log(msg):
    line = f"{time.strftime('%F %T')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def report(text):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("a", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n\n")


def run(cmd, label, timeout=None):
    log(f"run: {label}")
    t0 = time.time()
    r = subprocess.run(cmd, cwd=str(BASE), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    tail = (r.stdout + r.stderr).strip().splitlines()[-4:]
    log(f"  {label}: exit {r.returncode} in {time.time() - t0:.0f}s; " + " | ".join(t[:160] for t in tail))
    return r.returncode


# --------------------------------------------------------------------------------------------- 1. validate

def phase_validate():
    cfg = gp.config()
    lines = ["## 1. Frozen reader on held-out data (policy final2 = the quoted-evidence version)", ""]
    for name in ("test2", "test"):
        for cmd, label in (([PY, "-u", "leaderboards/scripts/run_pairs.py", name, "--models", "haiku", "sonnet", "--tables", "triage", "--workers", "4"], f"read {name}"),
                           ([PY, "-u", "leaderboards/scripts/arbitrate.py", f"{name}_triage", "--model", "opus"], f"arbitrate {name}")):
            run(cmd, label)
        gold = eg.load_gold(name)
        an = {k: v for k, v in ep.load_analyses(f"{name}_triage").items() if k in gold}
        lines.append(f"### {name}: {len(gold)} gold pairs" + (" (first test set, already seen: not independent)" if name == "test" else " (fresh, never seen before this run)"))
        for pol in ("haiku+sonnet", "sonnet", "final", "final2"):
            res = eg.evaluate(ep.predict(an, cfg, ep.POLICIES[pol]), gold)
            lines.append("    " + eg.summary(res, pol))
            if pol == "final2":
                kinds = {}
                for e in res["errors"]:
                    kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
                lines.append(f"    final2 false-positive kinds: {kinds}")
                lines.append("    final2 false positives: " + "; ".join(f"{e['pair'][0]}/{e['pair'][1]} {e['where'][0]} row {e['where'][1]}" for e in res["errors"][:30]))
        lines.append("")
    report("\n".join(lines))


# --------------------------------------------------------------------------------------------- 2. boards

BOARD_ORDER = ["sceneflow-av2", "sceneflow-challenge", "sceneflow-waymo", "sceneflow-nuscenes", "nuscenes-detection", "nuscenes-tracking",
               "nuscenes-lidar-segmentation", "nuscenes-planning", "nuscenes-prediction", "nuscenes-panoptic", "navsim-planning",
               "occ3d-nuscenes", "semantickitti-segmentation", "cityscapes-segmentation", "carla-leaderboard", "carla-longest6",
               "argoverse2-detection", "waymo-detection"]


def phase_boards(cap):
    cfg = gp.config()
    order = BOARD_ORDER + [b for b in cfg if b not in BOARD_ORDER]
    start = llm.total_usage()["cost"]
    rows = []
    for b in order:
        spent = llm.total_usage()["cost"] - start
        if spent >= cap:
            log(f"boards: cap of ${cap} reached after ${spent:.2f}")
            break
        try:
            res = rp.read_board(b, max_cost=cap - spent, log=log)
            rows.append(res)
        except Exception:
            log(f"boards: {b} failed: {traceback.format_exc()[-400:]}")
    spent = llm.total_usage()["cost"] - start
    report("## 2. Papers behind the boards\n\n" + "\n".join(
        f"    {r['board']:30s} papers {r['papers']:4d}  results {r['results']:5d}  not done {len(r['pending'])}" for r in rows)
        + f"\n\n    spent ${spent:.2f}")


# --------------------------------------------------------------------------------------------- 3 / 5. staging

def phase_staging(label):
    code = run([PY, "-X", "utf8", "leaderboards/scripts/build.py"], f"{label}: build")
    if code == 0:
        code = run([PY, "-X", "utf8", "-u", "scripts/deploy.py", "--preview"], f"{label}: staging preview", timeout=3000)
    report(f"## {label}\n\n    build and staging preview exit code: {code}\n    https://nightrome.github.io/av-atlas-staging/leaderboards/")


# --------------------------------------------------------------------------------------------- 4. corpus

def phase_corpus(cap, deadline):
    papers = cc.load_papers()
    cfg = gp.config()
    cands = {b: cc.candidates(cfg[b], papers, 2019) for b in gp.BOARDS}
    year = {a: y for a, y, _ in papers}
    order = [b for b in BOARD_ORDER if b in cands]
    ids, seen = [], set()
    for b in order:
        for a in sorted(cands[b], key=lambda x: -year.get(x, 0)):
            if a not in seen:
                seen.add(a)
                ids.append(a)
    ids_file = LB / "data" / "corpus_ids.txt"
    ids_file.write_text("\n".join(ids), encoding="utf-8")
    log(f"corpus: {sum(len(v) for v in cands.values())} candidate pairs over {len(ids)} papers")
    fetchers = [subprocess.Popen([PY, "-X", "utf8", "-u", "leaderboards/scripts/fetch_html.py", "--out", str(gp.HTML_DIR), "--delay", "5",
                                  "--ids-file", str(ids_file), "--shard", f"{i}/2"], cwd=str(BASE),
                                 stdout=open(PDFS / f"fetch_corpus_{i}.log", "a"), stderr=subprocess.STDOUT) for i in range(2)]
    start = llm.total_usage()["cost"]
    stats = {}
    idle = 0
    try:
        while time.time() < deadline:
            spent = llm.total_usage()["cost"] - start
            if spent >= cap:
                log(f"corpus: cap of ${cap} reached (${spent:.2f})")
                break
            ok = gp.html_ok()
            before = sum(s["papers"] for s in stats.values())
            for b in order:
                have = [a for a in cands[b] if a in ok]
                if not have or time.time() >= deadline:
                    continue
                try:
                    stats[b] = rp.read_board(b, ids=have, max_cost=cap - (llm.total_usage()["cost"] - start), log=log)
                except Exception:
                    log(f"corpus: {b} failed: {traceback.format_exc()[-400:]}")
            after = sum(s["papers"] for s in stats.values())
            alive = any(p.poll() is None for p in fetchers)
            if not alive and after == before:
                idle += 1
                if idle >= 1:
                    break
            elif after == before:
                time.sleep(600)       # nothing new yet: let the downloads catch up
    finally:
        for p in fetchers:
            if p.poll() is None:
                p.terminate()
    spent = llm.total_usage()["cost"] - start
    report("## 4. Further AV Atlas papers (corpus)\n\n" + "\n".join(
        f"    {b:30s} papers read {s['papers']:5d}  results {s['results']:5d}  pending {len(s['pending'])}" for b, s in stats.items())
        + f"\n\n    spent ${spent:.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=10.0)
    ap.add_argument("--cap-boards", type=float, default=120.0)
    ap.add_argument("--cap-corpus", type=float, default=260.0)
    ap.add_argument("--skip-validate", action="store_true")
    args = ap.parse_args()
    t_start = time.time()
    deadline = t_start + args.hours * 3600
    total0 = llm.total_usage()["cost"]
    report(f"# Overnight run started {time.strftime('%F %T')} (deadline {args.hours} h, caps ${args.cap_boards} boards, ${args.cap_corpus} corpus)")
    steps = []
    if not args.skip_validate:
        steps.append(("validate", phase_validate))
    steps += [("boards", lambda: phase_boards(args.cap_boards)), ("staging 1", lambda: phase_staging("3. Staging after the board papers")),
              ("corpus", lambda: phase_corpus(args.cap_corpus, deadline - 1800)),
              ("staging 2", lambda: phase_staging("5. Staging after the corpus papers"))]
    for name, fn in steps:
        log(f"=== phase {name}")
        try:
            fn()
        except Exception:
            log(f"phase {name} failed: {traceback.format_exc()[-600:]}")
            report(f"## phase {name} FAILED\n\n    {traceback.format_exc()[-400:]}")
    report(f"# Finished {time.strftime('%F %T')}; total model cost this run ${llm.total_usage()['cost'] - total0:.2f}")
    log("overnight run finished")


if __name__ == "__main__":
    main()
