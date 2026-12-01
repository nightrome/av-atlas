import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts" / "official"))
import evalai  # noqa: E402

BENCHMARKS = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))
BOARDS_BY_ID = {b["id"]: b for b in BENCHMARKS["benchmarks"]}

# --- fixtures: the shape and the numbers of real answers, with invented teams -------------------------------------------

OCC_LABELS = ["mIoU", "others", "barrier", "bicycle", "bus", "car", "construction_vehicle", "motorcycle", "pedestrian", "traffic_cone",
              "trailer", "truck", "driveable_surface", "other_flat", "sidewalk", "terrain", "manmade", "vegetation"]
AV2_LABELS = ["minFDE (K=6)", "minFDE (K=1)", "minADE (K=6)", "minADE (K=1)", "MR (K=6)", "MR (K=1)", "brier-minFDE (K=6)"]
NUPLAN_LABELS = ["combined_overall_score", "ch1_overall_score", "ch1_avg_displacement_error_within_bound",
                 "ch1_final_displacement_error_within_bound", "ch1_miss_rate_within_bound", "ch1_avg_heading_error_within_bound",
                 "ch1_final_heading_error_within_bound", "ch2_overall_score", "ch2_ego_is_making_progress", "ch2_drivable_area_compliance",
                 "ch2_driving_direction_compliance", "ch2_ego_is_comfortable", "ch2_no_ego_at_fault_collisions",
                 "ch2_time_to_collision_within_bound", "ch2_ego_progress_along_expert_route", "ch2_speed_limit_compliance",
                 "ch3_overall_score", "ch3_ego_is_making_progress", "ch3_drivable_area_compliance", "ch3_driving_direction_compliance",
                 "ch3_ego_is_comfortable", "ch3_no_ego_at_fault_collisions", "ch3_time_to_collision_within_bound",
                 "ch3_ego_progress_along_expert_route", "ch3_speed_limit_compliance"]
MINING_LABELS = ["HOTA-Temporal", "HOTA-Track", "Timestamp BA", "Log BA"]
STEREO_LABELS = ["all:10", "fg:10", "bg:10", "all*:10", "fg*:10", "bg*:10", "all:5", "fg:5", "bg:5", "all*:5", "fg*:5", "bg*:5",
                 "all:3", "fg:3", "bg:3", "all*:3", "fg*:3", "bg*:3", "#parameters (M)", "#flops (T)", "#activations (G)",
                 "Inference time (ms)", "Device name"]


def row(team, method, result, labels, submitted="2023-11-06T01:16:16.827785Z", url="", baseline=False, metadata=None, error=None):
    return {
        "id": 1, "submission__participant_team": 7, "submission__participant_team__team_name": team,
        "submission__participant_team__team_url": url, "submission__is_baseline": baseline, "submission__is_public": True,
        "challenge_phase_split": 4838, "result": result, "error": error,
        "leaderboard__schema": {"labels": labels, "default_order_by": labels[0]},
        "submission__submitted_at": submitted, "submission__method_name": method, "submission__id": 99,
        "submission__submission_metadata": metadata, "submission__is_verified_by_host": False,
        "filtering_score": result[0] if isinstance(result, list) else None, "filtering_error": 0,
    }


AT = "@"                         # addresses are put together here so that no address stands in this file
FORM = [{"name": "E-mail", "type": "text", "value": "jane.doe" + AT + "example.org", "required": True},
        {"name": "Institution", "type": "text", "value": "Example Institute", "required": True},
        {"name": "Authors", "type": "text", "value": "Jane Doe, John Roe", "required": True}]

