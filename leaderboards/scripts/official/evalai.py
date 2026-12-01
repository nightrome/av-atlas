#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads public leaderboards hosted on EvalAI (https://eval.ai/) through the platform's public REST API.

Nothing here logs in, submits or touches a private phase. For each challenge the script asks (one request each, at least
two seconds apart, User-Agent "av-atlas-leaderboards"):

  /api/challenges/challenge/<id>/                      the challenge (title, terms, published flag)
  /api/challenges/challenge/<id>/challenge_phase       the phases, with their `leaderboard_public` flag
  /api/challenges/<id>/challenge_phase_split           the phase splits, with their `visibility` (3 = public)
  /api/jobs/challenge_phase_split/<split>/leaderboard/?page_size=1000   the leaderboard itself

A board is only read when its phase has `leaderboard_public` set, its phase split has visibility 3, and the challenge is
published and not anonymous. Otherwise it is skipped and the reason is reported.

Raw answers are cached in leaderboards/data/raw/_cache/evalai/, so a rerun makes no request unless --refresh is given.
The cache keeps no personal data: the free-text form that some challenges ask participants to fill in
(`submission__submission_metadata`, which holds e-mail addresses, authors and institutions) is dropped before anything is
written, and any e-mail address left in another text is cut down to its domain.

The result is one file per board, leaderboards/data/raw/<board id>.evalai.json: a JSON list of entries

  {"name", "date", "split", "values": {metric id: number}, "paper_url", "code_url", "team", "source_url", "notes"}

Numbers are the ones the API gives. The only change is a unit conversion where the board's metric has another scale than
the leaderboard prints (a percentage for a fraction metric); it is a division by 100 on the decimal text, so no rounding
error is added.

Usage:
  python leaderboards/scripts/official/evalai.py                  # every board
  python leaderboards/scripts/official/evalai.py occ3d-nuscenes   # only some boards
  python leaderboards/scripts/official/evalai.py --refresh        # ignore the cache
  python leaderboards/scripts/official/evalai.py --boards         # print the definitions of the new boards as JSON
