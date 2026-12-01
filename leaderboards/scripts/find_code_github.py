#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds a paper's code on GitHub by searching for its title and arXiv id, and says what each repository is.

For every paper of the leaderboards (arXiv id and title from leaderboards/data/built) the candidates are
  - the repository the paper itself links (extract_code_links.py), kind "official";
  - the code link the leaderboard sources already list;
  - GitHub repository search for the exact title and for the arXiv id.
A search hit is kept only when its README names this paper (the arXiv id or the title), does not look like a
list of many papers, and the repository's name or description is about this paper.
Every kept repository gets one kind:
  official   the paper links it, or the repository says it is the authors' code ("official implementation
             of ...", "code for our paper"), or its description has the paper's venue tag and title, or its
             owner's profile name is one of the authors
  community  a fork, or its description or README says unofficial, reimplementation, third-party port,
             or it claims to be official but a better-placed repository is the original
  unclear    about this paper, but nothing says whose code it is
The reason is kept as a short phrase. Result: leaderboards/data/code_links_github.json,
{arxiv id: {"checked": date, "candidates": [{"url", "kind", "why", "origin", "stars"}]}}, best first, read by
build.py. Searches and READMEs are cached in leaderboards/data/github_cache, so a rerun costs nothing.

GitHub allows 30 searches a minute; the script waits that out. It uses the `gh` command line tool's login.

  python leaderboards/scripts/find_code_github.py [--limit N] [--ids a,b] [--refresh] [--max-age-days 30]