OCC_ROWS = [
    row("Team Alpha", "Method A", [54.76, 25.65, 58.85, 44.42, 57.54, 63.27, 38.63, 51.5, 52.75, 41.89, 59.7, 49.96, 84.69, 55.42, 60.48,
                                   57.72, 67.3, 61.07], OCC_LABELS, metadata=FORM),
    row("Team Beta", "", [54.19, 28.95, 57.98, 46.4, 52.36, 63.07, 35.68, 48.81, 42.98, 41.75, 60.82, 49.56, 87.29, 58.29, 65.93, 63.3, 64.28,
                          53.76], OCC_LABELS, submitted="2023-06-01T13:28:01.784916Z", url="https://github.com/example-org/example-repo"),
    row("Team Gamma", "Method C", [None, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17], OCC_LABELS),     # no mIoU
    row("Team Delta", "Method D", None, OCC_LABELS),                                                              # no result at all
]

AV2_ROWS = [
    row("Team Alpha", "Method A", [1.0684, 3.5377, 0.5714, 1.4167, 0.1202, 0.5054, 1.6248], AV2_LABELS, submitted="2025-09-06T06:21:11.914117Z"),
    row("Team Beta", "", [1.0208, 3.6318, 0.5665, 1.4614, 0.11, 0.5061, 1.6317], AV2_LABELS, submitted="2025-06-07T23:42:48.264441Z",
        url="https://arxiv.org/abs/2406.14422"),
]

NUPLAN_ROW = row("Team Alpha", "", [0.8952154084279447, 0.8289212224597774, 0.8152219981836212, 0.5965715209272454, 0.9616935483870968,
                                    0.944365343545413, 0.9206465760854531, 0.92761246430484, 0.9939516129032258, 1.0, 1.0,
                                    0.9193548387096774, 0.9879032258064516, 0.9254032258064516, 0.9141307331628707, 0.9971559805652329,
                                    0.9291125385192167, 0.9919354838709677, 1.0, 1.0, 0.9254032258064516, 0.9929435483870968,
                                    0.9536290322580645, 0.8845181030167152, 0.9972308582955975], NUPLAN_LABELS, baseline=True,
                 url="jane.roe" + AT + "example.org")

MINING_ROW = row("Team Alpha", "Method A", [38.49589776451749, 52.62914597547256, 74.31790227757992, 77.12430055955237], MINING_LABELS)

STEREO_ROWS = [
    row("Team Alpha", "", [1.6005984139172529, 1.7809750534207605, 1.5269576210404572, 1.6004675353169202, 1.780968327658401,
                           1.5267759247221857, 3.256712503245776, 2.7277063123292136, 3.472685233656199, 3.256583827401665,
                           2.7276996513963456, 3.472507127473208, 7.08634121822018, 4.00331292599226, 8.345022212201341, 7.0861,
                           4.0033, 8.3449, 0.0, 0.0, 0.0, 0.0, ""], STEREO_LABELS),
    row("Team Beta", "", [2.467625616498945, 2.6729108724985715, 2.383815600638025, 2.46726741869028, 2.6729108724985715, 2.383310730321891,
                          4.712388502130897, 3.7197626170061024, 5.1176391898686475, 4.712038548447853, 3.7197626170061024,
                          5.117148458871605, 8.435019760523263, 4.982961165563784, 9.844361528335881, 8.4, 4.9, 9.8, 9.374274, 1.2, 3.4,
                          672.4873600319927, "Example GPU"], STEREO_LABELS),
]


def spec(board, columns, **extra):
    d = {"board": board, "challenge": 9001, "split_id": 11, "split": "test", "columns": columns}
    d.update(extra)
    return d


def entries(rows, board_spec, board_id, phase="Test Phase", split="Test Split"):
    metrics, primary = evalai.board_metrics(board_id)
    return evalai.entries_from_rows(rows, board_spec, metrics, primary, phase, split, "https://eval.ai/example")


# --- parsing --------------------------------------------------------------------------------------------------------------

