#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Small wrapper around `claude -p` for the extraction work.

A plain `claude -p` call loads the whole Claude Code context (system prompt, tools, skills, project
notes): about 83,000 prompt tokens before the question. These flags cut it to about 1,000:
a short system prompt, no tools, no skills, no MCP servers, no settings or project files, and a
neutral working folder. Every call is logged (model, tokens, cost) to data/llm_usage.jsonl so the
cost of an extraction run can be added up.

ask(prompt, model="haiku") -> (text, usage)
ask_json(prompt, model="haiku") -> (object or None, usage)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
USAGE_LOG = LB / "data" / "llm_usage.jsonl"
SYSTEM = "You are a careful data extraction assistant. Answer exactly in the format requested."
NEUTRAL_CWD = Path(tempfile.gettempdir()) / "av_atlas_llm"
_lock = threading.Lock()
LIMIT_RE = re.compile(r"limit|rate|overload|capacity|try again|529|429|too many|unavailable|resets", re.I)
MAX_WAITS = 12          # up to about five hours of waiting in total for one call


def _exe():
    exe = shutil.which("claude") or shutil.which("claude.cmd")
    if not exe:
        raise SystemExit("the `claude` command was not found on PATH")
    return exe


def ask(prompt, model="haiku", effort=None, tag="", timeout=600):
    if os.environ.get("LLM_OFFLINE"):
        # for a run that must not spend anything (re-deciding stored readings): a call that is not in the cache is an error
        raise RuntimeError("model calls are switched off (LLM_OFFLINE is set)")
    NEUTRAL_CWD.mkdir(parents=True, exist_ok=True)
    cmd = [_exe(), "-p", "--model", model, "--system-prompt", SYSTEM, "--tools", "", "--disable-slash-commands",
           "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence", "--output-format", "json"]
    if effort:
        cmd += ["--effort", effort]
    last_err = ""
    attempt = waits = 0
    while attempt < 3 and waits < MAX_WAITS:
        try:
            r = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, timeout=timeout, cwd=str(NEUTRAL_CWD))
            data = json.loads(r.stdout.decode("utf-8", "replace"))
        except Exception as exc:  # timeout, bad json: try again
            last_err = str(exc)[:120]
            attempt += 1
            time.sleep(3 * attempt)
            continue
        if data.get("is_error") or "result" not in data:
            last_err = str(data.get("result") or data)[:200]
            if LIMIT_RE.search(last_err):
                # a usage or rate limit, or an overloaded service: wait it out instead of giving up, so a night run
                # never records "no result" for a paper just because the plan was busy
                waits += 1
                pause = min(60 * 2 ** min(waits, 5), 1800)
                # say so: a run that sleeps in silence looks like a hang (a usage limit once held a top-up for 40 minutes)
                print("llm: %s call %s paused for %d s (wait %d of %d), the service says: %s"
                      % (model, tag or "-", pause, waits, MAX_WAITS, last_err[:100]), file=sys.stderr, flush=True)
                time.sleep(pause)
                continue
            attempt += 1
            time.sleep(3 * attempt)
            continue
        u = data.get("usage", {})
        usage = {"model": model, "tag": tag, "in": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                 + u.get("cache_read_input_tokens", 0), "out": u.get("output_tokens", 0),
                 "cost": round(data.get("total_cost_usd", 0.0), 6), "t": time.strftime("%F %T")}
        with _lock:
            USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
            with USAGE_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(usage) + "\n")
        return data["result"], usage
    return None, {"model": model, "tag": tag, "in": 0, "out": 0, "cost": 0.0, "error": last_err}


def parse_json(text):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def ask_json(prompt, model="haiku", effort=None, tag=""):
    text, usage = ask(prompt, model=model, effort=effort, tag=tag)
    return parse_json(text), usage


def total_usage(path=USAGE_LOG, tag=None):
    n = tin = tout = 0
    cost = 0.0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if tag and not str(r.get("tag", "")).startswith(tag):
                continue
            n += 1
            tin += r.get("in", 0)
            tout += r.get("out", 0)
            cost += r.get("cost", 0.0)
    return {"calls": n, "in": tin, "out": tout, "cost": round(cost, 4)}