"""
import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

LB = Path(__file__).resolve().parents[2]            # leaderboards/
RAW = LB / "data" / "raw"
CACHE = RAW / "_cache" / "evalai"
CONFIG = LB / "benchmarks.json"

USER_AGENT = "av-atlas-leaderboards"
API = "https://eval.ai/api"
WEB = "https://eval.ai/web/challenges/challenge-page"
PAUSE = 2.5                                         # seconds between two requests (at least two)
PAGE_SIZE = 1000
PUBLIC = 3                                          # EvalAI's visibility value of a public phase split

# Keys of the API that hold what participants typed into a form (e-mail, authors, institution). Never stored.
PERSONAL_KEYS = {"submission__submission_metadata"}

try:                                                # the repository's own e-mail scrubber, when it can be found
    sys.path.append(str(LB.parent / "scripts"))
    from email_addresses import strip_email_addresses
except ImportError:                                 # pragma: no cover - only without the rest of the repository
    _EMAIL = re.compile(r"[\w.+-]+@((?:[\w-]+\.)+[A-Za-z]{2,})")

    def strip_email_addresses(text, keep_domain=True):
        return _EMAIL.sub(lambda m: m.group(1), text) if text and "@" in text else text


# --- the source ----------------------------------------------------------------------------------------------

SOURCE = {
    "id": "evalai",
    "label": "EvalAI leaderboards",
    "kind": "official",
    "site": "https://eval.ai/",
    "terms": "https://evalai.readthedocs.io/en/latest/08-reference/legal/terms-of-service.html",
    "licence_note": "Read without a login from EvalAI's public API; the platform's terms page has no text, and each challenge's own "
                    "terms apply (Argoverse data is CC BY-NC-SA 4.0, nuScenes and nuPlan data are non-commercial).",
    "mark": {"text": "Ev", "color": "#b45309"},
    "short": "Leaderboard",
}


# --- boards that do not exist yet --------------------------------------------------------------------------------

def _m(mid, label, name, direction, unit, decimals, description="", group=None):
    m = {"id": mid, "label": label, "name": name, "direction": direction, "unit": unit, "decimals": decimals,
         "description": description, "pwc": []}
    if group:
        m["group"] = group
    return m


def _source(cid, split_id):
    return {"evalai": {"challenge": cid, "phase_split": split_id, "default_split": "test",
                       "page": "%s/%d/leaderboard/%d" % (WEB, cid, split_id)}}


def _board(bid, dataset, family, task, area, description, primary, metrics, default_metrics, cid, split_id):
    return {"id": bid, "dataset": dataset, "task": task, "area": area, "split": "test", "description": description,
            "primary_metric": primary, "default_sort": primary, "metrics": metrics, "default_metrics": default_metrics,
            "filters": ["paper", "year"], "sources": _source(cid, split_id), "family": family}


def _per_class(mid, label, name, direction, unit, decimals, group, classes):
    return [_m("%s_%s" % (mid, key), "%s %s" % (label, short), "%s, %s" % (name, long), direction, unit, decimals, group=group)
            for key, short, long in classes]


_DET_CLASSES = (("veh", "veh.", "vehicles"), ("ped", "ped.", "pedestrians"), ("bus", "bus", "buses"))

NEW_BOARDS = [
    _board(
        "argoverse2-occupancy-forecasting", "Argoverse 2", "Argoverse", "4D occupancy forecasting", "Prediction",
        "Forecast how the scene around the ego vehicle changes over the next 3 s, scored on the expected depth along each ray "
        "direction and on point clouds made from it. Lower errors are better; the official ranking uses the L1 error.",
        "l1",
        [_m("l1", "L1", "L1 error of the expected depth", "lower", "m", 2,
            "Absolute difference between the true and the forecast expected depth along a ray, in metres."),
         _m("absrel", "AbsRel", "absolute relative L1 error", "lower", "score", 3,
            "The L1 error divided by the true depth, so mistakes close to the vehicle weigh more."),
         _m("nfcd", "NFCD", "near-field chamfer distance", "lower", "score", 2,
            "Bidirectional chamfer distance between the forecast and the true point cloud, kept to the near field."),
         _m("cd", "CD", "chamfer distance", "lower", "score", 2,
            "The same chamfer distance without the near-field limit.")],
        ["l1", "absrel", "nfcd", "cd"], 1977, 4662),
    _board(
        "argoverse2-scenario-mining", "Argoverse 2", "Argoverse", "Scenario mining", "Scene understanding",
        "Given a natural-language description of a driving scenario, find the matching objects in the logs of the Argoverse 2 sensor "
        "dataset and track them. The official ranking uses HOTA-Temporal, which scores the tracks of the referred objects over the "
        "time span in which the description holds.",
        "hota_temporal",
        [_m("hota_temporal", "HOTA-Temporal", "HOTA on temporally localised tracks of the referred objects", "higher", "fraction", 3),
         _m("hota_track", "HOTA-Track", "HOTA over the full length of the referred objects' tracks", "higher", "fraction", 3),
         _m("timestamp_ba", "Timestamp BA", "timestamp-level balanced accuracy", "higher", "fraction", 3,
            "Balanced accuracy of deciding at each timestamp whether the description holds."),
         _m("log_ba", "Log BA", "log-level balanced accuracy", "higher", "fraction", 3,
            "Balanced accuracy of deciding for a whole log whether the description holds.")],
        ["hota_temporal", "hota_track", "timestamp_ba", "log_ba"], 2662, 6908),
    _board(
        "argoverse2-scenario-mining-temporal", "Argoverse 2", "Argoverse", "Scenario mining, temporal track", "Scene understanding",
        "Decide whether a natural-language description of a driving scenario holds in a log of the Argoverse 2 sensor dataset, and at "
        "which timestamps. Scored by balanced accuracy at the level of timestamps (the ranking metric) and of whole logs; no tracks are "
        "needed.",
        "timestamp_ba",
        [_m("timestamp_ba", "Timestamp BA", "timestamp-level balanced accuracy", "higher", "fraction", 3,
            "Balanced accuracy of deciding at each timestamp whether the description holds."),
         _m("log_ba", "Log BA", "log-level balanced accuracy", "higher", "fraction", 3,
            "Balanced accuracy of deciding for a whole log whether the description holds.")],
        ["timestamp_ba", "log_ba"], 2662, 6910),
    _board(
        "argoverse-3d-detection", "Argoverse", "Argoverse", "3D object detection", "Detection and tracking",
        "Detect vehicles, pedestrians and buses in 3D in the Argoverse 1 data. The official ranking is the composite detection score "
        "(CDS), averaged over the three classes.",
        "avg_cds",
        [_m("avg_cds", "AVG-CDS", "composite detection score, averaged over classes", "higher", "fraction", 3, group="Ranking")]
        + _per_class("cds", "CDS", "composite detection score", "higher", "fraction", 3, "Composite score", _DET_CLASSES)
        + _per_class("ap", "AP", "average precision", "higher", "fraction", 3, "Average precision", _DET_CLASSES)
        + _per_class("ate", "ATE", "average translation error", "lower", "m", 3, "Translation error", _DET_CLASSES)
        + _per_class("ase", "ASE", "average scale error", "lower", "1-IoU", 3, "Scale error", _DET_CLASSES)
        + _per_class("aoe", "AOE", "average orientation error", "lower", "deg", 1, "Orientation error", _DET_CLASSES),
        ["avg_cds", "cds_veh", "cds_ped", "cds_bus"], 725, 1974),
    _board(
        "argoverse-3d-tracking", "Argoverse", "Argoverse", "3D multi-object tracking", "Detection and tracking",
        "Track vehicles and pedestrians in 3D over time in the Argoverse 1 data. The official page ranks by an average of the ranks on "
        "all metrics and both classes, which changes whenever a team submits; this page ranks by the MOTA of vehicles.",
        "mota_veh",
        [_m("%s_%s" % (mid, cls), "%s %s" % (label, short), "%s, %s" % (name, long), direction, unit, decimals, group=group)
         for cls, short, long, group in (("veh", "veh.", "vehicles", "Vehicle"), ("ped", "ped.", "pedestrians", "Pedestrian"))
         for mid, label, name, direction, unit, decimals in (
             ("mota", "MOTA", "multi-object tracking accuracy", "higher", "fraction", 3),
             ("motpd", "MOTP-D", "tracking precision, centre distance", "lower", "m", 2),
             ("motpo", "MOTP-O", "tracking precision, orientation error", "lower", "deg", 1),
             ("motpi", "MOTP-I", "tracking precision, shape error", "lower", "1-IoU", 2),
             ("idf1", "IDF1", "identity F1 score", "higher", "fraction", 3),
             ("mt", "MT", "share of mostly tracked trajectories", "higher", "fraction", 2),
             ("ml", "ML", "share of mostly lost trajectories", "lower", "fraction", 2),
             ("fp", "FP", "false positives", "lower", "count", 0),
             ("fn", "FN", "false negatives", "lower", "count", 0),
             ("sw", "IDS", "identity switches", "lower", "count", 0),
             ("frg", "FRG", "fragmentations", "lower", "count", 0))]
        + [_m("avg_rank", "Avg rank", "average rank over all metrics, as listed when read", "lower", "score", 1,
              "The official ranking: the rank on each metric, averaged. It changes whenever the board changes.", group="Ranking")],
        ["mota_veh", "mota_ped", "idf1_veh", "idf1_ped", "sw_veh", "sw_ped"], 453, 1278),
    _board(
        "argoverse-stereo", "Argoverse", "Argoverse", "Stereo matching", "Depth, flow and geometry",
        "Disparity from stereo image pairs, scored as the share of bad pixels (as on the KITTI 2015 stereo benchmark) at error thresholds "
        "of 3, 5 and 10 pixels, over all pixels, foreground and background. The official ranking uses all pixels at 10 pixels; the 2022 "
        "competition also asked for a prediction time below 200 ms.",
        "err10_all",
        [_m("err%d_%s" % (px, part), "%s %d px" % (label, px), "bad pixels over %s, error threshold %d px" % (long, px), "lower", "percent", 2,
            group="Threshold %d px" % px)
         for px in (10, 5, 3)
         for part, label, long in (("all", "All", "all pixels"), ("fg", "FG", "foreground"), ("bg", "BG", "background"))]
        + [_m("params_m", "Parameters", "number of parameters in millions", "lower", "M", 1, group="Cost"),
           _m("time_ms", "Time", "inference time in milliseconds, as reported by the team", "lower", "ms", 1, group="Cost")],
        ["err10_all", "err10_fg", "err10_bg", "time_ms"], 1704, 4066),
]

# Metrics the leaderboard prints and an existing board does not have yet. They are written to the raw file all the same (a reader
# skips ids its board does not know) and proposed to the maintainer.
EXTRA_METRICS = {
    "argoverse2-forecasting": [
        _m("brier_minfde6", "Brier-minFDE6", "Brier minimum final displacement error, 6 modes", "lower", "m", 2,
           "minFDE6 plus the squared distance of the probability of the best mode from 1; the official ranking metric."),
        _m("minfde1", "minFDE1", "final displacement error of the top prediction", "lower", "m", 2),
        _m("minade1", "minADE1", "average displacement error of the top prediction", "lower", "m", 2),
        _m("mr1", "MR1", "miss rate of the top prediction", "lower", "fraction", 3)],
    "argoverse-trajectory-prediction": [
        _m("mr1", "MR1", "miss rate of the top prediction", "lower", "fraction", 3),
        _m("dac6", "DAC6", "drivable area compliance, 6 predictions", "higher", "fraction", 3,
           "Share of the predicted trajectories that stay in the drivable area.")],
}
EXTRA_METRICS["argoverse2-motion"] = EXTRA_METRICS["argoverse2-forecasting"]


# --- which leaderboard feeds which board --------------------------------------------------------------------------------
# columns: metric id -> (the column of the EvalAI leaderboard, the scale the leaderboard prints). The scale is "percent" or
# "fraction" for a number between 0 and 100 or 0 and 1, and None for anything else (metres, counts, degrees ...).
# `zero_is_missing` names the columns where a team that gave no figure is listed with 0 (parameters, run time).

_AV2_FORECAST = {
    "minfde6": ("minFDE (K=6)", None), "minade6": ("minADE (K=6)", None), "mr6": ("MR (K=6)", "fraction"),
    "brier_minfde6": ("brier-minFDE (K=6)", None), "minfde1": ("minFDE (K=1)", None), "minade1": ("minADE (K=1)", None),
    "mr1": ("MR (K=1)", "fraction"),
}
_OPENLANE = {
    "ols": ("OLS", "fraction"), "det_l": ("DET_l", "fraction"), "det_t": ("DET_t", "fraction"),
    "top_ll": ("TOP_ll", "fraction"), "top_lt": ("TOP_lt", "fraction"),
}


def _columns(mapping, fractions=(), percents=()):
    return {mid: (label, "fraction" if mid in fractions else "percent" if mid in percents else None) for mid, label in mapping.items()}


BOARDS = [
    {"board": "argoverse2-forecasting", "challenge": 1719, "split_id": 4098, "split": "test", "columns": _AV2_FORECAST},
    {"board": "argoverse2-motion", "challenge": 1719, "split_id": 4098, "split": "test", "columns": _AV2_FORECAST},
    {"board": "nuplan-closed-loop", "challenge": 1856, "split_id": 4360, "split": "test",
     "columns": {"nr_cls": ("ch2_overall_score", "fraction"), "r_cls": ("ch3_overall_score", "fraction")}},
    {"board": "nuplan-open-loop-planning", "challenge": 1856, "split_id": 4360, "split": "test",
     "columns": {"score": ("ch1_overall_score", "fraction")}},
    {"board": "occ3d-nuscenes", "challenge": 2045, "split_id": 4838, "split": "test",
     "columns": {"miou": ("mIoU", "percent")}},
    {"board": "openlane-v2-subset-a-topology", "challenge": 1925, "split_id": 4549, "split": "test", "columns": _OPENLANE},
    {"board": "openlane-v2-online-mapping", "challenge": 1925, "split_id": 4549, "split": "test", "columns": _OPENLANE},
    {"board": "argoverse2-occupancy-forecasting", "challenge": 1977, "split_id": 4662, "split": "test",
     "columns": {"l1": ("L1", None), "absrel": ("AbsRel", None), "nfcd": ("NFCD", None), "cd": ("CD", None)}},
    {"board": "argoverse2-scenario-mining", "challenge": 2662, "split_id": 6908, "split": "test",
     "columns": _columns({"hota_temporal": "HOTA-Temporal", "hota_track": "HOTA-Track", "timestamp_ba": "Timestamp BA", "log_ba": "Log BA"},
                         percents=("hota_temporal", "hota_track", "timestamp_ba", "log_ba"))},
    {"board": "argoverse2-scenario-mining-temporal", "challenge": 2662, "split_id": 6910, "split": "test",
     "columns": _columns({"timestamp_ba": "Timestamp BA", "log_ba": "Log BA"}, percents=("timestamp_ba", "log_ba"))},
    {"board": "argoverse-trajectory-prediction", "challenge": 454, "split_id": 1279, "split": "test",
     "columns": {"brier_min_fde6": ("brier-minFDE (K=6)", None), "min_fde6": ("minFDE (K=6)", None), "min_ade6": ("minADE (K=6)", None),
                 "mr6": ("MR (K=6)", "fraction"), "min_fde1": ("minFDE (K=1)", None), "min_ade1": ("minADE (K=1)", None),
                 "mr1": ("MR (K=1)", "fraction"), "dac6": ("DAC (K=6)", "fraction")}},
    {"board": "argoverse-3d-detection", "challenge": 725, "split_id": 1974, "split": "test",
     "columns": dict([("avg_cds", ("AVG-CDS", "fraction"))] + [
         ("%s_%s" % (mid, cls), ("%s:%s" % (letter, col), "fraction" if mid in ("cds", "ap") else None))
         for mid, col in (("cds", "CDS"), ("ap", "AP"), ("ate", "ATE"), ("ase", "ASE"), ("aoe", "AOE"))
         for cls, letter in (("veh", "V"), ("ped", "P"), ("bus", "B"))])},
    {"board": "argoverse-3d-tracking", "challenge": 453, "split_id": 1278, "split": "test",
     "columns": dict([("avg_rank", ("AVG-RANK", None))] + [
         ("%s_%s" % (mid, cls), ("%s:%s" % (letter, col), scale))
         for mid, col, scale in (("mota", "MOTA", "percent"), ("motpd", "MOTPD", None), ("motpo", "MOTPO", None), ("motpi", "MOTPI", None),
                                 ("idf1", "IDF1", "fraction"), ("mt", "MT", "fraction"), ("ml", "ML", "fraction"), ("fp", "FP", None),
                                 ("fn", "FN", None), ("sw", "SW", None), ("frg", "FRG", None))
         for cls, letter in (("veh", "C"), ("ped", "P"))])},
    {"board": "argoverse-stereo", "challenge": 1704, "split_id": 4066, "split": "test",
     "zero_is_missing": ("params_m", "time_ms"),         # teams that gave no cost figures are listed with 0
     "columns": dict([("err%d_%s" % (px, part), ("%s:%d" % (part, px), "percent"))
                      for px in (10, 5, 3) for part in ("all", "fg", "bg")]
                     + [("params_m", ("#parameters (M)", None)), ("time_ms", ("Inference time (ms)", None))])},
]

# Challenges that are looked at (the phase list and the phase splits are requested) but whose leaderboards are only read when the
# API says they are public. Streaming perception: every phase has `leaderboard_public` false, so nothing is read.
CHECK_ONLY = {800: "Argoverse-HD streaming perception"}

CHALLENGE_NAMES = {1719: "Argoverse 2 motion forecasting", 1856: "nuPlan planning", 2045: "3D occupancy prediction (CVPR 2023)",
                   1925: "OpenLane topology (CVPR 2023)", 1977: "Argoverse 2 4D occupancy forecasting",
                   2662: "Argoverse 2 scenario mining", 454: "Argoverse motion forecasting", 453: "Argoverse 3D tracking",
                   725: "Argoverse 3D detection", 1704: "Argoverse stereo"}


# --- requests and cache ---------------------------------------------------------------------------------------------

class ApiError(Exception):
    def __init__(self, code, url):
        Exception.__init__(self, "HTTP %s for %s" % (code, url))
        self.code = code
        self.url = url


_sleep = time.sleep
_clock = time.monotonic
_last_request = [None]


def _http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def request_json(url, tries=3):
    """One GET of a JSON document, at least PAUSE seconds after the previous request. A 429 or a server error is retried after a
    wait; anything else (a 401, a 403, a 404, an answer that is not JSON) is an error and is not worked around."""
    delay = 5.0
    for attempt in range(tries):
        last = _last_request[0]
        if last is not None and _clock() - last < PAUSE:
            _sleep(PAUSE - (_clock() - last))
        _last_request[0] = _clock()
        try:
            body = _http_get(url)
        except urllib.error.HTTPError as exc:
            retry = (exc.headers or {}).get("Retry-After") or ""
            if exc.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                _sleep(float(retry) if retry.isdigit() else delay)
                delay *= 2
                continue
            raise ApiError(exc.code, url)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
            _sleep(delay)
            delay *= 2
            continue
        try:
            return json.loads(body.decode("utf-8"))
        except ValueError:
            raise ApiError("an answer that is not JSON", url)
    raise RuntimeError("unreachable")


def scrub(value):
    """The answer without what participants typed into a form, and with every e-mail address cut down to its domain."""
    if isinstance(value, str):
        return strip_email_addresses(value)
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in PERSONAL_KEYS}
    return value


def api_get(url, name, refresh=False):
    """The JSON behind url, from the cache when there is a file called name and refresh is off."""
    path = CACHE / name
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    data = scrub(request_json(url))
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def scrub_cache():
    """Rewrites cached answers that were saved before scrub() existed. Returns the number of files changed."""
    changed = 0
    for path in sorted(CACHE.glob("*.json")) if CACHE.exists() else []:
        data = json.loads(path.read_text(encoding="utf-8"))
        clean = scrub(data)
        if clean != data:
            path.write_text(json.dumps(clean, ensure_ascii=False), encoding="utf-8")
            changed += 1
    return changed


def discover(cid, refresh=False):
    """(challenge, {phase id: phase}, {phase split id: split}) of a challenge, three requests when nothing is cached."""
    challenge = api_get("%s/challenges/challenge/%d/" % (API, cid), "challenge-%d.json" % cid, refresh)
    phases = api_get("%s/challenges/challenge/%d/challenge_phase" % (API, cid), "phases-%d.json" % cid, refresh)
    splits = api_get("%s/challenges/%d/challenge_phase_split" % (API, cid), "splits-%d.json" % cid, refresh)
    phase_list = phases.get("results", []) if isinstance(phases, dict) else phases
    return challenge, {p["id"]: p for p in phase_list}, {s["id"]: s for s in splits}


def fetch_leaderboard(split_id, refresh=False):
    """Every row of a leaderboard. page_size=1000 holds the whole board; a `next` link is followed all the same."""
    url = "%s/jobs/challenge_phase_split/%d/leaderboard/?page_size=%d" % (API, split_id, PAGE_SIZE)
    rows, page = [], 1
    while url:
        name = "leaderboard-%d.json" % split_id if page == 1 else "leaderboard-%d-p%d.json" % (split_id, page)
        data = api_get(url, name, refresh)
        rows.extend(data.get("results") or [])
        url, page = data.get("next"), page + 1
    return rows


def public_problem(challenge, phase, split):
    """Why a leaderboard may not be read without a login, or None when it may."""
    if not challenge.get("published"):
        return "the challenge is not published"
    if challenge.get("anonymous_leaderboard"):
        return "the leaderboard is anonymous"
    if not phase:
        return "the phase of the split is not in the phase list"
    if not phase.get("leaderboard_public"):
        return "leaderboard_public is false for the phase"
    if split.get("visibility") != PUBLIC:
        return "the phase split has visibility %s, not %d (public)" % (split.get("visibility"), PUBLIC)
    if split.get("show_scores_on_leaderboard") is False:
        return "the phase split does not show scores on the leaderboard"
    return None


# --- rows -> entries --------------------------------------------------------------------------------------------------

PAPER_LINK = re.compile(
    r"^https?://(?:www\.)?(?:arxiv\.org/(?:abs|pdf)/|openaccess\.thecvf\.com/|ieeexplore\.ieee\.org/|openreview\.net/(?:forum|pdf)|"
    r"(?:[\w-]+\.)?sciencedirect\.com/science/article/|link\.springer\.com/|dl\.acm\.org/doi/|(?:dx\.)?doi\.org/|proceedings\.mlr\.press/|"
    r"papers\.nips\.cc/|proceedings\.neurips\.cc/|(?:[\w-]+\.)?onlinelibrary\.wiley\.com/doi/|www\.ecva\.net/papers/|ojs\.aaai\.org/)", re.I)
CODE_LINK = re.compile(r"^https?://(?:www\.)?(?:github\.com|gitlab\.com|gitee\.com|codeberg\.org|bitbucket\.org)/[^/\s]+/[^/\s]+", re.I)


def classify_link(text):
    """(paper_url, code_url) of the link a team gave. A home page, a profile or a text that is no link is neither."""
    url = (text or "").strip()
    if not re.match(r"^https?://\S+$", url):
        return None, None
    if CODE_LINK.match(url):
        return None, url
    if PAPER_LINK.match(url) or url.lower().split("?")[0].endswith(".pdf"):
        return url, None
    return None, None


def day(text):
    m = re.match(r"(\d{4}-\d{2}-\d{2})", text or "")
    return m.group(1) if m else None


def number(value):
    """The value as a number, or None for null, text, booleans, NaN and infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def to_board_scale(value, api_scale, unit):
    """A value on the scale the board's metric unit says. The leaderboard prints `api_scale` ("percent", "fraction" or None); a
    "fraction" metric is divided by 100 when the leaderboard prints percent, a "percent" metric multiplied by 100 when it prints
    fractions. The arithmetic is done on the decimal text of the number, so 54.76 becomes 0.5476 and not 0.5476000000000001."""
    if api_scale == "percent" and unit == "fraction":
        return float(Decimal(repr(float(value))) / 100)
    if api_scale == "fraction" and unit == "percent":
        return float(Decimal(repr(float(value))) * 100)
    return float(value)