class ParsingTests(unittest.TestCase):
    def setUp(self):
        self.spec = spec("occ3d-nuscenes", {"miou": ("mIoU", "percent")})
        self.out = entries(OCC_ROWS, self.spec, "occ3d-nuscenes")

    def test_rows_without_the_primary_metric_are_skipped(self):
        self.assertEqual([e["team"] for e in self.out], ["Team Alpha", "Team Beta"])

    def test_an_entry_has_exactly_the_agreed_fields(self):
        self.assertEqual(set(self.out[0]), {"name", "date", "split", "values", "paper_url", "code_url", "team", "source_url", "notes"})
        e = self.out[0]
        self.assertEqual((e["name"], e["team"], e["date"], e["split"]), ("Method A", "Team Alpha", "2023-11-06", "test"))
        self.assertEqual(e["source_url"], "https://eval.ai/example")
        self.assertIn("Test Phase", e["notes"])

    def test_the_method_name_comes_first_and_the_team_name_stands_in_for_a_missing_one(self):
        self.assertEqual(self.out[1]["name"], "Team Beta")

    def test_a_link_is_a_paper_or_code_or_nothing(self):
        self.assertEqual(evalai.classify_link("https://arxiv.org/abs/2406.14422"), ("https://arxiv.org/abs/2406.14422", None))
        self.assertEqual(evalai.classify_link("https://github.com/example-org/example-repo"), (None, "https://github.com/example-org/example-repo"))
        self.assertEqual(evalai.classify_link("https://openaccess.thecvf.com/content/CVPR2023/papers/Doe_Title_CVPR_2023_paper.pdf")[1], None)
        self.assertIsNotNone(evalai.classify_link("https://example.org/files/report.pdf")[0])
        for text in ("", None, "TBD", "https://example.github.io/project/", "https://github.com/example-org", "example.org",
                     "https://scholar.google.com/citations?user=abc"):
            self.assertEqual(evalai.classify_link(text), (None, None), text)

    def test_links_land_in_the_right_field(self):
        beta = self.out[1]
        self.assertEqual((beta["paper_url"], beta["code_url"]), (None, "https://github.com/example-org/example-repo"))
        av2 = entries(AV2_ROWS, spec("argoverse2-forecasting", {"minfde6": ("minFDE (K=6)", None)}), "argoverse2-forecasting")
        self.assertEqual(av2[1]["paper_url"], "https://arxiv.org/abs/2406.14422")

    def test_a_baseline_is_noted_and_an_email_in_the_link_field_is_dropped(self):
        e = entries([NUPLAN_ROW], spec("nuplan-closed-loop", {"nr_cls": ("ch2_overall_score", "fraction")}), "nuplan-closed-loop")[0]
        self.assertIn("baseline", e["notes"])
        self.assertEqual((e["paper_url"], e["code_url"]), (None, None))

    def test_a_row_with_an_error_or_text_instead_of_numbers_is_skipped(self):
        bad = [row("Team Alpha", "A", [54.76] + [1] * 17, OCC_LABELS, error="evaluation failed"),
               row("Team Beta", "B", ["n/a"] + [1] * 17, OCC_LABELS),
               row("Team Gamma", "C", [True] + [1] * 17, OCC_LABELS)]
        self.assertEqual(entries(bad, self.spec, "occ3d-nuscenes"), [])

    def test_a_column_the_leaderboard_does_not_have_is_left_out_and_a_missing_primary_skips_the_row(self):
        s = spec("occ3d-nuscenes", {"miou": ("mIoU", "percent"), "ghost": ("No such column", None)})
        out = entries(OCC_ROWS[:1], s, "occ3d-nuscenes")
        self.assertEqual(list(out[0]["values"]), ["miou"])
        gone = spec("occ3d-nuscenes", {"miou": ("mIoU renamed", "percent")})
        self.assertEqual(entries(OCC_ROWS[:1], gone, "occ3d-nuscenes"), [])

    def test_the_date_is_the_day_of_the_last_submission(self):
        self.assertEqual(evalai.day("2025-09-06T06:21:11.914117Z"), "2025-09-06")
        self.assertIsNone(evalai.day(None))
        self.assertIsNone(evalai.day("last week"))

    def test_numbers_are_kept_as_the_api_gives_them(self):
        av2 = entries(AV2_ROWS, spec("argoverse2-forecasting", {"minfde6": ("minFDE (K=6)", None), "minade6": ("minADE (K=6)", None),
                                                               "mr6": ("MR (K=6)", "fraction"), "brier_minfde6": ("brier-minFDE (K=6)", None)}),
                      "argoverse2-forecasting")
        self.assertEqual(av2[0]["values"], {"minfde6": 1.0684, "minade6": 0.5714, "mr6": 0.1202, "brier_minfde6": 1.6248})

    def test_one_leaderboard_feeds_two_boards_from_different_columns(self):
        closed = entries([NUPLAN_ROW], spec("nuplan-closed-loop", {"nr_cls": ("ch2_overall_score", "fraction"),
                                                                    "r_cls": ("ch3_overall_score", "fraction")}), "nuplan-closed-loop")
        opened = entries([NUPLAN_ROW], spec("nuplan-open-loop-planning", {"score": ("ch1_overall_score", "fraction")}), "nuplan-open-loop-planning")
        self.assertEqual(closed[0]["values"], {"nr_cls": 0.92761246430484, "r_cls": 0.9291125385192167})
        self.assertEqual(opened[0]["values"], {"score": 0.8289212224597774})

    def test_a_zero_that_means_no_figure_is_dropped_only_where_the_board_says_so(self):
        s = spec("argoverse-stereo", {"err10_all": ("all:10", "percent"), "params_m": ("#parameters (M)", None),
                                       "time_ms": ("Inference time (ms)", None)}, zero_is_missing=("params_m", "time_ms"))
        out = entries(STEREO_ROWS, s, "argoverse-stereo")
        self.assertEqual(list(out[0]["values"]), ["err10_all"])
        self.assertEqual(out[1]["values"], {"err10_all": 2.467625616498945, "params_m": 9.374274, "time_ms": 672.4873600319927})


