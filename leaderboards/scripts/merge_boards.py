#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Joins boards that turned out to be one benchmark into the first of them, as bdd100k-tracking was made from a val board and
a test board. What is joined:

  benchmarks.json   metrics (the dropped boards' metrics the kept board lacks are added; --rename gives the kept board's id
                    for a metric both call differently), dataset_match words, extra_papers (without duplicates). The kept
                    board's own text (dataset, task, description, not_this) is not touched: edit it afterwards. Boards whose
                    sources or other settings differ are refused, they need a decision by hand.
  stored readings   data/analysis/prod/<board>/<arXiv id>.json of the dropped boards go to the kept board with the metric
                    ids renamed and the rule columns worked out again for the joined metrics. A paper both boards read keeps
                    its tables once (the kept board's reading of a table wins unless it holds fewer answers).
                    No model is called; the next read_papers.py run of the kept board decides the rows again from them.
  files             the dropped boards' raw, built and paper-row files go to --backup (or are deleted without it).

  python leaderboards/scripts/merge_boards.py KEEP DROP [DROP ...] [--rename DROP:OLD=NEW ...] [--backup DIR] [--dry-run]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LB = HERE.parent
CONFIG = LB / "benchmarks.json"
DATA = LB / "data"
PROD = DATA / "analysis" / "prod"
MODELS_THAT_ANSWER = ("sonnet", "opus")
MUST_MATCH = ("sources", "split_words", "metric_match", "table_match", "facets", "presets", "breakdowns", "union_of", "hidden", "default_metrics")


def merge_config(keep, drops, renames=None):
    """The kept board's config joined with the dropped ones. `renames` is {dropped id: {its metric id: the kept board's id}}.
    Returns (new config, notes); raises ValueError for what cannot be joined without a decision."""
    renames = renames or {}
    out = json.loads(json.dumps(keep))
    notes = []
    for d in drops:
        for key in MUST_MATCH:
            if d.get(key) and d.get(key) != out.get(key):
                raise ValueError(f"{d['id']}: {key} differs from {out['id']}, join by hand")
        rename = renames.get(d["id"], {})
        have = {m["id"]: m for m in out["metrics"]}
        for m in d["metrics"]:
            mid = rename.get(m["id"], m["id"])
            if mid in have:
                if have[mid]["direction"] != m["direction"]:
                    raise ValueError(f"{d['id']}: metric {m['id']} runs the other way than {mid} of {out['id']}")
                continue
            if m["id"] in rename:
                raise ValueError(f"{d['id']}: {m['id']} is renamed to {mid}, which {out['id']} does not have")
            out["metrics"].append(dict(m))
            have[mid] = m
            notes.append(f"metric {mid} added from {d['id']}")
        words = (out.get("dataset_match") or "").split()
        for w in (d.get("dataset_match") or "").split():
            if w not in words:
                words.append(w)
        if words:
            out["dataset_match"] = " ".join(words)
        known = {p["arxiv_id"] for p in out.get("extra_papers", [])}
        extra = list(out.get("extra_papers", []))
        for p in d.get("extra_papers", []):
            if p["arxiv_id"] not in known:
                known.add(p["arxiv_id"])
                extra.append(p)
        if extra:
            out["extra_papers"] = sorted(extra, key=lambda p: p["arxiv_id"])
    return out, notes


def rename_metrics(analysis, rename):
    """Metric ids of the column maps (the rules' and every model's) renamed in place."""
    def fix(cols):
        return {c: rename.get(m, m) for c, m in cols.items()} if isinstance(cols, dict) else cols
    for rec in analysis["analyses"]:
        rec["rule_columns"] = fix(rec.get("rule_columns"))
        for entry in rec.get("models", {}).values():
            ans = entry.get("answer")
            if isinstance(ans, dict) and "columns" in ans:
                ans["columns"] = fix(ans["columns"])


def answers_of(rec):
    """How many of the readers gave a real answer for the table. A reader that was left out of it (no result in the gate's
    reading) or whose call failed does not count: two readings of one table that both look complete can still differ in
    whether anyone found a result in it."""
    return sum(1 for m in MODELS_THAT_ANSWER if (rec.get("models", {}).get(m) or {}).get("answer"))


def join_analyses(kept, other, board):
    """Two stored readings of one paper as one: every table once, the kept board's reading of a table unless the other
    holds more answers; read_by is what both have in common (a table read by fewer readers decides with the earlier policy)."""
    by_id = {r["table"]: r for r in kept["analyses"]}
    for rec in other["analyses"]:
        mine = by_id.get(rec["table"])
        if mine is None or answers_of(rec) > answers_of(mine):
            by_id[rec["table"]] = rec
    order = [r["table"] for r in kept["analyses"]] + [r["table"] for r in other["analyses"] if r["table"] not in {x["table"] for x in kept["analyses"]}]
    out = dict(kept, board=board, analyses=[by_id[t] for t in order])
    out["read_by"] = sorted(set(kept.get("read_by", ())) & set(other.get("read_by", ())))
    out["tables_total"] = max(kept.get("tables_total", 0), other.get("tables_total", 0))
    return out


def work_out_rules(analysis, bench):
    """The rules' column maps worked out again for the kept board's metrics (a table read for another board has the other
    board's metrics only)."""
    import gold_prepare as gp
    import read_tables as rt
    tables = {t["id"]: t for t in gp.paper_tables(analysis["arxiv_id"])["tables"]}
    for rec in analysis["analyses"]:
        t = tables.get(rec["table"])
        if t is None or not rec.get("hrows"):
            continue
        rec["rule_columns"] = rt.rule_columns(bench, rec["headers"])
        rec["rule_col_split"] = rt.rule_col_split(t, rec["headers"], rec["rule_columns"])


def move_readings(keep_id, drop_id, rename, bench, dry_run=False):
    """The stored readings of a dropped board for the kept board. Returns (papers moved, papers joined)."""
    src, dst = PROD / drop_id, PROD / keep_id
    moved = joined = 0
    for f in sorted(src.glob("*.json")) if src.is_dir() else []:
        other = json.loads(f.read_text(encoding="utf-8"))
        rename_metrics(other, rename)
        target = dst / f.name
        if target.exists():
            kept = json.loads(target.read_text(encoding="utf-8"))
            result = join_analyses(kept, other, keep_id)
            joined += 1
        else:
            result = dict(other, board=keep_id)
            moved += 1
        work_out_rules(result, bench)
        if not dry_run:
            dst.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return moved, joined


def board_files(board_id):
    files = sorted(p for p in (DATA / "raw").glob(f"{board_id}.*"))
    files += [p for p in [DATA / "built" / f"{board_id}.json", DATA / "built" / f"{board_id}.curves.json",
                          DATA / "paper_rows" / f"{board_id}.json"] if p.exists()]
    return files


def remove_board_data(board_id, backup, dry_run=False):
    """The dropped board's files and stored readings, copied to `backup` first when one is given."""
    n = 0
    for p in board_files(board_id) + ([PROD / board_id] if (PROD / board_id).is_dir() else []):
        n += 1
        if dry_run:
            continue
        if backup:
            dest = Path(backup) / p.relative_to(DATA)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if p.is_dir():
                shutil.copytree(p, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(p, dest)
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    return n


def read_config():
    text = CONFIG.read_bytes().decode("utf-8")
    return json.loads(text), "\r\n" in text


def write_config(cfg, crlf):
    text = json.dumps(cfg, indent=2, ensure_ascii=False)
    CONFIG.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keep")
    ap.add_argument("drop", nargs="+")
    ap.add_argument("--rename", action="append", default=[], help="DROP:OLD=NEW, a metric of the dropped board under the kept board's id")
    ap.add_argument("--backup", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    renames = {}
    for r in args.rename:
        board, pair = r.split(":", 1)
        old, new = pair.split("=", 1)
        renames.setdefault(board, {})[old] = new
    cfg, crlf = read_config()
    boards = {b["id"]: b for b in cfg["benchmarks"]}
    for bid in [args.keep] + args.drop:
        if bid not in boards:
            raise SystemExit(f"no board {bid}")
    merged, notes = merge_config(boards[args.keep], [boards[d] for d in args.drop], renames)
    for n in notes:
        print(" ", n)
    for d in args.drop:
        moved, joined = move_readings(args.keep, d, renames.get(d, {}), merged, args.dry_run)
        print(f"  {d}: {moved} readings moved, {joined} joined with the kept board's, "
              f"{remove_board_data(d, args.backup, args.dry_run)} files and folders removed")
    cfg["benchmarks"] = [merged if b["id"] == args.keep else b for b in cfg["benchmarks"] if b["id"] not in args.drop]
    if not args.dry_run:
        write_config(cfg, crlf)
    print(f"{args.keep}: {len(merged['metrics'])} metrics, {len(merged.get('extra_papers', []))} extra papers"
          f"{' (dry run, nothing written)' if args.dry_run else ''}")


if __name__ == "__main__":
    main()