def load_boards():
    try:
        return {b["id"]: b for b in json.loads(CONFIG.read_text(encoding="utf-8"))["benchmarks"]}
    except (OSError, ValueError, KeyError):
        return {}


def board_metrics(board_id, boards=None):
    """(metrics by id, primary metric id) of a board: its own metrics from benchmarks.json when the board is there, else the
    definition in NEW_BOARDS, plus the proposed extra metrics for the ids the board does not have."""
    boards = load_boards() if boards is None else boards
    known = {b["id"]: b for b in NEW_BOARDS}
    board = boards.get(board_id) or known.get(board_id)
    if board is None:
        raise KeyError("no board %r in benchmarks.json or NEW_BOARDS" % board_id)
    metrics = {m["id"]: m for m in EXTRA_METRICS.get(board_id, [])}
    metrics.update({m["id"]: m for m in board["metrics"]})
    return metrics, board["primary_metric"]


def entries_from_rows(rows, spec, metrics, primary, phase_name, split_name, source_url, default_labels=None):
    """Normalised entries of one leaderboard for one board. A row without a number for the primary metric is skipped."""
    out = []
    for row in rows:
        result = row.get("result")
        if not isinstance(result, list) or row.get("error"):
            continue
        labels = ((row.get("leaderboard__schema") or {}).get("labels")) or default_labels or []
        index = {label: i for i, label in enumerate(labels)}
        values = {}
        for mid, (label, api_scale) in spec["columns"].items():
            metric = metrics.get(mid)
            if metric is None or label not in index or index[label] >= len(result):
                continue
            v = number(result[index[label]])
            if v is not None and not (v == 0 and mid in spec.get("zero_is_missing", ())):
                values[mid] = to_board_scale(v, api_scale, metric["unit"])
        if primary not in values:
            continue
        team = strip_email_addresses((row.get("submission__participant_team__team_name") or "").strip()) or None
        method = strip_email_addresses((row.get("submission__method_name") or "").strip())
        paper_url, code_url = classify_link(strip_email_addresses(row.get("submission__participant_team__team_url") or ""))
        notes = "EvalAI phase: %s. Dataset split: %s." % (phase_name, split_name)
        if row.get("submission__is_baseline"):
            notes += " Marked as a baseline on the leaderboard."
        out.append({
            "name": method or team or "(unnamed)",
            "date": day(row.get("submission__submitted_at")),
            "split": spec["split"],
            "values": values,
            "paper_url": paper_url,
            "code_url": code_url,
            "team": team,
            "source_url": source_url,
            "notes": notes,
        })
    return out