# --- scales ---------------------------------------------------------------------------------------------------------------

class ScaleTests(unittest.TestCase):
    def test_a_percentage_becomes_a_fraction_without_rounding_error(self):
        self.assertEqual(evalai.to_board_scale(54.76, "percent", "fraction"), 0.5476)
        self.assertEqual(evalai.to_board_scale(38.49589776451749, "percent", "fraction"), 0.3849589776451749)
        self.assertEqual(evalai.to_board_scale(0.06, "percent", "fraction"), 0.0006)
        self.assertEqual(evalai.to_board_scale(100, "percent", "fraction"), 1.0)

    def test_a_fraction_becomes_a_percentage_for_a_percent_metric(self):
        self.assertEqual(evalai.to_board_scale(0.0123, "fraction", "percent"), 1.23)

    def test_other_values_are_not_touched(self):
        self.assertEqual(evalai.to_board_scale(1.0684, None, "m"), 1.0684)
        self.assertEqual(evalai.to_board_scale(0.1202, "fraction", "fraction"), 0.1202)
        self.assertEqual(evalai.to_board_scale(1.6005984139172529, "percent", "percent"), 1.6005984139172529)
        self.assertEqual(evalai.to_board_scale(17, None, "count"), 17.0)

    def test_percent_leaderboards_arrive_on_the_scale_of_the_board(self):
        occ = entries(OCC_ROWS[:1], spec("occ3d-nuscenes", {"miou": ("mIoU", "percent")}), "occ3d-nuscenes")
        self.assertEqual(occ[0]["values"], {"miou": 0.5476})
        mining = entries([MINING_ROW], spec("argoverse2-scenario-mining", {
            "hota_temporal": ("HOTA-Temporal", "percent"), "log_ba": ("Log BA", "percent")}), "argoverse2-scenario-mining")
        self.assertEqual(mining[0]["values"], {"hota_temporal": 0.3849589776451749, "log_ba": 0.7712430055955237})

    def test_numbers_that_are_not_numbers_are_ignored(self):
        for v in (None, "1.5", True, float("nan"), float("inf"), [1], {}):
            self.assertIsNone(evalai.number(v), repr(v))
        self.assertEqual(evalai.number(3), 3.0)


