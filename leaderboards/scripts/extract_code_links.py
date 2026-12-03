#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds the code repository a paper announces, in its arXiv HTML. A GitHub or GitLab link counts when it
  - sits in the abstract or the front matter before the first section, or
  - sits in a sentence that says it is the paper's code ("our code is available at", "we release ...",
    "source code", "implementation"),
and never when it is in the bibliography. Among several, the repository whose name shares letters with the paper's
name wins, then the first one. The sentence is kept as evidence. Result: leaderboards/data/code_links.json,
{arxiv id: {"url", "where", "evidence"}}, read by build.py for entries that have no code link from another source.

  python leaderboards/scripts/extract_code_links.py [--html-dir <folder>]
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
LB = HERE.parent
HTML_DIR = Path("C:/Users/hcaesar/av-atlas-pdfs/html")
OUT = LB / "data" / "code_links.json"
HOSTS = ("github.com", "gitlab.com")
CUE = re.compile(r"\b(code|source code|implementation|implementations|repository|repo|open[- ]sourc|released?|releasing|available|publicly|project page|checkpoints?|models?)\b", re.I)
OURS = re.compile(r"\b(our|we|this|the)\b.{0,60}\b(code|implementation|source|models?|checkpoints?)\b|\bcode\b.{0,40}\b(available|released?|at|:)|\b(available|released?|publicly)\b.{0,50}\b(at|on|under)\b|\bgithub\b", re.I)


def clean_url(href):
    u = urlparse(href.strip().rstrip(".,;:)"))
    if u.netloc.lower().replace("www.", "") not in HOSTS:
        return None
    parts = [p for p in u.path.split("/") if p]
    if len(parts) < 2:
        return None
    repo = re.sub(r"\.git$", "", parts[1])
    return f"https://{u.netloc.lower().replace('www.', '')}/{parts[0]}/{repo}"


def tokens(text):
    return {t for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower())}


def best_of(cands, title):
    """Prefer the repository whose name shares a token (or a prefix of one) with the paper's title or name."""
    head = tokens(re.split(r"[:\u2013\u2014]", title or "", 1)[0]) | tokens(title)
    def score(c):
        repo = c["url"].rsplit("/", 1)[-1].lower()
        rt = tokens(repo) | {repo.replace("-", "").replace("_", "")}
        return 0 if any(r in h or h in r for r in rt for h in head if len(h) >= 4 and len(r) >= 4) else 1
    best = sorted(cands, key=lambda c: (c["rank"], score(c), c["order"]))[0]
    best["name_match"] = score(best) == 0
    return best


def find(html):
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text() if soup.title else ""
    cands = []
    first_section = soup.find(["h2", "section"], class_=re.compile(r"ltx_title_section|ltx_section"))
    for order, a in enumerate(soup.find_all("a", href=True)):
        url = clean_url(a["href"])
        if not url:
            continue
        if a.find_parent(class_=re.compile(r"ltx_bibliography|ltx_bibitem|ltx_biblist")):
            continue
        block = a.find_parent(["p", "div", "li", "span", "section"]) or a
        text = re.sub(r"\s+", " ", block.get_text(" ", strip=True))[:400]
        in_abs = bool(a.find_parent(class_=re.compile(r"ltx_abstract")))
        in_front = bool(first_section and a.sourceline and first_section.sourceline and a.sourceline < first_section.sourceline)
        said = bool(OURS.search(text)) and bool(CUE.search(text))
        if in_abs:
            rank, where = 0, "abstract"
        elif in_front:
            rank, where = 1, "front matter"
        elif said:
            rank, where = 2, "text"
        else:
            continue
        cands.append({"url": url, "rank": rank, "where": where, "evidence": text, "order": order})
    if not cands:
        return None
    c = best_of(cands, title)
    if c["where"] == "text" and not c["name_match"]:
        return None          # a link in the body that is not named like the paper is usually a library or a baseline
    return {"url": c["url"], "where": c["where"], "evidence": c["evidence"][:240]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html-dir", default=str(HTML_DIR))
    args = ap.parse_args()
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    out, seen = dict(old), 0
    for p in sorted(Path(args.html_dir).glob("*.html")):
        aid = p.stem
        if aid in old:
            continue
        seen += 1
        try:
            r = find(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        out[aid] = r or {}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    n = sum(1 for v in out.values() if v.get("url"))
    print(f"{seen} new papers read; {n} of {len(out)} have a code link")


if __name__ == "__main__":
    main()
