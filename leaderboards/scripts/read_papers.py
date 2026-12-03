#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the papers behind a leaderboard and writes their own results to leaderboards/data/raw/<board>.paper.json,
the file build.py reads as the "paper" source.

Per paper (arXiv HTML must be downloaded, see fetch_html.py):
  1. triage     one cheap model call keeps the tables that could report the benchmark;
  2. read       two readers (sonnet, opus) read each kept table: which columns are which metrics, which split
                (with quoted evidence), which rows are the paper's own method and its variants, tags such as
                test-time augmentation. Sonnet reads every kept table and opus only the tables on which sonnet's
                reading gives a result (--no-gate: all of them): where sonnet claims nothing, two agreeing readers
                cannot either, so the decisions are the same and most opus calls are saved (four of five on
                the dev set, three of four on the stored papers);
  3. decide     a result is written only where the decision policy accepts it, by default (final4) where both
                readers agree (see decide.py / eval_policies.py).
Numbers are copied from the table cells as printed, never typed by a model.

Safe to stop and restart: every finished paper is stored in data/analysis/prod/<board>/ and skipped next time. A
paper whose model calls failed is not stored and is tried again at the end of the board. A paper that was stored
when haiku and sonnet were the readers is read again only by asking the readers it lacks (opus on each kept table;
answers already cached cost nothing); until then it keeps being decided with the earlier policy (LEGACY_POLICY).

  python leaderboards/scripts/read_papers.py nuscenes-detection [--limit 20] [--max-cost 40]
"""
import argparse
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arbitrate as ab  # noqa: E402
import build as bl  # noqa: E402
import decide as dc  # noqa: E402
import eval_policies as ep  # noqa: E402
import find_splits as fs  # noqa: E402
import gold_prepare as gp  # noqa: E402
import llm  # noqa: E402
import read_tables as rt  # noqa: E402
import run_pairs as rp  # noqa: E402

LB = HERE.parent
RAW = LB / "data" / "raw"
PROD = LB / "data" / "analysis" / "prod"
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)
DEFAULT_MODELS = ("sonnet", "opus")
GATE = "sonnet"                    # reads every kept table; the others only those it claims (ab.add_models)
DEFAULT_POLICY = "final5"          # sonnet and opus must agree, and a split the whole paper states is used, see eval_policies.py
SCAN = "prod"                      # the folder (data/analysis/<SCAN>_scan) that holds the scans of whole papers, see find_splits.py
LEGACY_POLICY = "final3"           # haiku and sonnet agree, then sonnet and opus on the disputed tables: papers read before the switch
SOURCE_DEFAULTS = {"role": ("haiku",), "cols": ("rules", "haiku"), "rows": ("rules", "haiku"), "split": ("rules", "haiku")}   # as in decide.decide_table


def policy_readers(policy):
    """The models whose answers a policy (one dict, or a list of tiers) reads. "rules" is code, not a model."""
    out = set()
    for pol in (policy if isinstance(policy, list) else [policy]):
        for key, default in SOURCE_DEFAULTS.items():
            out.update(pol.get(key, default))
    out.discard("rules")
    return out


def policy_for(analysis, policy_name=DEFAULT_POLICY):
    """The policy a stored analysis is decided with: the one asked for when analyse() has recorded (key "read_by") that the
    readers it needs read every kept table, else LEGACY_POLICY. A paper stored before the switch has no record, so it keeps
    its earlier decision until read_papers.py reads it again, even when opus happens to have answered all its tables."""
    needed = policy_readers(ep.POLICIES[policy_name])
    return policy_name if needed <= set(analysis.get("read_by", ())) and complete(analysis, needed) else LEGACY_POLICY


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


def facet_tags(tags):
    """The reader's true/false tags as the facet values the leaderboard dropdowns use (facets.json).
    A tag the table does not state stays out, so the dropdown shows it as Not stated."""
    out = {}
    tta, ens = tags.get("tta"), tags.get("ensemble")
    if tta and ens:
        out["test_time"] = "both"
    elif tta:
        out["test_time"] = "tta"
    elif ens:
        out["test_time"] = "ensemble"
    elif tta is False and ens is False:
        out["test_time"] = "none"
    if tags.get("future_frames") is not None:
        out["future_frames"] = "offline" if tags["future_frames"] else "online"
    if tags.get("privileged") is not None:
        out["privileged"] = "yes" if tags["privileged"] else "no"
    return out


def caption_tags(bench, table):
    """Facet values a table's own caption or notes state, for the facets a board defines with `caption_words`
    ({"subset": {"values": {...}, "caption_words": {"subset_a": ["subset_A", "SubsetA"]}}} in benchmarks.json): the value whose words the
    text names, when it names exactly one of them. A caption that names two (a table of both subsets) or none gives no tag: such a
    row shows as Not stated, a value is never guessed."""
    text = " ".join(x for x in (table.get("caption"), table.get("notes")) if x)
    out = {}
    for item in bench.get("facets", []):
        if not isinstance(item, dict) or not item.get("caption_words"):
            continue
        hits = [v for v, words in item["caption_words"].items()
                if any(re.search(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])", text, re.I) for w in words)]
        if len(hits) == 1:
            out[item["id"]] = hits[0]
    return out


def tags_by_table(bench, arxiv_id):
    """{table id: tags stated by its caption} for a paper, empty for a board without caption-based facets."""
    if not any(isinstance(f, dict) and f.get("caption_words") for f in bench.get("facets", [])):
        return {}
    return {t["id"]: caption_tags(bench, t) for t in gp.paper_tables(arxiv_id)["tables"]}


NAME_PROMPT = """Paper: {title}
Abstract: {abstract}

