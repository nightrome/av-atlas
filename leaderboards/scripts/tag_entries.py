#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fills the facet tags of leaderboard entries (facets.json: supervision, test_time, ...).

A tag is only set when there is evidence for it, so a wrong tag is rarer than a missing one. An entry
without a tag shows as "Not stated" on the page. Evidence, in this order:

  1. Tags the source itself carries (a raw paper-table entry may hold `tags`).
  2. A rule on the entry's own name and notes ("... unsupervised", "self-supervised", "test-time
     optimisation"). The AV2 scene flow page marks its unsupervised track in the name.
  3. The paper behind the entry (arXiv id), for entries that are the paper's own method: a small model is
     shown the title and abstract (and the start of the paper when the arXiv HTML has been downloaded) and
     must answer with a value AND a sentence copied from that text. The answer is kept only when the
     sentence really occurs in the text and a keyword rule agrees with the value; else the paper stays
     untagged. Decisions are cached per arXiv id in leaderboards/data/tags_<facet>.json, so a rerun costs
     nothing and the file shows why a paper was left out.

build.py reads the cache; it never calls the model. Only the supervision facet has rules so far.

Usage:
  python leaderboards/scripts/tag_entries.py [--facet supervision] [--boards ID ...] [--max-calls 60] [--dry-run]
  python leaderboards/scripts/tag_entries.py --recheck         # judge the cached answers again, no model call
  python leaderboards/scripts/tag_entries.py --report          # counts and untagged entries from the built files