# --- the run ----------------------------------------------------------------------------------------------------------

def fetch(refresh=False, only=None, boards=None, check_only=None):
    """Reads every configured leaderboard that the API gives without a login and writes leaderboards/data/raw/<board>.evalai.json.
    Returns {"written": {board: rows}, "skipped": [(what, why)], "problems": [text]}."""
    boards = BOARDS if boards is None else boards
    check_only = CHECK_ONLY if check_only is None else check_only
    result = {"written": {}, "skipped": [], "problems": []}
    if scrub_cache():
        print("  scrubbed personal data out of older cache files", flush=True)
    known = load_boards()
    RAW.mkdir(parents=True, exist_ok=True)

    found = {}                                          # challenge id -> (challenge, phases, splits) or an error text
    wanted = [b for b in boards if not only or b["board"] in only]
    for cid in dict.fromkeys([b["challenge"] for b in wanted] + ([] if only else list(check_only))):
        try:
            found[cid] = discover(cid, refresh)
        except (ApiError, urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            found[cid] = str(exc)
            result["skipped"].append(("challenge %d" % cid, "cannot be read: %s" % exc))

    for cid, name in ([] if only else sorted(check_only.items())):
        info = found.get(cid)
        if isinstance(info, tuple):
            challenge, phases, splits = info
            why = [public_problem(challenge, phases.get(s["challenge_phase"]), s) for s in splits.values()]
            if why and all(why):
                result["skipped"].append(("%s (challenge %d)" % (name, cid),
                                          "%d phase splits, none public: %s" % (len(why), "; ".join(sorted(set(why))))))
            else:
                result["problems"].append("%s (challenge %d) has a public leaderboard now; add a board for it" % (name, cid))

    done = {}                                           # phase split id -> rows, so two boards on one leaderboard cost one request
    for spec in wanted:
        board, cid, split_id = spec["board"], spec["challenge"], spec["split_id"]
        info = found.get(cid)
        if not isinstance(info, tuple):
            continue
        challenge, phases, splits = info
        split = splits.get(split_id)
        if split is None:
            result["skipped"].append((board, "phase split %d is not in the split list of challenge %d" % (split_id, cid)))
            continue
        phase = phases.get(split.get("challenge_phase"))
        why = public_problem(challenge, phase, split)
        if why:
            result["skipped"].append((board, why))
            continue
        try:
            metrics, primary = board_metrics(board, known)
        except KeyError as exc:
            result["problems"].append(str(exc))
            continue
        labels = (split.get("leaderboard_schema") or {}).get("labels") or []
        missing = [mid for mid, (label, _) in spec["columns"].items() if label not in labels]
        if missing:
            result["problems"].append("%s: the leaderboard has no column for %s" % (board, ", ".join(missing)))
        if primary not in spec["columns"] or primary in missing:
            result["skipped"].append((board, "the primary metric %s has no column on the leaderboard" % primary))
            continue
        try:
            if split_id not in done:
                done[split_id] = fetch_leaderboard(split_id, refresh)
        except (ApiError, urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            result["skipped"].append((board, "the leaderboard cannot be read: %s" % exc))
            continue
        source_url = "%s/%d/leaderboard/%d" % (WEB, cid, split_id)
        entries = entries_from_rows(done[split_id], spec, metrics, primary, phase.get("name"), split.get("dataset_split_name"), source_url, labels)
        (RAW / ("%s.evalai.json" % board)).write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        result["written"][board] = len(entries)
        print("  %s: %d of %d rows" % (board, len(entries), len(done[split_id])), flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("boards", nargs="*", help="board ids (default: all)")
    parser.add_argument("--refresh", action="store_true", help="request everything again instead of using the cache")
    parser.add_argument("--boards", dest="print_boards", action="store_true", help="print the new board definitions as JSON and stop")
    args = parser.parse_args(argv)
    if args.print_boards:
        print(json.dumps({"source": SOURCE, "new_boards": NEW_BOARDS}, indent=1, ensure_ascii=False))
        return 0
    result = fetch(refresh=args.refresh, only=set(args.boards) or None)
    for what, why in result["skipped"]:
        print("  skipped %s: %s" % (what, why))
    for text in result["problems"]:
        print("  problem: %s" % text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