What short name does the paper give to the method it proposes? It is usually an acronym or a model name (for example "PointPillars" or "FlowNet"), not the title and not a task. Return ONLY one JSON object: {{"name": "<name>"}}, or {{"name": null}} when the paper names none or proposes a dataset, a benchmark or an analysis."""
NAMES_FILE = PROD / "method_names.json"
_names_lock = threading.Lock()


def own_method_name(aid, title, abstract, model="haiku"):
    """The name a paper gives its own method, from one cheap call per paper, cached in data/analysis/prod/method_names.json.
    "" when the paper names none."""
    with _names_lock:
        names = json.loads(NAMES_FILE.read_text(encoding="utf-8")) if NAMES_FILE.exists() else {}
    if aid in names:
        return names[aid]
    ans, _, _ = rt.model_call(NAME_PROMPT.format(title=title, abstract=(abstract or "")[:1200]), model, f"name:{aid}")
    if not isinstance(ans, dict):
        return ""                                       # no usable answer: not cached, tried again next time
    name = str(ans.get("name") or "").strip()
    name = name if 2 <= len(name) <= 30 and len(name.split()) <= 4 else ""
    with _names_lock:
        names = json.loads(NAMES_FILE.read_text(encoding="utf-8")) if NAMES_FILE.exists() else {}
        names[aid] = name
        NAMES_FILE.parent.mkdir(parents=True, exist_ok=True)
        NAMES_FILE.write_text(json.dumps(names, ensure_ascii=False, indent=0), encoding="utf-8")
    return name


short_title = bl.short_title


def only_a_bracket(label):
    """True when nothing but a bracket is left of a row label once "Ours" is taken away: "(6C)", "Ours (6C)"."""
    return bool(re.fullmatch(r"\([^()]*\)", bl.clean_name(label)))


def lacks_name(label):
    """The row label does not say which method it is: only "Ours" or the like, or only a setup in brackets."""
    name = re.sub(r"\s+", " ", label).strip()
    return bl.is_placeholder_name(name) or not bl.clean_name(name) or only_a_bracket(name)


def method_name(label, title, own=""):
    """The row label, or the paper's own name when the row is only called "Ours" (or "Our proposed method")."""
    name = re.sub(r"\s+", " ", label).strip()
    if bl.is_placeholder_name(name) or not bl.clean_name(name):
        return own or acronym(title) or name
    if only_a_bracket(name):                              # only the setup in brackets, "(6C)": the method's name was lost
        setup = bl.clean_name(name)
        base = own or acronym(title) or short_title(title)
        if not base:
            return name
        return base if base.lower() in setup.lower() else base + " " + setup
    return name


def to_entries(paper_title, arxiv_id, results, own="", table_tags=None):
    out = []
    table_tags = table_tags or {}
    # rows of one paper that would carry the same name on the same split get their setup text as a suffix
    counts = {}
    for r in results:
        k = (method_name(r["method"], paper_title, own), r["split"])
        counts[k] = counts.get(k, 0) + 1
    for r in results:
        raw_name = method_name(r["method"], paper_title, own)
        if counts[(raw_name, r["split"])] > 1:
            raw_name = f"{raw_name} ({r.get('descr') or 'table ' + str(r['table']) + ' row ' + str(r['row'])})"
        r = dict(r, _name=raw_name)
        raw_tags = {k: v for k, v in (r.get("tags") or {}).items() if v is not None}
        out.append({
            "name": r["_name"], "paper_title": paper_title, "arxiv_id": arxiv_id,
            "date": f"20{arxiv_id[:2]}-{arxiv_id[2:4]}-01", "split": r["split"], "values": r["values"],
            "table": r["table"], "row": r["row"], "paper_url": f"https://arxiv.org/abs/{arxiv_id}",
            "tags": {**facet_tags(raw_tags), **table_tags.get(r["table"], {})}, "external_data": raw_tags.get("extra_data"),
            "anchored": bool(r.get("anchored")), "own": True,          # the reader keeps only the paper's own rows
        })
    return out