"""
import argparse
import json
import re
import sys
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
MODEL = "haiku"
MAX_CALLS = 60
MIN_QUOTE = 25          # characters; a shorter "proof" proves nothing
HEAD_LIMIT = 2500       # title + abstract, where a conflicting statement counts against the answer
SENTENCE_LIMIT = 420    # characters kept per selected sentence
SELECT = 16             # sentences of the paper body shown next to the abstract
TEXT_RANK = {None: 0, "abstract": 1, "html": 2}
PROMPT_VERSION = 2      # a paper left untagged is asked again when this has gone up


# --- text helpers ------------------------------------------------------------------

def norm(text):
    """Lower case, one space between words, typographic quotes/dashes/ligatures flattened."""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def letters(text):
    """Only letters and digits, lower case, with the Greek delta that papers use for "Delta" spelled out."""
    t = norm(text).replace("Δ", "delta").replace("∆", "delta").replace("δ", "delta")
    return re.sub(r"[^a-z0-9]", "", t)


def own_names(t):
    """The method name in a title of the form "Name: what it does", else []."""
    first, sep, _ = (t.get("title") or "").partition(":")
    first = first.strip()
    return [letters(first)] if sep and len(first.split()) == 1 and len(first) >= 3 else []


def quote_in_text(quote, text):
    """True when the quote occurs verbatim in the text (whitespace, case and typographic marks aside)."""
    q = norm(quote)
    return len(q) >= MIN_QUOTE and q in norm(text)


# --- supervision: rules ------------------------------------------------------------

UNSUP_RE = re.compile(
    r"self[- ]?supervis|\bunsupervis|label[- ]?free|annotation[- ]?free|\bzero (?:human )?labels?\b|"
    r"\b(?:without|free of|free from|no need for|not require|does not require|do not require|does not need)\s+"
    r"(?:any |using |requiring |the use of |the need for )?(?:human[- ]|manual |ground[- ]?truth |scene[- ]flow )?"
    r"(?:labels?|labell?ing|annotations?|supervision)\b|"
    r"\b(?:no|zero) (?:human )?(?:labels?|annotations?)\b", re.I)
# "supervised" on its own; self-/un-/semi-/weakly-supervised do not count
NOT_SUP_RE = re.compile(r"\b(?:un|self[- ]?|semi[- ]?|weakly[- ]?|partially[- ]?)supervis\w*", re.I)
SUP_RE = re.compile(r"(?<![\w-])supervised\b", re.I)
# ground truth is also what results are measured against, so it only shows supervision next to a training word
GT_RE = re.compile(r"ground[- ]?truth (?:scene[- ]flow|flow|labels?|annotations?)|human[- ]annotat\w+|"
                   r"annotated (?:scene[- ]flow|flow|data|labels)", re.I)
TRAIN_RE = re.compile(r"\b(?:train(?:ed|ing|s)?|supervis\w+|loss|learn(?:ed|s|ing)?)\b", re.I)
TTO_RE = re.compile(r"test[- ]time optimi[sz]ation|run[- ]?time optimi[sz]ation|per[- ]scene optimi[sz]ation|"
                    r"optimi[sz]ation[- ]based", re.I)
# the sentence speaks for the paper's own method ...
OWN_RE = re.compile(r"\b(?:we|our|ours)\b|\bthis (?:paper|work|method|approach)\b|\bthe proposed\b|\b(?:is|are) trained\b|"
                    r"\btrained (?:with|using|on|from|end-to-end)\b", re.I)
CITED_RE = re.compile(r"\[\s*\d+\s*[,\]]")  # a sentence with reference numbers is about somebody else's work
# ... and not for somebody else's
OTHERS_RE = re.compile(r"outperform|\bthan\b|compared (?:to|with)|\bversus\b|\bvs\b|unlike|whereas|\bprior\b|\bprevious\b|"
                       r"\bexisting\b|\bmost\b|\brecent\b|\bother\b|\bstate-of-the-art (?:methods|approaches)\b|"
                       r"\brequire(?:s)? expensive\b|\bleading\b|\bcommon\b|\btypically\b", re.I)


def has_unsup(text):
    return bool(UNSUP_RE.search(text or ""))


def has_sup(text):
    """The word "supervised" for the thing itself (not un-, self-, semi- or weakly-supervised)."""
    return bool(SUP_RE.search(NOT_SUP_RE.sub(" ", text or "")))


def shows_supervision(text):
    return has_sup(text) or (bool(GT_RE.search(text or "")) and bool(TRAIN_RE.search(text or "")))


def supervision_name_rule(text):
    """Unambiguous words in an entry's own name or notes; None when they are absent or contradict each other."""
    t = text or ""
    found = []
    if has_unsup(t):
        found.append("unsupervised")
    if has_sup(t):
        found.append("supervised")
    if TTO_RE.search(t):
        found.append("test_time_opt")
    return found[0] if len(found) == 1 else None


def supervision_check(value, quote, head, names=()):
    """(accepted, reason) for a model's answer. `quote` is already known to occur in the paper text, `head` is
    its title + abstract and `names` the letters-only method names that count as "the paper's own method".
    A keyword rule has to agree with the value."""
    own = bool(OWN_RE.search(quote)) or any(n in letters(quote) for n in names)
    others = bool(OTHERS_RE.search(quote)) or bool(CITED_RE.search(quote))
    if value == "unsupervised":
        if not has_unsup(quote):
            return False, "quote has no unsupervised wording"
        if others and not own:
            return False, "quote is about other methods"
        return True, ""
    if value == "supervised":
        if not shows_supervision(quote):
            return False, "quote has no supervised wording"
        if has_unsup(quote):
            return False, "quote also has unsupervised wording"
        if not own or others:
            return False, "quote is not clearly about the paper's own method"
        if has_unsup(head):
            return False, "title or abstract also mention unsupervised learning"
        return True, ""
    if value == "test_time_opt":
        if not TTO_RE.search(quote):
            return False, "quote has no test-time optimisation wording"
        if not own or others:
            return False, "quote is not clearly about the paper's own method"
        return True, ""
    return False, "unknown value"