# --- requests, cache and privacy ---------------------------------------------------------------------------------------------

LEADERBOARD = {"count": 4, "next": None, "previous": None, "results": OCC_ROWS}
CHALLENGE = {"id": 9001, "title": "Example challenge", "published": True, "anonymous_leaderboard": False,
             "terms_and_conditions": "<p>Questions to jane.doe" + AT + "example.org please.</p>"}
PHASES = {"count": 2, "next": None, "previous": None, "results": [
    {"id": 1, "name": "Test Phase", "leaderboard_public": True},
    {"id": 2, "name": "Hidden Phase", "leaderboard_public": False}]}
SPLITS = [
    {"id": 11, "challenge_phase": 1, "challenge_phase_name": "Test Phase", "dataset_split_name": "Test Split", "visibility": 3,
     "show_scores_on_leaderboard": True, "leaderboard_schema": {"labels": OCC_LABELS, "default_order_by": "mIoU"}},
    {"id": 12, "challenge_phase": 2, "challenge_phase_name": "Hidden Phase", "dataset_split_name": "Test Split", "visibility": 3,
     "show_scores_on_leaderboard": True, "leaderboard_schema": {"labels": OCC_LABELS, "default_order_by": "mIoU"}},
]
URL = {
    "challenge": "https://eval.ai/api/challenges/challenge/9001/",
    "phases": "https://eval.ai/api/challenges/challenge/9001/challenge_phase",
    "splits": "https://eval.ai/api/challenges/9001/challenge_phase_split",
    "board11": "https://eval.ai/api/jobs/challenge_phase_split/11/leaderboard/?page_size=1000",
    "board12": "https://eval.ai/api/jobs/challenge_phase_split/12/leaderboard/?page_size=1000",
}


class FakeApi:
    """Stands in for the network: answers from a dict, records the time of every request on a clock that only moves when the
    code sleeps."""

    def __init__(self, answers):
        self.answers = dict(answers)
        self.log = []
        self.now = [100.0]

    def get(self, url):
        self.log.append((url, self.now[0]))
        if url not in self.answers:
            raise urllib.error.HTTPError(url, 404, "not found", None, None)
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer).encode("utf-8")

    def sleep(self, seconds):
        self.now[0] += seconds

    def clock(self):
        return self.now[0]

    def urls(self):
        return [u for u, _ in self.log]