def complete(analysis, models):
    """Every kept table was read by every model, or a model was left out of it on purpose (ab.answered): a failed call
    leaves answer None and the paper is retried."""
    return all(all(ab.answered(rec, m) for m in models) for rec in analysis["analyses"])


def analyse(aid, bench, models, board_dir, gate=GATE):
    """The paper's stored analysis, read first when there is none. A stored analysis that lacks an answer of one of
    `models` (the paper was read with the earlier readers) is completed by asking those models for the tables
    they have not seen; if that fails the paper counts as incomplete and the stored file stays as it was.
    With a `gate` model among `models` (see ab.add_models), that model reads every kept table and the others only the
    tables it claims; a new paper is read that way too."""
    gate = gate if gate in models and "opus" in models and gate != "opus" else None      # it saves opus calls, nothing else
    f = board_dir / f"{aid}.json"
    stored = f.exists()
    analysis = json.loads(f.read_text(encoding="utf-8")) if stored else rp.analyse_pair(aid, bench, (gate,) if gate else tuple(models), "triage")
    changed = not stored
    if (stored or gate) and not complete(analysis, models):
        changed = ab.add_models(analysis, bench, models, gate) > 0 or changed
    if not complete(analysis, models):
        return analysis, False
    if not stored and "opus" not in models:          # with opus as a reader the arbiter has nothing left to add
        ab.arbitrate_analysis(analysis, bench, "opus")
    read_by = set(analysis.get("read_by", ()))
    if not read_by >= set(models):                   # remember who read every table: policy_for decides with it
        analysis["read_by"] = sorted(read_by | set(models))
        changed = True
    if changed:
        board_dir.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
    return analysis, True


def decide_results(analysis, bench, policy, refs, compared=None):
    """The paper's own results on the board. When `compared` is a list, the other rows of the accepted tables (the methods the
    paper compares with) are added to it: [{"table", "row", "method", "split", "values"}]. The stored scan of the whole paper
    for a table's split (find_splits.py) is put on the tables first; only a policy with scan_split uses it."""
    fs.attach(analysis, SCAN)
    tables = {t["id"]: t for t in gp.paper_tables(analysis["arxiv_id"])["tables"]}
    results = []
    for rec in analysis["analyses"]:
        dc.normalise_analysis(rec)
        seen, other = {}, {}
        for pol in (policy if isinstance(policy, list) else [policy]):
            res, _ = dc.decide_table(rec, tables[rec["table"]], bench, pol, refs=refs)
            for r in res:
                seen.setdefault((r["row"], r["split"]), r)
            for r in rec.get("_compared") or []:
                other.setdefault((r["row"], r["split"]), r)
        results += list(seen.values())
        if compared is not None and seen:
            own = {k[0] for k in seen}
            compared.extend(r for k, r in other.items() if k[0] not in own)
    return results


def scan_for(analysis, bench, policy):
    """Scans the whole paper for the split of its tables that have none, once (find_splits.py), when the policy uses it. A
    failed scan leaves the tables as they are."""
    if any(p.get("scan_split") for p in (policy if isinstance(policy, list) else [policy])):
        try:
            fs.scan_pair(analysis, bench, SCAN)
        except Exception as exc:
            print(f"  scan {bench['id']}/{analysis['arxiv_id']}: {str(exc)[:80]}", flush=True)


def other_papers_refs(bench, by_paper, exclude):
    """Own-method rows read from the board's other papers, on the metric's own scale, in the form the reference check
    wants: [{"split", "values", "method"}]. A baseline row of a table that equals what another paper printed for its
    own method is evidence that both measure the same thing."""
    metrics = {m["id"]: m for m in bench["metrics"]}
    out = []
    for aid, entries in by_paper.items():
        if aid == exclude:
            continue
        for e in entries:
            vals = {k: bl.normalise_value(metrics[k], v, set()) for k, v in e["values"].items() if k in metrics}
            vals = {k: v for k, v in vals.items() if v is not None}
            if vals:
                out.append({"split": e["split"], "values": vals, "method": e["name"]})
    return out


def write_raw(bench, by_paper, policy_name, models):
    """Merge this run's papers into the board's paper file; papers of earlier runs stay."""
    out_file = RAW / f"{bench['id']}.paper.json"
    old = json.loads(out_file.read_text(encoding="utf-8")).get("entries", []) if out_file.exists() else []
    rows = [e for e in old if e.get("arxiv_id") not in by_paper]
    for entries in by_paper.values():
        rows.extend(entries)
    RAW.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps({"entries": rows, "policy": policy_name, "models": models}, ensure_ascii=False), encoding="utf-8")
    return len(rows)