# Future frames: does the method use frames after the one it predicts for (offline, bidirectional, non-causal)?
OFFLINE_RE = re.compile(r"\boffline\b(?!\s*(?:rl\b|reinforcement|training|learning|dataset|data\b|evaluation|metric|map))|\boffl\.|\boff-?board\b|"
                        r"\bnon-?causal\b|\bfuture (?:frames?|point clouds?|observations?|information|context|lidar)\b|"
                        r"\b(?:past and future|future and past) (?:frames?|point clouds?|observations?|context|information)\b", re.I)
# using later frames only counts when it is what the method does at test time: a bidirectional network, or future frames used
# to build training targets, is not the use of future data
INFER_RE = re.compile(r"\b(?:at )?(?:test|inference)(?:ing)?\b|\bduring inference\b|\bevaluat|\boffline (?:tracker|tracking|mode|setting|method|detector|detection|version|pipeline)\b|\boff-?board\b", re.I)
ONLINE_RE = re.compile(r"\bonline\b|\bcausal\b(?!ity)|\bonly (?:the )?(?:past|previous|current)\b|\breal-?time\b", re.I)
NO_FUTURE_RE = re.compile(r"\b(?:without|no|not|never|nor)\b[^.]{0,40}\bfuture\b|\bdoes not (?:use|need|require)\b[^.]{0,40}\bfuture\b", re.I)
OFFLINE_NAME_RE = re.compile(r"\boffline\b(?!\s*(?:rl\b|reinforcement|training|learning|dataset|data\b|evaluation|metric|map))|\boffl\.|\boff-?board\b|\bnon-?causal\b|\bbi-?directional\b", re.I)


def future_name_rule(text):
    """Unambiguous words in an entry's own name or notes: "offline" (not offline RL), "offboard", "non-causal", "bidirectional"."""
    return "offline" if OFFLINE_NAME_RE.search(text or "") else None


def future_check(value, quote, head, names=()):
    """(accepted, reason) for a model's answer about future frames; same shape as supervision_check."""
    own = bool(OWN_RE.search(quote)) or any(n in letters(quote) for n in names)
    others = bool(OTHERS_RE.search(quote)) or bool(CITED_RE.search(quote))
    if value == "offline":
        if not OFFLINE_RE.search(quote):
            return False, "quote has no offline or future-frame wording"
        if not INFER_RE.search(quote):
            return False, "quote does not say the future frames are used at test time"
        if NO_FUTURE_RE.search(quote) or ONLINE_RE.search(quote):
            return False, "quote also says online or no future frames"
        if not own or others:
            return False, "quote is not clearly about the paper's own method"
        return True, ""
    if value == "online":
        if not ONLINE_RE.search(quote) and not NO_FUTURE_RE.search(quote):
            return False, "quote has no online or causal wording"
        if OFFLINE_RE.search(quote) and not NO_FUTURE_RE.search(quote):
            return False, "quote also has offline wording"
        if not own or others:
            return False, "quote is not clearly about the paper's own method"
        return True, ""
    return False, "unknown value"


SPECS = {
    "supervision": {
        "question": "How was the paper's own proposed method trained?",
        "answers": {
            "supervised": "trained with human-annotated ground-truth labels (for example ground-truth scene flow)",
            "unsupervised": "trained without human labels: self-supervised, label-free, or trained on pseudo-labels from a label-free method",
            "test_time_opt": "not trained: the result is found by optimisation on every test scene",
            "unclear": "the text does not say",
        },
        "name_rule": supervision_name_rule,
        "check": supervision_check,
        # sentences of the paper body that say something about it: (strong cue, weak cue)
        "cues": (re.compile(r"supervis|ground[- ]?truth (?:scene[- ]flow|flow|labels?|annotations?)|human[- ]annotat|label[- ]?free|"
                            r"pseudo[- ]?label|test[- ]time optimi|run[- ]?time optimi|without (?:any )?(?:human |manual )?(?:labels?|annotations?)", re.I),
                 re.compile(r"\btrain(?:ed|ing|s)?\b|\bloss\b|\blabels?\b|\bannotat", re.I)),
    },
    "future_frames": {
        "question": "Does the paper's own proposed method use frames after the one it predicts for?",
        "answers": {
            "offline": "yes: it uses future frames or the whole sequence (offline, bidirectional, non-causal, off-board)",
            "online": "no: it uses only the current and past frames (online, causal), or says it uses no future frames",
            "unclear": "the text does not say",
        },
        "name_rule": future_name_rule,
        "check": future_check,
        "cues": (re.compile(r"future (?:frames?|point clouds?|observations?|information|context)|offline|off-?board|bi-?directional|non-?causal|"
                            r"\bonline\b|\bcausal\b|past and future|(?:entire|whole|full) (?:sequence|track)", re.I),
                 re.compile(r"\bframes?\b|\bsequences?\b|\btemporal\b|\btrack", re.I)),
    },
}