"""
import argparse
import glob
import json
import re
import shutil
import subprocess
import time
import unicodedata
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
LB = HERE.parent
HTML_DIR = Path("C:/Users/hcaesar/av-atlas-pdfs/html")
OUT = LB / "data" / "code_links_github.json"
ANNOUNCED = LB / "data" / "code_links.json"
CACHE = LB / "data" / "github_cache"
GH = shutil.which("gh") or "C:/Program Files/GitHub CLI/gh.exe"
SEARCH_GAP = 2.1            # seconds between searches (30 a minute)
MAX_CANDIDATES = 6          # search hits checked per paper
KEEP = 4                    # candidates stored per paper
README_KEEP = 40000

KINDS = ("official", "unclear", "community")
RANK = {k: i for i, k in enumerate(KINDS)}

# ---- patterns -------------------------------------------------------------------------------------------
GH_RE = re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.I)
ARXIV_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:\s*)(\d{4}\.\d{4,5})", re.I)
LISTING_NAME = re.compile(r"awesome|arxiv[-_ ]?daily|paper[-_ ]?(?:list|daily|digest|reading|collection)|papers?$|survey|digest|"
                          r"trending|cv-daily|reading[-_ ]?list|^\.github$|resources$|curated", re.I)
LISTING_DESC = re.compile(r"awesome|paper list|papers? (?:list|collection|daily)|arxiv daily|curated list|daily (?:arxiv|papers)|reading list", re.I)
NEGATIVE = re.compile(r"(?<![\w])(?:un-?official|non-?official|not (?:an |the )?official)(?![\w])|re-?implement|third[- ]party|"
                      r"community (?:version|implementation|port)|(?:pytorch|tensorflow|jax|keras) (?:port|re-?write)|\bport of\b", re.I)
OFFICIAL = [
    # "This repository is the official ...", "This is the official PyTorch implementation"
    re.compile(r"\bis (?:the |an |our )?official\b", re.I),
    # "[ICCV 2025] Official code of ...", "Official PyTorch implementation for ..."
    re.compile(r"(?:^|[\])\s:-])official (?:\w+ ){0,2}(?:implementation|implementations|code|codes|repo|repository|release|pytorch|"
               r"tensorflow|jax|source|codebase|version) (?:of|for)\b", re.I),
    # "This repository contains the code for our paper"
    re.compile(r"\b(?:this|the) (?:repo|repository|codebase|code)\b[^.\n]{0,60}\b(?:of|for)\s+(?:our|the authors')\b", re.I),
    re.compile(r"\b(?:code|implementation|codes)\s+(?:for|of|to)\s+(?:our|the authors')\s+(?:\w+\s+){0,3}(?:paper|work|method|model|approach)", re.I),
]
VENUE_TAG = re.compile(r"^\W*\[?\s*(?:CVPR|ICCV|ECCV|NeurIPS|NIPS|ICLR|ICML|AAAI|IJCAI|CoRL|RSS|ICRA|IROS|WACV|BMVC|ACCV|TPAMI|T-PAMI|"
                       r"SIGGRAPH|IV|ITSC|3DV|TIP|TCSVT|TITS|RA-L|RAL|ACM MM|ACL|EMNLP|IEEE)\b[^\]\n]{0,30}\d{2,4}", re.I)
GUARD = re.compile(r"based on|built on|builds on|built upon|borrow|adapted from|thanks|acknowledg|inspired|forked from|derived from|"
                   r"modified from|follow(?:s|ing)? the official|use(?:s|d)? the official|from the official|install|download|"
                   r"reproduce|results? (?:of|from) the official|official (?:evaluation|metric|devkit|dev-kit|leaderboard|server|website)", re.I)


# ---- helpers (no network) --------------------------------------------------------------------------------
def norm_repo(url):
    """'owner/repo' in lower case from a GitHub URL, or None."""
    m = GH_RE.search(url or "")
    if not m:
        return None
    return (m.group(1) + "/" + re.sub(r"\.git$", "", m.group(2))).lower()


def alnum(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def ascii_tokens(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+", s.lower())


def author_match(profile_name, authors):
    """The owner's profile name is one of the paper's authors: the same words in any order, or the same
    last word and first name (or its initial)."""
    t = ascii_tokens(profile_name)
    if len(t) < 2:
        return False
    for a in authors or []:
        s = ascii_tokens(a)
        if len(s) < 2:
            continue
        if set(t) == set(s):
            return True
        if t[-1] == s[-1] and (t[0] == s[0] or ((len(t[0]) == 1 or len(s[0]) == 1) and t[0][0] == s[0][0])):
            return True
    return False


def title_head(title):
    return re.split(r"[:\u2013\u2014]", title or "", 1)[0]


def paper_tokens(title, methods):
    """Words that name the paper: the part of the title before a colon and the method names."""
    words = set(re.findall(r"[A-Za-z0-9]{4,}", title_head(title)))
    for meth in methods or []:
        words |= set(re.findall(r"[A-Za-z0-9]{4,}", meth or ""))
    return {w.lower() for w in words}


def name_matches(repo_name, title, methods):
    """The repository's name shares a word (or the squeezed name) with the paper's name or its method names."""
    rn = alnum(repo_name)
    if len(rn) < 4:
        return False
    short = alnum(title_head(title))
    names = paper_tokens(title, methods) | {alnum(m) for m in (methods or [])} | ({short} if 4 <= len(short) <= 30 else set())
    return any(len(n) >= 4 and (n in rn or rn in n) for n in names)


def mentions(text, title, methods):
    """The text names the paper: its title (or the part before a colon) or one of its method names."""
    a = alnum(text)
    head = alnum(title_head(title))
    if len(head) >= 6 and head in a:
        return True
    low = (text or "").lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(m) + r"(?![a-z0-9])", low) for m in paper_tokens(title, methods))


def is_listing(full, description):
    return bool(LISTING_NAME.search(full.split("/")[-1])) or bool(LISTING_DESC.search(description or ""))


def readme_facts(text):
    """What a README says about papers: the arXiv ids it names and a cut of its text."""
    ids = sorted(set(ARXIV_RE.findall(text or "")))
    return {"ids": ids[:60], "n_ids": len(ids), "text": (text or "")[:README_KEEP]}


def about_paper(readme, arxiv_id, title):
    """Does the README name this paper: its arXiv id or its full title anywhere in the kept text."""
    r = readme or {}
    t = alnum(title)
    return {"has_id": arxiv_id in r.get("ids", []), "n_ids": r.get("n_ids", 0),
            "has_title": len(t) >= 12 and t in alnum(r.get("text", ""))}


def claims(text, patterns):
    """The first sentence of the text that matches one of the patterns and is not an acknowledgement-style
    sentence ("built on the official implementation of ..."); the sentence, or None."""
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        if not sent.strip() or GUARD.search(sent):
            continue
        for p in patterns:
            if p.search(sent):
                return re.sub(r"\s+", " ", sent.strip())[:140]
    return None


def classify(repo, readme_text, owner_name=None, authors=None, title=None, methods=None):
    """(kind, why) for a repository that is about the paper. repo: {"full", "fork", "parent", "description"}.
    An official claim counts only when it is about this paper: the repository is named like it, or the claim
    or the description names it."""
    desc = repo.get("description") or ""
    head = desc + "\n" + (readme_text or "")[:2500]
    if repo.get("fork"):
        return "community", "a fork" + (" of " + repo["parent"] if repo.get("parent") else "")
    m = NEGATIVE.search(head)
    if m:
        return "community", "says '" + m.group(0).strip() + "'"
    if owner_name and author_match(owner_name, authors):
        return "official", "owned by an author (" + owner_name + ")"
    about = name_matches(repo["full"].split("/")[-1], title, methods) or mentions(desc, title, methods)
    said = claims(head, OFFICIAL)
    if said and (about or mentions(said, title, methods)):
        return "official", "says: " + said
    if about and re.search(r"(?<![a-z])official(?![a-z])", repo["full"].split("/")[-1], re.I):
        return "official", "the repository name says official"
    if VENUE_TAG.search(desc) and mentions(desc, title, methods):
        return "official", "the description has the venue tag and the paper's title"
    return "unclear", "about the paper; says nothing about who wrote it"


def settle_copies(cands):
    """Several repositories claiming to be official: the paper's own link or an author's repository wins,
    else the one with the most stars; the others are copies."""
    claimed = [c for c in cands if c["kind"] == "official" and c["why"].startswith(("says:", "the description"))]
    strong = [c for c in cands if c["kind"] == "official" and c not in claimed]
    if not claimed or (not strong and len(claimed) == 1):
        return
    keep = strong[0] if strong else max(claimed, key=lambda c: c["stars"])
    for c in claimed:
        if c is not keep:
            c["kind"], c["why"] = "community", "claims to be official, but " + keep["url"].split("github.com/")[-1] + " is the original"


# ---- GitHub access ---------------------------------------------------------------------------------------
class Gh:
    def __init__(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self.search_cache = self._load("search.json")
        self.repo_cache = self._load("repos.json")
        self.user_cache = self._load("users.json")

    @staticmethod
    def _load(name):
        try:
            return json.loads((CACHE / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save(self):
        for name, d in (("search.json", self.search_cache), ("repos.json", self.repo_cache), ("users.json", self.user_cache)):
            tmp = CACHE / (name + ".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            tmp.replace(CACHE / name)

    def api(self, args, retries=4):
        for _ in range(retries):
            r = subprocess.run([GH, "api"] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode == 0:
                return r.stdout
            err = (r.stderr or "") + (r.stdout or "")
            if re.search(r"rate limit|secondary|abuse|403|429", err, re.I):
                print("  waiting for the rate limit:", err.strip()[:100].replace("\n", " "), flush=True)
                time.sleep(70)
                continue
            if "404" in err or "Not Found" in err:
                return None
            time.sleep(3)
        return None

    def search(self, q, refresh=False):
        if q in self.search_cache and not refresh:
            return self.search_cache[q]
        out = self.api(["-X", "GET", "search/repositories", "-f", "q=" + q, "-f", "per_page=10"])
        time.sleep(SEARCH_GAP)
        if out is None:
            return []
        items = [{"full": i["full_name"].lower(), "fork": i["fork"], "stars": i["stargazers_count"],
                  "description": i.get("description") or "", "owner": i["owner"]["login"], "owner_type": i["owner"]["type"],
                  "archived": i.get("archived", False)} for i in json.loads(out).get("items", [])]
        self.search_cache[q] = items
        return items

    def repo(self, full):
        if full in self.repo_cache:
            return self.repo_cache[full]
        out = self.api(["repos/" + full])
        if out is None:
            self.repo_cache[full] = None
            return None
        d = json.loads(out)
        info = {"full": d["full_name"].lower(), "fork": d["fork"], "stars": d["stargazers_count"],
                "description": d.get("description") or "", "owner": d["owner"]["login"], "owner_type": d["owner"]["type"],
                "parent": ((d.get("parent") or {}).get("full_name") or "").lower() or None, "archived": d.get("archived", False)}
        self.repo_cache[full] = info
        return info

    def readme(self, full):
        key = "readme:" + full
        if key in self.repo_cache:
            return self.repo_cache[key]
        out = self.api(["repos/" + full + "/readme", "-H", "Accept: application/vnd.github.raw"])
        facts = readme_facts(out) if out is not None else None
        self.repo_cache[key] = facts
        return facts

    def user_name(self, login):
        if login not in self.user_cache:
            out = self.api(["users/" + login])
            self.user_cache[login] = (json.loads(out).get("name") if out else None) or ""
        return self.user_cache[login]

    def core_guard(self):
        out = self.api(["rate_limit"])
        try:
            core = json.loads(out)["resources"]["core"]
        except (TypeError, ValueError, KeyError):
            return
        if core["remaining"] < 150:
            wait = max(0, core["reset"] - time.time()) + 5
            print("  core quota nearly used up; waiting %.0f s" % wait, flush=True)
            time.sleep(wait)


# ---- papers ----------------------------------------------------------------------------------------------
def load_papers():
    """arXiv id -> {"title", "methods", "listed": [owner/repo]} from the built leaderboards."""
    papers = {}
    for p in glob.glob(str(LB / "data" / "built" / "*.json")):
        try:
            entries = json.loads(Path(p).read_text(encoding="utf-8")).get("entries", [])
        except (OSError, ValueError):
            continue
        for e in entries:
            a = e.get("arxiv_id")
            if not a:
                continue
            d = papers.setdefault(a, {"title": e.get("paper_title") or e.get("atlas_title"), "methods": set(), "listed": set()})
            d["title"] = d["title"] or e.get("paper_title")
            if e.get("method"):
                d["methods"].add(e["method"])
            if norm_repo(e.get("code_url")):
                d["listed"].add(norm_repo(e["code_url"]))
    return papers


def html_authors(arxiv_id):
    f = HTML_DIR / (arxiv_id + ".html")
    if not f.exists():
        return []
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(f.read_text(encoding="utf-8", errors="replace"), "lxml")
    except Exception:
        return []
    names = []
    for el in soup.select(".ltx_personname"):
        for piece in re.split(r"[\n,;]| and ", el.get_text("\n")):
            piece = re.sub(r"[\d*\u2020\u2021\u00a7\u00b6\u2217]+", "", piece).strip()
            if 2 <= len(piece.split()) <= 5:
                names.append(piece)
    return names


def query_title(title):
    t = re.sub(r'\s+', " ", re.sub(r'["\n]', " ", title or "")).strip()
    if len(t) > 120:
        t = t[:120].rsplit(" ", 1)[0]
    return '"%s" in:readme,name,description' % t


def process(gh, aid, paper, announced, refresh=False):
    title, methods = paper.get("title"), sorted(paper.get("methods") or [])
    cands = {}                                     # full name -> candidate record
    ann = (announced or {}).get(aid) or {}
    if norm_repo(ann.get("url")):
        full = norm_repo(ann["url"])
        info = gh.repo(full) or {"stars": 0}
        cands[full] = {"url": "https://github.com/" + full, "kind": "official", "origin": "paper",
                       "why": "linked from the paper (" + ann.get("where", "text") + ")", "stars": info.get("stars", 0)}
    authors = None
    pending = []                                   # (full, origin, search item or None)
    for full in sorted(paper.get("listed") or []):
        if full not in cands:
            pending.append((full, "listed", None))
    found = []
    if title:
        found += gh.search(query_title(title), refresh)
    found += gh.search('"%s" in:readme' % aid, refresh)
    seen = set()
    for it in found:
        if it["full"] in seen or it["full"] in cands or any(it["full"] == p[0] for p in pending):
            continue
        seen.add(it["full"])
        if is_listing(it["full"], it["description"]) or (it["archived"] and it["stars"] < 5):
            continue
        pending.append((it["full"], "search", it))
    checked = 0
    for full, origin, item in pending:
        if origin == "search":
            if checked >= MAX_CANDIDATES:
                continue
            checked += 1
        info = gh.repo(full) if (origin == "listed" or (item or {}).get("fork")) else (item or gh.repo(full))
        if info is None:
            continue
        rd = gh.readme(full)
        if rd is None and origin == "search":
            continue
        facts = about_paper(rd, aid, title)
        if origin == "search":
            on_topic = (facts["has_id"] or facts["has_title"]) and facts["n_ids"] <= 5 and \
                (name_matches(full.split("/")[1], title, methods) or mentions(info.get("description"), title, methods))
            if not on_topic:
                continue
        if authors is None:
            authors = html_authors(aid)
        owner_name = None
        if info.get("owner_type") == "User" and authors:
            owner_name = gh.user_name(info["owner"])
        kind, why = classify(info, (rd or {}).get("text", ""), owner_name, authors, title, methods)
        cands[full] = {"url": "https://github.com/" + full, "kind": kind, "origin": origin, "why": why, "stars": info.get("stars", 0),
                       **({"fork_of": info["parent"]} if info.get("parent") else {})}
    settle_copies(list(cands.values()))
    order = sorted(cands.values(), key=lambda c: (RANK[c["kind"]], {"paper": 0, "listed": 1, "search": 2}[c["origin"]],
                                                  not name_matches(c["url"].rsplit("/", 1)[-1], title, methods), -c["stars"]))
    return {"checked": date.today().isoformat(), "candidates": order[:KEEP]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="stop after this many papers")
    ap.add_argument("--ids", default="", help="comma separated arXiv ids")
    ap.add_argument("--refresh", action="store_true", help="repeat searches instead of using the cache")
    ap.add_argument("--max-age-days", type=int, default=30, help="check papers again after this many days")
    args = ap.parse_args()
    papers = load_papers()
    announced = json.loads(ANNOUNCED.read_text(encoding="utf-8")) if ANNOUNCED.exists() else {}
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    wanted = [i for i in args.ids.split(",") if i]
    ids = wanted or sorted(papers)
    today = date.today()
    todo = [a for a in ids if a in papers and (args.refresh or bool(wanted) or a not in old or
            (today - date.fromisoformat(old[a]["checked"])).days >= args.max_age_days)]
    if args.limit:
        todo = todo[:args.limit]
    print(len(papers), "papers;", len(todo), "to check", flush=True)
    gh, out, t0 = Gh(), dict(old), time.time()
    for n, aid in enumerate(todo, 1):
        if n % 40 == 1:
            gh.core_guard()
        out[aid] = process(gh, aid, papers[aid], announced, args.refresh)
        if n % 10 == 0 or n == len(todo):
            gh.save()
            OUT.parent.mkdir(parents=True, exist_ok=True)
            tmp = OUT.with_suffix(".tmp")
            tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            tmp.replace(OUT)
            kinds = {}
            for v in out.values():
                if v["candidates"]:
                    k = v["candidates"][0]["kind"]
                    kinds[k] = kinds.get(k, 0) + 1
            print("%s %d/%d  %.0f min  best kind per paper %s" % (time.strftime("%H:%M:%S"), n, len(todo), (time.time() - t0) / 60, kinds), flush=True)
    print("done:", sum(1 for v in out.values() if v["candidates"]), "of", len(out), "papers have a candidate")


if __name__ == "__main__":
    main()