def good_answers():
    return {URL["challenge"]: CHALLENGE, URL["phases"]: PHASES, URL["splits"]: SPLITS, URL["board11"]: LEADERBOARD, URL["board12"]: LEADERBOARD}


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.api = FakeApi(good_answers())
        for p in (mock.patch.object(evalai, "RAW", root), mock.patch.object(evalai, "CACHE", root / "_cache" / "evalai"),
                  mock.patch.object(evalai, "_http_get", self.api.get), mock.patch.object(evalai, "_sleep", self.api.sleep),
                  mock.patch.object(evalai, "_clock", self.api.clock), mock.patch.object(evalai, "_last_request", [None])):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.root = root
        self.boards = [spec("occ3d-nuscenes", {"miou": ("mIoU", "percent")})]

    def run_fetch(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return evalai.fetch(boards=kw.pop("boards", self.boards), check_only=kw.pop("check_only", {}), **kw)

    def test_a_public_board_is_read_and_written_as_one_file(self):
        result = self.run_fetch()
        self.assertEqual(result["written"], {"occ3d-nuscenes": 2})
        data = json.loads((self.root / "occ3d-nuscenes.evalai.json").read_text(encoding="utf-8"))
        self.assertEqual([e["values"] for e in data], [{"miou": 0.5476}, {"miou": 0.5419}])
        self.assertEqual(data[0]["source_url"], "https://eval.ai/web/challenges/challenge-page/9001/leaderboard/11")
        self.assertIn("EvalAI phase: Test Phase", data[0]["notes"])

    def test_one_request_per_endpoint_and_at_least_two_seconds_between_them(self):
        self.run_fetch()
        self.assertEqual(self.api.urls(), [URL["challenge"], URL["phases"], URL["splits"], URL["board11"]])
        times = [t for _, t in self.api.log]
        self.assertTrue(all(b - a >= 2.0 for a, b in zip(times, times[1:])), times)

    def test_a_rerun_makes_no_request_until_refresh_is_asked_for(self):
        self.run_fetch()
        first = len(self.api.log)
        self.run_fetch()
        self.assertEqual(len(self.api.log), first)
        self.run_fetch(refresh=True)
        self.assertEqual(len(self.api.log), 2 * first)

    def test_two_boards_on_one_leaderboard_cost_one_request(self):
        self.boards.append(spec("surroundocc-occupancy", {"miou": ("mIoU", "percent")}))
        result = self.run_fetch()
        self.assertEqual(sorted(result["written"]), ["occ3d-nuscenes", "surroundocc-occupancy"])
        self.assertEqual(self.api.urls().count(URL["board11"]), 1)

    def test_a_leaderboard_that_is_not_public_is_not_requested(self):
        private = spec("occ3d-nuscenes", {"miou": ("mIoU", "percent")}, split_id=12)
        result = self.run_fetch(boards=[private])
        self.assertEqual(result["written"], {})
        self.assertIn("leaderboard_public is false", result["skipped"][0][1])
        self.assertNotIn(URL["board12"], self.api.urls())

    def test_a_split_that_is_not_public_or_a_challenge_that_is_not_published_is_skipped(self):
        splits = [dict(SPLITS[0], visibility=1)]
        self.api.answers[URL["splits"]] = splits
        self.assertIn("visibility", self.run_fetch()["skipped"][0][1])
        self.assertNotIn(URL["board11"], self.api.urls())
        self.assertIn("not published", evalai.public_problem(dict(CHALLENGE, published=False), PHASES["results"][0], SPLITS[0]))
        self.assertIn("anonymous", evalai.public_problem(dict(CHALLENGE, anonymous_leaderboard=True), PHASES["results"][0], SPLITS[0]))
        self.assertIsNone(evalai.public_problem(CHALLENGE, PHASES["results"][0], SPLITS[0]))

    def test_check_only_challenges_are_looked_at_but_their_boards_are_not_read(self):
        hidden = {"count": 1, "next": None, "previous": None, "results": [dict(PHASES["results"][0], leaderboard_public=False)]}
        self.api.answers[URL["phases"]] = hidden
        result = self.run_fetch(boards=[], check_only={9001: "Example"})
        self.assertEqual(result["written"], {})
        self.assertEqual(self.api.urls(), [URL["challenge"], URL["phases"], URL["splits"]])
        self.assertEqual(result["skipped"][0][0], "Example (challenge 9001)")
        self.assertIn("none public", result["skipped"][0][1])

    def test_a_check_only_challenge_that_turns_public_is_flagged_as_a_problem(self):
        result = self.run_fetch(boards=[], check_only={9001: "Example"})
        self.assertEqual(result["skipped"], [])
        self.assertIn("public leaderboard now", result["problems"][0])
        self.assertNotIn(URL["board11"], self.api.urls())

    def test_a_missing_primary_column_skips_the_board_and_says_so(self):
        gone = [spec("occ3d-nuscenes", {"miou": ("mIoU renamed", "percent")})]
        result = self.run_fetch(boards=gone)
        self.assertEqual(result["written"], {})
        self.assertIn("primary metric", result["skipped"][0][1])
        self.assertTrue(result["problems"])

    def test_a_forbidden_or_missing_endpoint_is_reported_and_not_worked_around(self):
        self.api.answers[URL["challenge"]] = urllib.error.HTTPError(URL["challenge"], 403, "forbidden", None, None)
        result = self.run_fetch()
        self.assertEqual(result["written"], {})
        self.assertIn("403", result["skipped"][0][1])
        self.assertEqual(self.api.urls(), [URL["challenge"]])            # no retry, nothing else asked

    def test_a_busy_server_is_retried_after_a_wait(self):
        busy = urllib.error.HTTPError(URL["challenge"], 429, "slow down", None, None)
        calls = []
        real = self.api.get

        def flaky(url):
            calls.append(url)
            if len(calls) == 1:
                raise busy
            return real(url)
        with mock.patch.object(evalai, "_http_get", flaky):
            self.assertEqual(evalai.request_json(URL["challenge"])["id"], 9001)
        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(self.api.now[0] - 100.0, 5.0)

    def test_an_answer_that_is_not_json_is_an_error(self):
        with mock.patch.object(evalai, "_http_get", lambda url: b"<html>app page</html>"):
            with self.assertRaises(evalai.ApiError):
                evalai.request_json(URL["challenge"])

    def test_the_cache_holds_no_personal_data(self):
        self.run_fetch()
        for path in (self.root / "_cache" / "evalai").glob("*.json"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("@", text, path.name)
            self.assertNotIn("submission_metadata", text, path.name)
            self.assertNotIn("Jane Doe", text, path.name)
        board = json.loads((self.root / "_cache" / "evalai" / "leaderboard-11.json").read_text(encoding="utf-8"))
        self.assertEqual(len(board["results"]), 4)
        self.assertEqual(board["results"][0]["result"][0], 54.76)          # the numbers are untouched
        terms = json.loads((self.root / "_cache" / "evalai" / "challenge-9001.json").read_text(encoding="utf-8"))
        self.assertIn("example.org", terms["terms_and_conditions"])          # an address is cut down to its domain

    def test_older_cache_files_are_cleaned_on_the_next_run(self):
        cache = self.root / "_cache" / "evalai"
        cache.mkdir(parents=True)
        (cache / "leaderboard-11.json").write_text(json.dumps(LEADERBOARD), encoding="utf-8")
        self.assertEqual(evalai.scrub_cache(), 1)
        self.assertNotIn("jane.doe", (cache / "leaderboard-11.json").read_text(encoding="utf-8"))
        self.assertEqual(evalai.scrub_cache(), 0)

    def test_a_second_page_of_a_leaderboard_is_followed(self):
        page1 = dict(LEADERBOARD, results=OCC_ROWS[:1], next=URL["board11"] + "&page=2")
        page2 = dict(LEADERBOARD, results=OCC_ROWS[1:2], next=None)
        self.api.answers[URL["board11"]] = page1
        self.api.answers[URL["board11"] + "&page=2"] = page2
        self.assertEqual(len(evalai.fetch_leaderboard(11)), 2)
        self.assertEqual(len(self.api.log), 2)


# --- the configuration -----------------------------------------------------------------------------------------------------

class ConfigurationTests(unittest.TestCase):
    def test_every_board_has_its_metrics_and_a_scale_that_fits_their_unit(self):
        for s in evalai.BOARDS:
            metrics, primary = evalai.board_metrics(s["board"])
            self.assertIn(primary, s["columns"], s["board"])
            self.assertIn(s["split"], ("test", "val", "unknown"), s["board"])
            for mid, (label, scale) in s["columns"].items():
                self.assertIn(mid, metrics, "%s: %s" % (s["board"], mid))
                self.assertIn(scale, (None, "percent", "fraction"))
                unit = metrics[mid]["unit"]
                if unit in ("fraction", "percent"):
                    self.assertIsNotNone(scale, "%s %s: a %s metric needs to know what the leaderboard prints" % (s["board"], mid, unit))
                else:
                    self.assertIsNone(scale, "%s %s" % (s["board"], mid))
            self.assertTrue(set(s.get("zero_is_missing", ())) <= set(s["columns"]), s["board"])

    def test_a_board_that_exists_uses_its_own_units_and_a_new_board_is_defined_here(self):
        new = {b["id"] for b in evalai.NEW_BOARDS}
        for s in evalai.BOARDS:
            self.assertTrue(s["board"] in BOARDS_BY_ID or s["board"] in new, s["board"])
        for bid, extras in evalai.EXTRA_METRICS.items():
            self.assertIn(bid, BOARDS_BY_ID, bid)
            own = {m["id"]: m for m in BOARDS_BY_ID[bid]["metrics"]}
            for m in extras:
                if m["id"] in own:
                    self.assertEqual(own[m["id"]]["unit"], m["unit"], (bid, m["id"]))

    def test_two_boards_on_the_same_leaderboard_name_the_same_challenge(self):
        seen = {}
        for s in evalai.BOARDS:
            self.assertEqual(seen.setdefault(s["split_id"], s["challenge"]), s["challenge"])
        self.assertEqual(len({s["board"] for s in evalai.BOARDS}), len(evalai.BOARDS))

    def test_new_boards_are_shaped_like_the_existing_ones(self):
        self.assertTrue(evalai.NEW_BOARDS)
        required = ("id", "dataset", "family", "task", "area", "split", "description", "primary_metric", "default_sort", "metrics",
                    "default_metrics", "filters", "sources")
        self.assertTrue(set(required) - {"default_metrics"} <= set(BOARDS_BY_ID["argoverse2-motion"]))        # the shape of an existing board
        for b in evalai.NEW_BOARDS:
            self.assertTrue(set(required) <= set(b), (b["id"], set(required) - set(b)))
            ids = [m["id"] for m in b["metrics"]]
            self.assertEqual(len(ids), len(set(ids)), b["id"])
            self.assertIn(b["primary_metric"], ids)
            self.assertEqual(b["default_sort"], b["primary_metric"])
            self.assertTrue(set(b["default_metrics"]) <= set(ids), b["id"])
            self.assertIn(b["area"], BENCHMARKS["areas"], b["id"])
            groups = [bool(m.get("group")) for m in b["metrics"]]
            self.assertTrue(all(groups) or not any(groups), b["id"])
            for m in b["metrics"]:
                self.assertTrue({"id", "label", "name", "direction", "unit", "decimals", "description", "pwc"} <= set(m), m["id"])
                self.assertIn(m["direction"], ("higher", "lower"))
                self.assertIsInstance(m["decimals"], int)
            self.assertTrue(b["sources"]["evalai"]["page"].startswith("https://eval.ai/web/challenges/challenge-page/"))
            if b["id"] not in BOARDS_BY_ID:
                self.assertEqual(b["family"], b["dataset"].split(" ")[0])
            self.assertTrue(any(s["board"] == b["id"] for s in evalai.BOARDS), b["id"])

    def test_every_column_of_a_new_board_is_a_metric_of_it_and_the_other_way_round(self):
        specs = {s["board"]: s for s in evalai.BOARDS}
        for b in evalai.NEW_BOARDS:
            self.assertEqual(set(specs[b["id"]]["columns"]), {m["id"] for m in b["metrics"]}, b["id"])

    def test_the_source_declaration_is_complete_and_avoids_the_banned_wording(self):
        src = evalai.SOURCE
        self.assertEqual(src["id"], "evalai")
        self.assertEqual(src["kind"], "official")
        self.assertTrue({"label", "site", "terms", "licence_note", "mark", "short"} <= set(src))
        self.assertEqual(len(src["mark"]["text"]), 2)
        self.assertRegex(src["mark"]["color"], r"^#[0-9a-f]{6}$")
        self.assertEqual(src["licence_note"].count(". "), 0)                # one sentence
        self.assertNotRegex(json.dumps(src) + json.dumps(evalai.NEW_BOARDS) + json.dumps(evalai.EXTRA_METRICS), r"(?i)organi[sz]er")

    def test_the_public_sources_of_other_boards_are_not_touched(self):
        for src in ("nuscenes_org", "pwc", "paper", "sceneflow_av2"):
            self.assertIn(src, BENCHMARKS["sources"])
        self.assertTrue(evalai.USER_AGENT.startswith("av-atlas-leaderboards"))
        self.assertGreaterEqual(evalai.PAUSE, 2.0)


if __name__ == "__main__":
    unittest.main()