def name_rule(facet, text):
    spec = SPECS.get(facet)
    return spec["name_rule"](text) if spec else None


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
    return (f"{spec['question']}\nAnswer with one of these values:\n{answers}\n\n"
            'Reply with JSON only: {"value": "<one value>", "quote": "<sentence>"}.\n'
            '"quote" must be one sentence copied exactly, character for character, from the text below, that shows the '
            "value for the paper's own method (not for other methods). If the value is unclear, use an empty quote.\n\n"
            f"TEXT:\n{text}")


def verify(facet, t, answer):
    """Checks a model answer ({"value", "quote"}) against the text the model was shown.
    Returns (accepted value or None, reason)."""
    text = join_text(t, facet)
    head = ((t.get("title") or "") + " " + (t.get("abstract") or ""))[:HEAD_LIMIT]
    value, quote = str((answer or {}).get("value") or "").strip(), str((answer or {}).get("quote") or "").strip()
    if value not in SPECS[facet]["answers"]:
        return None, "unexpected value"
    if value == "unclear":
        return None, "model says unclear"
    if not quote_in_text(quote, text):
        return None, "quote is not in the text"
    ok, why = SPECS[facet]["check"](value, quote, head, own_names(t))
    return (value, "") if ok else (None, why)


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
        if facet in defs:
            out.append(bench)
    return out


def candidates(per_source, facet, source_defs):
    """Entries that need the paper: no rule decides them, and they are the paper's own method.
    Returns {arxiv id: [entry names]}."""
    caches = {facet: {}}
    out = {}
    for sid, rows in per_source.items():
        kind = source_defs.get(sid, {}).get("kind")
        for e in rows:
            aid = e.get("arxiv_id")
            if not aid or not paper_level_ok(e, kind):
                continue
            if entry_tags(e, [facet], caches, kind).get(facet):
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
    for aid, t, kind in todo:
        names = ", ".join(sorted(set(need[aid]))[:3])
        if t is None:
            cache[aid] = {"value": None, "text": None, "why": "no text available", "date": time.strftime("%Y-%m-%d")}
            print(f"  {aid}: no text ({names})")
            continue
        if args.dry_run:
            print(f"  {aid}: would ask on the {kind} ({names})")
            continue
        if calls >= args.max_calls:
            print(f"  stopped: {args.max_calls} model calls used")
            break
        import llm
        cache[aid] = decide(args.facet, t, kind, llm.ask_json)
        calls += 1
        save_cache(args.facet, cache)
        r = cache[aid]
        print(f"  {aid}: {r['value'] or 'untagged'} ({r.get('why') or 'ok'}; {kind}; {names})")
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
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--facet", default="supervision")
    ap.add_argument("--boards", nargs="*")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", action="store_true", help="counts per value and the untagged entries, from the built files")
    ap.add_argument("--recheck", action="store_true", help="judge the cached answers again with the current rules (no model call)")
    args = ap.parse_args()
    sys.path.insert(0, str(HERE))
    (report if args.report else recheck if args.recheck else run)(args)


if __name__ == "__main__":
    main()
