#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Is a leaderboard page open to automated readers according to its host's robots.txt?

This is the part of "is crawling this source banned" that a program can answer. The terms of use and the dataset licence
still have to be read (see sources_catalog.json, where each source records the sentence that bans or allows it).

  python leaderboards/scripts/check_robots.py URL [URL ...]
  python leaderboards/scripts/check_robots.py --catalog leaderboards/sources_catalog.json     # fills "robots_check" of every entry

One request per host (the robots.txt), nothing else is fetched. The answer is one of
  "allowed"            robots.txt exists and no rule keeps our agent (or any agent) from the page
  "disallowed"         a rule matches; "rule" says which
  "no_robots_txt"      the file is missing (404, or the host answers with its web page): nothing forbids it, nothing allows it either
  "unreadable"         the file could not be fetched or the server refused (401, 403, timeout): treated as not allowed
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

AGENT = "av-atlas-leaderboards"
UA = {"User-Agent": "Mozilla/5.0 (compatible; %s)" % AGENT}


def fetch_robots(host_url, timeout=30):
    """(status, text): the status is the HTTP code, or 0 when the request failed."""
    try:
        resp = urllib.request.urlopen(urllib.request.Request(host_url.rstrip("/") + "/robots.txt", headers=UA), timeout=timeout)
        return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception:
        return 0, ""


def groups_of(text):
    """[(agents, [(kind, pattern)])] of a robots.txt, in file order."""
    groups, agents, rules, in_rules = [], [], [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = [x.strip() for x in line.split(":", 1)]
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                groups.append((agents, rules))
                agents, rules, in_rules = [], [], False
            agents.append(value.lower())
        elif key in ("disallow", "allow"):
            in_rules = True
            rules.append((key, value))
    if agents:
        groups.append((agents, rules))
    return groups


def pattern_matches(pattern, path):
    """robots.txt pattern against a path: a prefix match where * is any text and a final $ anchors the end."""
    if not pattern:
        return False
    import re
    regex = "".join(".*" if c == "*" else re.escape(c) for c in pattern.rstrip("$"))
    return re.match(regex + ("$" if pattern.endswith("$") else ""), path) is not None


def matching_rule(text, agent, path):
    """The Disallow/Allow line that decides `path` for `agent` (the longest matching pattern of the group that names the agent,
    else of the * group), or ''."""
    groups = groups_of(text)
    named = [r for a, r in groups if any(x != "*" and x in agent.lower() for x in a)]
    star = [r for a, r in groups if "*" in a]
    best = ("", (-1, False))
    for kind, pattern in (named or star or [[]])[0]:
        score = (len(pattern), kind == "allow")                 # the longest pattern wins, an Allow wins a tie (RFC 9309)
        if pattern_matches(pattern, path) and score > best[1]:
            best = ("%s: %s" % (kind.capitalize(), pattern), score)
    return best[0]


def verdict(url, fetch=fetch_robots):
    """{"robots_url", "status", "result", "rule"} for a page URL."""
    u = urlparse(url)
    host = "%s://%s" % (u.scheme or "https", u.netloc)
    status, text = fetch(host)
    out = {"robots_url": host + "/robots.txt", "status": status, "rule": ""}
    if status == 404:
        out["result"] = "no_robots_txt"
        return out
    if status != 200:
        out["result"] = "unreadable"
        return out
    if text.lstrip().lower().startswith(("<!doctype", "<html", "<head", "<script")):      # a single-page app answers every path with its page
        out["result"] = "no_robots_txt"
        out["rule"] = "the host answers with a web page, not a robots.txt"
        return out
    rule = matching_rule(text, AGENT, (u.path or "/") + ("?" + u.query if u.query else ""))
    out["result"] = "disallowed" if rule.startswith("Disallow") else "allowed"
    out["rule"] = rule if out["result"] == "disallowed" else ""
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--catalog", help="a sources catalog (JSON list); every entry with a leaderboard_url gets a robots_check")
    args = ap.parse_args()
    if args.catalog:
        path = Path(args.catalog)
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["sources"] if isinstance(data, dict) else data
        seen = {}
        for e in entries:
            url = e.get("leaderboard_url")
            if not url:
                continue
            host = urlparse(url).netloc
            if host not in seen:
                seen[host] = fetch_robots("%s://%s" % (urlparse(url).scheme or "https", host))
            e["robots_check"] = verdict(url, fetch=lambda h, c=seen[host]: c)
            print("%-28s %-13s %s %s" % (e.get("dataset", "")[:28], e["robots_check"]["result"], url[:70], e["robots_check"]["rule"]))
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    for url in args.urls:
        r = verdict(url)
        print(url, r["result"], r["rule"], "(HTTP %s)" % r["status"])


if __name__ == "__main__":
    sys.exit(main())
