#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fills the facet tags of leaderboard entries (facets.json: supervision, test_time, ...).

A tag is only set when there is evidence for it, so a wrong tag is rarer than a missing one. An entry
without a tag shows as "Not stated" on the page. Evidence, in this order:

  1. Tags the source itself carries (a raw paper-table entry may hold `tags`; the table reader sets the
     test-time, future-frames and privileged tags of a paper's own rows).
  2. The AV2 scene flow page writes its track into the method's name ("... unsupervised"); that is read as
     it stands. It is the only text rule.
  3. The paper behind the entry (arXiv id), for entries that are the paper's own method: a model is shown
     the title and abstract (and the most relevant sentences of the paper when the arXiv HTML has been
     downloaded) and must answer with a value AND a sentence copied from that text. The model decides what
     the paper says; the code only checks that the value is an allowed one and that the sentence really
     occurs in the text. A paper the model finds unclear stays untagged. Decisions are cached per arXiv id
     in leaderboards/data/tags_<facet>.json, so a rerun costs nothing and the file shows why a paper was
     left out.

build.py reads the cache; it never calls the model. Facets with a question: supervision, future_frames.

Usage:
  python leaderboards/scripts/tag_entries.py [--facet supervision] [--boards ID ...] [--max-calls 60] [--dry-run]
  python leaderboards/scripts/tag_entries.py --recheck         # judge the cached answers again, no model call
  python leaderboards/scripts/tag_entries.py --report          # counts and untagged entries from the built files
"""
import argparse
import json
import re
import sys
import threading
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
LB = HERE.parent
BASE = LB.parent
DATA = LB / "data"
TABLES = DATA / "tables"
BUILT = DATA / "built"
CORPUS = BASE / "data" / "papers_full.json"
HTML_DIR = Path("C:/Users/hcaesar/av-atlas-pdfs/html")
MODEL = "sonnet"
MAX_CALLS = 100
MIN_QUOTE = 25          # characters; a shorter "proof" proves nothing
SENTENCE_LIMIT = 420    # characters kept per selected sentence
SELECT = 16             # sentences of the paper body shown next to the abstract
TEXT_RANK = {None: 0, "abstract": 1, "html": 2}
PROMPT_VERSION = 3      # a paper left untagged is asked again when this has gone up


# --- text helpers ------------------------------------------------------------------

def norm(text):
    """Lower case, one space between words, typographic quotes/dashes/ligatures flattened."""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def quote_in_text(quote, text):
    """True when the quote occurs verbatim in the text (whitespace, case and typographic marks aside)."""
    q = norm(quote)
    return len(q) >= MIN_QUOTE and q in norm(text)


# --- what a name says --------------------------------------------------------------

# The official AV2 scene flow page writes the track into the method's name ("SeFlow unsupervised"). That is read as it
# stands; it is the only text rule here. Everything that needs reading a paper is decided by a model (below).
UNSUP_RE = re.compile(r"self[- ]?supervis|\bunsupervis", re.I)
# "supervised" on its own; self-/un-/semi-/weakly-supervised do not count
NOT_SUP_RE = re.compile(r"\b(?:un|self[- ]?|semi[- ]?|weakly[- ]?|partially[- ]?)supervis\w*", re.I)
SUP_RE = re.compile(r"(?<![\w-])supervised\b", re.I)
TTO_RE = re.compile(r"test[- ]time optimi[sz]ation", re.I)


def supervision_name_rule(text):
    """The word in an entry's own name or notes; None when there is none or the words contradict each other."""
    t = text or ""
    found = []
    if UNSUP_RE.search(t):
        found.append("unsupervised")
    if SUP_RE.search(NOT_SUP_RE.sub(" ", t)):
        found.append("supervised")
    if TTO_RE.search(t):
        found.append("test_time_opt")
    return found[0] if len(found) == 1 else None


# --- what a model is asked about a paper ---------------------------------------------------

OWN_METHOD = ("Answer for the method the paper proposes, not for methods it compares with or cites: a sentence about other "
              "methods does not count.")

SPECS = {
    "supervision": {
        "question": "How was the paper's own proposed method trained?",
        "answers": {
            "supervised": "trained with human-annotated ground-truth labels (for example ground-truth scene flow)",
            "unsupervised": "trained without human labels: self-supervised, label-free, or trained on pseudo-labels from a label-free method",
            "test_time_opt": "not trained: the result is found by optimisation on every test scene",
            "unclear": "the text does not say",
        },
        "guidance": OWN_METHOD + " Ground truth that results are measured against is not supervision; only labels used for training count.",
        "name_rule": supervision_name_rule,
        # sentences of the paper body that say something about it: (strong cue, weak cue)
        "cues": (re.compile(r"supervis|ground[- ]?truth (?:scene[- ]flow|flow|labels?|annotations?)|human[- ]annotat|label[- ]?free|"
                            r"pseudo[- ]?label|test[- ]time optimi|run[- ]?time optimi|without (?:any )?(?:human |manual )?(?:labels?|annotations?)", re.I),
                 re.compile(r"\btrain(?:ed|ing|s)?\b|\bloss\b|\blabels?\b|\bannotat", re.I)),
    },
    "future_frames": {
        "question": "Does the paper's own proposed method use frames after the one it predicts for?",
        "answers": {
            "offline": "yes: when it runs, it takes later frames or the whole recorded sequence as input (offline, off-board, non-causal)",
            "online": "no: it uses only the current and past frames (online, causal), or the paper says it uses no future frames",
            "both": "the paper presents or evaluates both an online and an offline version of its method",
            "unclear": "the text does not say",
        },
        "untagged": ("both",),                 # a paper with both versions says nothing about one row, so no row is tagged
        "guidance": OWN_METHOD + " Use \"offline\" only for later frames used as input at test time. It is not offline when future frames "
                    "only appear in training (targets, labels, augmentation), when the model predicts future states or features from past "
                    "frames, when a bidirectional layer runs inside the network on something other than later frames, or when \"offline\" "
                    "is about a dataset, a map or reinforcement learning. Use \"online\" only when the text says the method is online or "
                    "causal or uses only past frames. Use \"both\" when the paper has an online and an offline version; otherwise \"unclear\".",
        # sentences of the paper body about it, picked to fit the prompt: (strong cue, weak cue)
        "cues": (re.compile(r"future (?:frames?|point clouds?|observations?|information|context)|offline|off-?board|bi-?directional|non-?causal|"
                            r"\bonline\b|\bcausal\b|past and future|(?:entire|whole|full) (?:sequence|track)", re.I),
                 re.compile(r"\bframes?\b|\bsequences?\b|\btemporal\b|\btrack", re.I)),
    },
    # not a dropdown of its own: the inputs of an entry whose source does not say (the Inputs column and filter)
    "modality": {
        "question": "Which sensors does the paper's own proposed method take as input?",
        "answers": {
            "camera": "cameras only", "lidar": "LiDAR only", "radar": "radar only",
            "camera+lidar": "cameras and LiDAR", "camera+radar": "cameras and radar", "lidar+radar": "LiDAR and radar",
            "camera+lidar+radar": "cameras, LiDAR and radar",
            "unclear": "the text does not say",
        },
        "guidance": OWN_METHOD + " Name the sensors the method uses at test time. A method that only uses a LiDAR-trained teacher "
                    "for training but runs on cameras is camera only. Maps, GPS and IMU are not sensors for this question.",
        "cues": (re.compile(r"camera|lidar|li-dar|radar|point clouds?|multi-?view|surround-?view|image|sensor|modalit|bird.s.eye", re.I),
                 re.compile(r"\binput|\bfus(?:e|ion)\b|\bdetect|\bbackbone", re.I)),
    },
}


def name_rule(facet, text):
    rule = (SPECS.get(facet) or {}).get("name_rule")
    return rule(text) if rule else None


# --- cache -------------------------------------------------------------------------

def cache_path(facet):
    return DATA / f"tags_{facet}.json"


def load_cache(facet):
    try:
        return json.loads(cache_path(facet).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_cache(facet, cache):
    cache_path(facet).parent.mkdir(parents=True, exist_ok=True)
    cache_path(facet).write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


# --- what build.py uses --------------------------------------------------------------

def paper_level_ok(entry, kind):
    """May the decision about the entry's paper stand for the entry? Only when the entry is that paper's own
    method: a row of the official page that links the paper, or a row the paper marks as its own. A baseline
    row copied from another paper's table is not."""
    if kind == "extracted":
        return bool(entry.get("own_row"))
    return kind == "official"


def entry_tags(entry, facet_ids, caches, kind="official"):
    """{facet: value} for one source entry: its own tags, then the rule on its name and notes, then the
    cached decision about its paper."""
    tags = {f: v for f, v in (entry.get("tags") or {}).items() if f in facet_ids and v}
    text = " ".join(x for x in (entry.get("name"), entry.get("methodology")) if x)
    aid = entry.get("arxiv_id")
    for f in facet_ids:
        if f in tags:
            continue
        value = name_rule(f, text)
        if not value and aid and paper_level_ok(entry, kind):
            value = ((caches.get(f) or {}).get(aid) or {}).get("value")
        if value:
            tags[f] = value
    return tags


def fill_modality(per_source, source_defs, cache=None):
    """Gives an entry whose source does not say which sensors it uses the answer found for its paper (only for the paper's
    own method). In place; returns the number of entries filled."""
    cache = load_cache("modality") if cache is None else cache
    filled = 0
    for sid, rows in per_source.items():
        kind = source_defs.get(sid, {}).get("kind")
        for e in rows:
            if e.get("modality") or not e.get("arxiv_id") or not paper_level_ok(e, kind):
                continue
            value = (cache.get(e["arxiv_id"]) or {}).get("value")
            if value in SPECS["modality"]["answers"] and value != "unclear":
                e["modality"] = value.split("+")
                filled += 1
    return filled


def attach(per_source, facet_ids, source_defs):
    """Sets entry["tags"] on every source entry of a board (in place)."""
    if not facet_ids:
        return
    caches = {f: load_cache(f) for f in facet_ids}
    for sid, rows in per_source.items():
        kind = source_defs.get(sid, {}).get("kind")
        for e in rows:
            e["tags"] = entry_tags(e, facet_ids, caches, kind)


# --- reading the paper ---------------------------------------------------------------

def corpus_records(ids):
    """{arxiv id: {"title", "abstract"}} from the AV Atlas corpus. One read of the file and no parse of the
    whole of it: each paper is one indented object, cut out around the place its arXiv link occurs."""
    out = {}
    if not ids or not CORPUS.exists():
        return out
    text = CORPUS.read_text(encoding="utf-8")
    for aid in ids:
        pos = 0
        while aid not in out:
            i = text.find("arxiv.org/abs/" + aid, pos)
            if i < 0:
                break
            pos = i + 1
            start, end = text.rfind("\n  {\n", 0, i), text.find("\n  }", i)
            if start < 0 or end < 0:
                continue
            try:
                rec = json.loads(text[start + 1:end + 4])
            except ValueError:
                continue
            if rec.get("abstract"):
                out[aid] = {"title": rec.get("title") or "", "abstract": rec["abstract"]}
    return out


def table_cache_text(aid):
    """Title, abstract and body from the parsed HTML cache (written by gold_prepare.paper_tables), else None."""
    path = TABLES / f"{aid}.json"
    if not path.exists() and (HTML_DIR / f"{aid}.html").exists():
        try:
            sys.path.insert(0, str(HERE))
            import gold_prepare  # needs beautifulsoup4; the cache file is read without it
            gold_prepare.paper_tables(aid)
        except Exception:
            return None
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    abstract, body = p.get("abstract") or "", p.get("body") or ""
    if not abstract and not body:
        return None
    if abstract and body.startswith(abstract[:100]):
        body = body[len(abstract):]  # the body starts with the abstract again
    return {"title": p.get("title") or "", "abstract": abstract, "body": body.strip()}


def paper_text(aid, corpus=None):
    """({"title", "abstract", "body"}, kind) with kind "html" or "abstract"; (None, None) when nothing is known."""
    t = table_cache_text(aid)
    if t:
        return t, "html"
    rec = (corpus if corpus is not None else corpus_records([aid])).get(aid)
    if rec:
        return {"title": rec["title"], "abstract": rec["abstract"], "body": ""}, "abstract"
    return None, None


def select_sentences(body, cues, n=SELECT):
    """The n sentences of a paper body that most clearly speak about the facet, in reading order.
    A strong cue counts 3, a weak one 1; ties go to the earlier sentence (the introduction)."""
    strong, weak = cues
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", body or "") if s.strip()]
    scored = []
    for i, s in enumerate(sentences):
        score = 3 * len(strong.findall(s)) + min(2, len(weak.findall(s)))
        if score >= 3:
            scored.append((-score, i, s[:SENTENCE_LIMIT]))
    return [s for _, _, s in sorted(sorted(scored)[:n], key=lambda x: x[1])]


def join_text(t, facet="supervision"):
    """What the model is shown: title, abstract and, when the paper body is known, its most relevant sentences."""
    parts = [("Title: " + t["title"]) if t.get("title") else "", ("Abstract: " + t["abstract"]) if t.get("abstract") else ""]
    picked = select_sentences(t.get("body"), SPECS[facet]["cues"])
    if picked:
        parts.append("Sentences from the paper:\n" + "\n".join(picked))
    return "\n".join(p for p in parts if p)


def build_prompt(facet, text):
    spec = SPECS[facet]
    answers = "\n".join(f"{k}: {v}" for k, v in spec["answers"].items())
    return (f"{spec['question']}\n{spec['guidance']}\nAnswer with one of these values:\n{answers}\n\n"
            'Reply with JSON only: {"value": "<one value>", "quote": "<sentence>"}.\n'
            '"quote" must be one sentence copied exactly, character for character, from the text below, that shows the '
            "value for the paper's own method. If the value is unclear, use an empty quote.\n\n"
            f"TEXT:\n{text}")


def verify(facet, t, answer):
    """A model answer ({"value", "quote"}) stands when the value is one of the allowed ones and the quote it gives
    really occurs in the text it was shown. Whether the quote means what the model says is the model's call.
    Returns (accepted value or None, reason)."""
    text = join_text(t, facet)
    value, quote = str((answer or {}).get("value") or "").strip(), str((answer or {}).get("quote") or "").strip()
    if value not in SPECS[facet]["answers"]:
        return None, "unexpected value"
    if value == "unclear" or value in SPECS[facet].get("untagged", ()):
        return None, "model says " + value
    if not quote_in_text(quote, text):
        return None, "quote is not in the text"
    return value, ""


def decide(facet, t, kind, ask):
    """Ask the model about one paper and check the answer. Returns the cache record."""
    obj, usage = ask(build_prompt(facet, join_text(t, facet)), model=MODEL, tag="tag:" + facet)
    rec = {"value": None, "text": kind, "model": MODEL, "v": PROMPT_VERSION, "date": time.strftime("%Y-%m-%d")}
    if not isinstance(obj, dict):
        rec["why"] = "no usable answer" + ((": " + usage["error"]) if usage.get("error") else "")
        return rec
    rec["answer"], rec["quote"] = str(obj.get("value") or "").strip(), str(obj.get("quote") or "").strip()
    rec["value"], why = verify(facet, t, obj)
    if why:
        rec["why"] = why
    return rec


# --- command line ----------------------------------------------------------------------

def facet_boards(cfg, facet, only=None):
    import build
    shared = build.load_facets()
    out = []
    for bench in cfg["benchmarks"]:
        if only and bench["id"] not in only:
            continue
        _, defs = build.resolve_facets(bench, shared)
        if facet in defs or facet == "modality":          # every board has inputs
            out.append(bench)
    return out


def candidates(per_source, facet, source_defs):
    """Entries that need the paper: nothing else decides them, and they are the paper's own method.
    Returns {arxiv id: [entry names]}."""
    caches = {facet: {}}
    out = {}
    for sid, rows in per_source.items():
        kind = source_defs.get(sid, {}).get("kind")
        for e in rows:
            aid = e.get("arxiv_id")
            if not aid or not paper_level_ok(e, kind):
                continue
            if facet == "modality":
                if e.get("modality"):
                    continue
            elif entry_tags(e, [facet], caches, kind).get(facet):
                continue
            out.setdefault(aid, []).append(e["name"])
    return out


def run(args):
    import build
    cfg = json.loads(build.CONFIG.read_text(encoding="utf-8"))
    spec = SPECS.get(args.facet)
    if not spec:
        raise SystemExit(f"no rules for facet {args.facet!r} yet; known: {', '.join(SPECS)}")
    boards = facet_boards(cfg, args.facet, args.boards)
    if not boards:
        raise SystemExit(f"no board switches on the facet {args.facet!r}")
    need = {}
    for bench in boards:
        per_source, _, source_defs = build.load_sources(bench, cfg)
        import paper_titles
        paper_titles.fill_missing_papers(per_source)             # papers found from a link or a README
        for aid, names in candidates(per_source, args.facet, source_defs).items():
            need.setdefault(aid, []).extend(names)
    cache = load_cache(args.facet)
    corpus = corpus_records([a for a in need if not table_cache_text(a)])
    todo = []
    for aid in sorted(need):
        t, kind = paper_text(aid, corpus)
        old = cache.get(aid)
        if old and (old.get("value") or (TEXT_RANK[kind] <= TEXT_RANK[old.get("text")] and old.get("v", 1) >= PROMPT_VERSION)):
            continue  # decided, or nothing better to read or ask than last time
        todo.append((aid, t, kind))
    print(f"{len(need)} papers behind {len(boards)} boards, {len(need) - len(todo)} already decided, {len(todo)} to ask")
    calls = 0
    asks = []
    for aid, t, kind in todo:
        names = ", ".join(sorted(set(need[aid]))[:3])
        if t is None:
            cache[aid] = {"value": None, "text": None, "why": "no text available", "date": time.strftime("%Y-%m-%d")}
            print(f"  {aid}: no text ({names})")
        elif args.dry_run:
            print(f"  {aid}: would ask on the {kind} ({names})")
        elif len(asks) >= args.max_calls:
            print(f"  stopped: {args.max_calls} model calls used")
            break
        else:
            asks.append((aid, t, kind, names))
    if asks:
        import llm
        from concurrent.futures import ThreadPoolExecutor
        lock = threading.Lock()

        def ask_one(item):
            aid, t, kind, names = item
            rec = decide(args.facet, t, kind, llm.ask_json)
            with lock:                                  # one writer at a time: the cache file is rewritten after every answer
                cache[aid] = rec
                save_cache(args.facet, cache)
                print(f"  {aid}: {rec['value'] or 'untagged'} ({rec.get('why') or 'ok'}; {kind}; {names})", flush=True)
            return 1

        with ThreadPoolExecutor(max(1, args.workers)) as pool:
            calls = sum(pool.map(ask_one, asks))
    if not args.dry_run:
        save_cache(args.facet, cache)
    print(f"{calls} model calls; cache: {cache_path(args.facet)}")


def recheck(args):
    """Judges the answers already in the cache again with the current keyword rules. No model call."""
    cache = load_cache(args.facet)
    corpus = corpus_records([a for a in cache if not table_cache_text(a)])
    changed = 0
    for aid, rec in sorted(cache.items()):
        t, _ = paper_text(aid, corpus)
        if "answer" not in rec or t is None or rec.get("v", 1) != PROMPT_VERSION:
            continue
        value, why = verify(args.facet, t, {"value": rec["answer"], "quote": rec.get("quote")})
        if value != rec.get("value"):
            changed += 1
            print(f"  {aid}: {rec.get('value')} -> {value} ({why or 'ok'})")
            rec["value"] = value
            rec.pop("why", None)
            if why:
                rec["why"] = why
    save_cache(args.facet, cache)
    print(f"{changed} decisions changed")


def report(args):
    """Entries per value and the untagged ones, from the built files."""
    cfg = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))
    for bench in facet_boards(cfg, args.facet, args.boards):
        f = BUILT / f"{bench['id']}.json"
        if not f.exists():
            continue
        entries = json.loads(f.read_text(encoding="utf-8"))["entries"]
        counts = {}
        for e in entries:
            v = (e.get("tags") or {}).get(args.facet) or "not stated"
            counts[v] = counts.get(v, 0) + 1
        print(bench["id"], len(entries), dict(sorted(counts.items())))
        for e in entries:
            if not (e.get("tags") or {}).get(args.facet):
                print("    untagged:", e["method"], "|", e.get("arxiv_id") or "-", "|", e["split"])


def main():
    global MODEL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--facet", default="supervision")
    ap.add_argument("--boards", nargs="*")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--workers", type=int, default=4, help="papers asked at the same time")
    ap.add_argument("--model", default=MODEL, help="the model asked about each paper (default %s)" % MODEL)
    ap.add_argument("--report", action="store_true", help="counts per value and the untagged entries, from the built files")
    ap.add_argument("--recheck", action="store_true", help="judge the cached answers again with the current rules (no model call)")
    args = ap.parse_args()
    MODEL = args.model
    sys.path.insert(0, str(HERE))
    (report if args.report else recheck if args.recheck else run)(args)


if __name__ == "__main__":
    main()