def read_board(board, ids=None, models=DEFAULT_MODELS, policy_name=DEFAULT_POLICY, limit=0, workers=5,
               max_cost=0.0, log=print, gate=GATE, scan_new=True):
    cfg = gp.config()
    bench = cfg[board]
    policy = ep.POLICIES[policy_name]
    lacking = policy_readers(policy) - set(models)
    if lacking:
        raise ValueError(f"policy {policy_name} reads {sorted(policy_readers(policy))}, so {sorted(lacking)} must be among --models")
    papers = board_papers(bench) if ids is None else {a: None for a in ids}
    ok = gp.html_ok()
    todo = [a for a in papers if a in ok]
    if limit:
        todo = todo[:limit]
    log(f"{board}: {len(papers)} papers, {len(todo)} with HTML")
    refs = ep.refs_for(bench)
    start_cost = llm.total_usage()["cost"]
    board_dir = PROD / board
    by_paper, pending = {}, []

    def work(aid):
        if max_cost and llm.total_usage()["cost"] - start_cost > max_cost:
            return aid, None, "budget"
        try:
            analysis, ok_ = analyse(aid, bench, models, board_dir, gate)
        except Exception as exc:           # one broken paper must not stop the night
            return aid, None, f"error {str(exc)[:80]}"
        if not ok_:
            return aid, None, "incomplete"
        if scan_new:
            scan_for(analysis, bench, policy)
        results = decide_results(analysis, bench, policy, refs)
        # the paper's own name for its method is asked for only when a row is called "Ours" or the like
        need = any(lacks_name(r["method"]) for r in results)
        own = own_method_name(aid, analysis["title"], gp.paper_tables(aid).get("abstract")) if need else ""
        return aid, to_entries(analysis["title"], aid, results, own, tags_by_table(bench, aid)), "ok"

    def run(batch):
        with ThreadPoolExecutor(workers) as pool:
            for i, (aid, entries, status) in enumerate(pool.map(work, batch), 1):
                if status == "ok":
                    by_paper[aid] = entries
                else:
                    pending.append((aid, status))
                if i % 25 == 0:
                    write_raw(bench, by_paper, policy_name, list(models))
                    log(f"  {board}: {i}/{len(batch)} papers, {sum(len(v) for v in by_paper.values())} results, {len(pending)} pending")

    run(todo)
    retry = [a for a, s in pending if s not in ("budget",)]
    if retry:
        pending.clear()
        time.sleep(60)
        run(retry)
    # second pass: which tables agree with what the other papers print (needs every paper of the board read first)
    for aid in list(by_paper):
        try:
            analysis, ok_ = analyse(aid, bench, models, board_dir, gate)
        except Exception:
            continue
        if not ok_:
            continue
        results = decide_results(analysis, bench, policy, refs + other_papers_refs(bench, by_paper, aid))
        need = any(lacks_name(r["method"]) for r in results)
        own = own_method_name(aid, analysis["title"], gp.paper_tables(aid).get("abstract")) if need else ""
        by_paper[aid] = to_entries(analysis["title"], aid, results, own, tags_by_table(bench, aid))
    n = write_raw(bench, by_paper, policy_name, list(models))
    stopped = any(s == "budget" for _, s in pending)
    log(f"{board}: {len(by_paper)} papers read, {sum(len(v) for v in by_paper.values())} results, {n} rows in the file, "
        f"{len(pending)} not done{' (budget reached)' if stopped else ''}")
    return {"board": board, "papers": len(by_paper), "results": sum(len(v) for v in by_paper.values()),
            "pending": [a for a, _ in pending], "budget_stop": stopped}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    ap.add_argument("--policy", default=DEFAULT_POLICY)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--max-cost", type=float, default=0.0)
    ap.add_argument("--ids-file", default=None, help="a file with one arXiv id per line instead of the papers behind the board")
    ap.add_argument("--no-gate", action="store_true", help="ask every model about every kept table, not only about the tables sonnet claims")
    ap.add_argument("--no-scan", action="store_true", help="do not scan papers for the split of their tables; use the scans already stored (no model call)")
    args = ap.parse_args()
    ids = None
    if args.ids_file:
        ids = [l.strip() for l in Path(args.ids_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    res = read_board(args.board, ids, tuple(args.models), args.policy, args.limit, args.workers, args.max_cost,
                     log=lambda m: print(m, flush=True), gate=None if args.no_gate else GATE, scan_new=not args.no_scan)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
