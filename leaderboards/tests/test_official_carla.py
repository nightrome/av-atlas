import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LB = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("official_carla", LB / "scripts" / "official" / "carla.py")
carla = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(carla)
REAL_READ_URL = carla.read_url           # the tests below replace carla.read_url, so keep the real one

# Rows copied from the four files the leaderboard page loads (a few of each shape).
LB1 = {"entries": [
    {"team_name": "IAD *", "method_name": "TCP_div_loss_all_data_alpha_0.",
     "metrics": [70.739, 95.601, 0.749, 1.16, 23.161, 10.313, 8.899, 28.883, 7.168, 0.0, 13.661, 17.097]},
    {"team_name": "SDfusionNet", "method_name": "",
     "metrics": [64.948, 80.172, 0.798, 0.0, 20.701, 19.065, 27.443, 0.0, 12.747, 0.0, 61.429, 17.014]},
    {"team_name": "NFS", "method_name": "TCP reproduced",
     "metrics": [58.563, 83.135, 0.698, 0.0, 17.915, 47.624, 15.074, 27.121, 4.03, 0.0, 19.739, 50.843]},
    {"team_name": "NITK *", "method_name": "VisionTransFuser",
     "metrics": [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]},
    {"team_name": "sunshade *", "method_name": "kem", "metrics": [0.0] * 12},
]}
LB2 = {"entries": [
    {"team_name": "LLM4AD", "method_name": "CarLLaVA",
     "metrics": [6.865, 18.083, 0.423, 0.053, 1.173, 0.053, 0.0, 0.107, 0.013, 0.08, 0.0, 0.453, 0.0, 0.133, 0.0]},
    {"team_name": "LRM", "method_name": "CaRINA hybrid 2023 - CNN-Plann",
     "metrics": [1.232, 9.555, 0.311, 0.249, 1.643, 0.249, 0.249, 0.398, 0.428, 0.1, 0.299, 0.598, 0.1, 1.195, 0.149]},
    {"team_name": "CARLA_Leaderboard", "method_name": "",
     "metrics": [0.25, 15.2, 0.103, 1.228, 2.487, 0.787, 0.031, 0.944, 0.474, 0.504, 0.0, 0.126, 0.126, 0.693, 0.189]},
    {"team_name": "zzzzzzxxxxx *", "method_name": "", "metrics": [0.0] * 15},
]}
EMPTY = {"entries": []}


class ParseTests(unittest.TestCase):
    def test_a_method_name_wins_and_the_team_is_kept_apart(self):
        entries, _ = carla.parse_board(LB1, carla.COLUMNS_1)
        by_name = {e["name"]: e for e in entries}
        self.assertEqual(by_name["TCP reproduced"]["team"], "NFS")
        self.assertEqual(by_name["TCP_div_loss_all_data_alpha_0."]["team"], "IAD")

    def test_a_team_without_a_method_name_is_listed_under_the_team_name(self):
        entries, _ = carla.parse_board(LB1, carla.COLUMNS_1)
        e = [x for x in entries if x["name"] == "SDfusionNet"][0]
        self.assertIsNone(e["team"])                        # nothing to add under the name
        self.assertEqual(e["notes"], "")

    def test_the_star_after_a_team_is_taken_off_the_name_and_noted(self):
        entries, _ = carla.parse_board(LB1, carla.COLUMNS_1)
        e = [x for x in entries if x["team"] == "IAD"][0]
        self.assertNotIn("*", e["team"])
        self.assertEqual(e["notes"], "Marked * on the page.")

    def test_a_name_the_page_cuts_short_stays_as_listed(self):
        entries, _ = carla.parse_board(LB2, carla.COLUMNS_2)
        self.assertIn("CaRINA hybrid 2023 - CNN-Plann", [e["name"] for e in entries])

    def test_fixed_fields(self):
        entries, _ = carla.parse_board(LB2, carla.COLUMNS_2)
        for e in entries:
            self.assertEqual(list(e), ["name", "date", "split", "values", "paper_url", "code_url", "team", "source_url", "notes"])
            self.assertEqual((e["date"], e["split"], e["paper_url"], e["code_url"]), (None, "test", None, None))
            self.assertEqual(e["source_url"], "https://leaderboard.carla.org/leaderboard/")
            self.assertNotRegex(json.dumps(e), r"(?i)organi[sz]er")

    def test_markup_and_entities_in_a_name_are_read_as_the_page_shows_them(self):
        data = {"entries": [{"team_name": "<b>Demo</b> &amp; Co", "method_name": "  Flow\n 2 ", "metrics": [5.0] + [0.5] * 11}]}
        entries, _ = carla.parse_board(data, carla.COLUMNS_1)
        self.assertEqual((entries[0]["name"], entries[0]["team"]), ("Flow 2", "Demo & Co"))

    def test_an_empty_team_and_method_is_anonymous_like_on_the_page(self):
        data = {"entries": [{"team_name": "", "method_name": "", "metrics": [5.0] + [0.5] * 11}]}
        entries, _ = carla.parse_board(data, carla.COLUMNS_1)
        self.assertEqual(entries[0]["name"], "Anonymous")


class ValueTests(unittest.TestCase):
    def test_columns_follow_the_page_in_both_versions(self):
        ids1 = [c[0] for c in carla.COLUMNS_1]
        ids2 = [c[0] for c in carla.COLUMNS_2]
        self.assertEqual(ids1[:3], ["ds", "rc", "ip"])
        self.assertEqual((len(ids1), len(ids2)), (12, 15))
        self.assertEqual(ids2[:12], ids1)
        self.assertEqual(ids2[12:], ["yield_emergency", "scenario_timeout", "min_speed"])
        self.assertEqual(len(set(ids2)), 15)

    def test_numbers_are_the_files_numbers(self):
        entries, _ = carla.parse_board(LB1, carla.COLUMNS_1)
        row = LB1["entries"][0]["metrics"]
        self.assertEqual(list(entries[0]["values"].values()), row)
        self.assertEqual(list(entries[0]["values"]), [c[0] for c in carla.COLUMNS_1])
        entries, _ = carla.parse_board(LB2, carla.COLUMNS_2)
        self.assertEqual(list(entries[0]["values"].values()), LB2["entries"][0]["metrics"])
        self.assertEqual(entries[0]["values"]["yield_emergency"], 0.0)
        self.assertEqual(entries[0]["values"]["scenario_timeout"], 0.133)
        self.assertEqual(entries[1]["values"]["min_speed"], 0.149)

    def test_only_the_metrics_of_the_board_are_written_on_the_scale_of_their_unit(self):
        units = {"ds": "score", "rc": "score", "ip": "score"}
        entries, _ = carla.parse_board(LB1, carla.COLUMNS_1, units)
        self.assertEqual(entries[0]["values"], {"ds": 70.739, "rc": 95.601, "ip": 0.749})

    def test_a_fraction_metric_is_the_printed_percent_divided_by_100_exactly(self):
        units = {"ds": "fraction", "rc": "fraction", "ip": "fraction"}
        v = carla.parse_board(LB1, carla.COLUMNS_1, units)[0][0]["values"]
        self.assertEqual(v, {"ds": 0.70739, "rc": 0.95601, "ip": 0.749})     # the 0-to-1 infraction penalty is left alone

    def test_a_percent_metric_is_written_as_printed_and_a_percent_penalty_is_times_100(self):
        units = {"ds": "percent", "rc": "percent", "ip": "percent", "coll_veh": "score"}
        v = carla.parse_board(LB1, carla.COLUMNS_1, units)[0][0]["values"]
        self.assertEqual(v, {"ds": 70.739, "rc": 95.601, "ip": 74.9, "coll_veh": 23.161})

    def test_the_scale_function_alone(self):
        f = carla.on_unit_scale
        self.assertEqual(f(70.739, carla.PERCENT, "fraction"), 0.70739)
        self.assertEqual(f(70.739, carla.PERCENT, "percent"), 70.739)
        self.assertEqual(f(70.739, carla.PERCENT, "score"), 70.739)
        self.assertEqual(f(0.749, carla.INTERVAL, "percent"), 74.9)
        self.assertEqual(f(0.749, carla.INTERVAL, "fraction"), 0.749)
        self.assertEqual(f(1.16, carla.RATE, "fraction"), 1.16)
        self.assertEqual(f(0, carla.PERCENT, "fraction"), 0.0)
        self.assertIsNone(f(None, carla.PERCENT, "fraction"))
        self.assertIsNone(f(float("nan"), carla.PERCENT, "score"))
        self.assertIsNone(f(True, carla.PERCENT, "score"))
        self.assertEqual(f("12.5", carla.PERCENT, "score"), 12.5)

    def test_without_board_units_every_column_is_written_as_printed(self):
        entries, _ = carla.parse_board(LB2, carla.COLUMNS_2, None)
        self.assertEqual(len(entries[0]["values"]), 15)


class SkipTests(unittest.TestCase):
    def test_a_row_of_zeros_is_left_out_with_its_reason_and_a_zero_score_with_a_penalty_is_kept(self):
        entries, skipped = carla.parse_board(LB1, carla.COLUMNS_1)
        names = [e["name"] for e in entries]
        self.assertNotIn("kem", names)
        self.assertIn("VisionTransFuser", names)             # driving score 0, infraction penalty 1.0: a real (empty) run
        self.assertEqual(len(skipped), 1)
        self.assertEqual((skipped[0]["team"], skipped[0]["method"]), ("sunshade *", "kem"))
        self.assertIn("0", skipped[0]["reason"])
        _, skipped = carla.parse_board(LB2, carla.COLUMNS_2)
        self.assertEqual([s["team"] for s in skipped], ["zzzzzzxxxxx *"])

    def test_rows_without_a_driving_score_are_left_out(self):
        data = {"entries": [
            {"team_name": "A", "method_name": "", "metrics": None},
            {"team_name": "B", "method_name": "", "metrics": []},
            {"team_name": "C", "method_name": "", "metrics": [None] + [0.5] * 11},
            {"team_name": "D", "method_name": "", "metrics": ["n/a"] + [0.5] * 11},
            {"team_name": "E", "method_name": "", "metrics": [3.0] + [0.5] * 11},
        ]}
        entries, skipped = carla.parse_board(data, carla.COLUMNS_1)
        self.assertEqual([e["name"] for e in entries], ["E"])
        self.assertEqual([s["team"] for s in skipped], ["A", "B", "C", "D"])

    def test_a_row_with_another_number_of_columns_is_an_error_not_a_misread(self):
        data = {"entries": [{"team_name": "A", "method_name": "", "metrics": [3.0] * 15}]}
        with self.assertRaises(ValueError):
            carla.parse_board(data, carla.COLUMNS_1)

    def test_a_board_whose_metrics_the_file_does_not_have_gets_no_row(self):
        entries, skipped = carla.parse_board(LB1, carla.COLUMNS_1, {"yield_emergency": "score"})     # a 2.0-only metric
        self.assertEqual(entries, [])
        self.assertEqual(len(skipped), 5)
        self.assertEqual(sum("board's metrics" in s["reason"] for s in skipped), 4)

    def test_an_empty_file_gives_no_rows(self):
        self.assertEqual(carla.parse_board(EMPTY, carla.COLUMNS_2), ([], []))


class ConfigTests(unittest.TestCase):
    CFG = {"benchmarks": [{"id": "b1", "metrics": [{"id": "ds", "unit": "fraction"}, {"id": "ip"}]}]}

    def test_units_come_from_the_board_and_an_unknown_board_has_none(self):
        self.assertEqual(carla.board_units("b1", self.CFG), {"ds": "fraction", "ip": "score"})
        self.assertIsNone(carla.board_units("b2", self.CFG))
        self.assertIsNone(carla.board_units("b2", {}))

    def test_the_existing_boards_are_covered_by_the_columns(self):
        cfg = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))
        boards = {b["id"]: b for b in cfg["benchmarks"]}
        self.assertEqual(set(carla.BOARDS), {"carla-leaderboard", "carla-leaderboard-map", "carla-leaderboard-2", "carla-leaderboard-2-map"})
        for board_id, (stem, columns) in carla.BOARDS.items():
            if board_id not in boards:                      # the 2.0 boards until they are added
                continue
            ids = [m["id"] for m in boards[board_id]["metrics"]]
            self.assertTrue(set(ids) <= {c[0] for c in columns}, board_id)
            self.assertIn(boards[board_id]["primary_metric"], ids)
            self.assertEqual(boards[board_id].get("split"), "test", board_id)


class FetchTests(unittest.TestCase):
    FILES = {"lb1_sensors": LB1, "lb1_map": LB1, "lb2_sensors": LB2, "lb2_map": LB2}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.requests = []

        def read_url(url):
            self.requests.append(url)
            stem = url.rsplit("/", 1)[1][:-len(".json")]
            return json.dumps(self.FILES[stem]).encode("utf-8")

        patches = [mock.patch.object(carla, "RAW", root / "raw"), mock.patch.object(carla, "CACHE", root / "raw" / "_cache" / "carla"),
                   mock.patch.object(carla, "CONFIG", root / "no-such-benchmarks.json"), mock.patch.object(carla, "PAUSE", 0),
                   mock.patch.object(carla, "read_url", read_url), mock.patch("sys.stdout", io.StringIO())]      # fetch prints a summary
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.raw = root / "raw"

    def written(self, board_id):
        return json.loads((self.raw / ("%s.carla_leaderboard.json" % board_id)).read_text(encoding="utf-8"))

    def test_one_request_per_file_and_one_file_per_board(self):
        counts = carla.fetch()
        self.assertEqual(sorted(self.requests), sorted("https://leaderboard.carla.org/debug/%s.json" % s for s in self.FILES))
        self.assertEqual(counts, {"carla-leaderboard": 4, "carla-leaderboard-map": 4, "carla-leaderboard-2": 3, "carla-leaderboard-2-map": 3})
        for board_id, n in counts.items():
            self.assertEqual(len(self.written(board_id)), n)
        self.assertEqual(len(self.written("carla-leaderboard-2")[0]["values"]), 15)     # no board in the config: every column

    def test_a_rerun_reads_the_cache_and_makes_no_request(self):
        carla.fetch()
        self.assertEqual(len(self.requests), 4)
        before = self.written("carla-leaderboard")
        carla.fetch()
        self.assertEqual(len(self.requests), 4)
        self.assertEqual(self.written("carla-leaderboard"), before)
        carla.fetch(refresh=True)
        self.assertEqual(len(self.requests), 8)

    def test_the_raw_response_is_cached_as_received(self):
        carla.fetch()
        cached = json.loads((carla.CACHE / "lb2_map.json").read_text(encoding="utf-8"))
        self.assertEqual(cached, LB2)

    def test_an_answer_that_is_no_json_stops_the_run_and_is_not_cached(self):
        with mock.patch.object(carla, "read_url", lambda url: b"<html>Checking your browser</html>"):
            with self.assertRaises(ValueError):
                carla.fetch()
        self.assertFalse((carla.CACHE / "lb1_sensors.json").exists())

    def test_the_request_names_the_client(self):
        seen = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b"{}"

        def fake_urlopen(req, timeout=None):
            seen.append(req)
            return Resp()

        with mock.patch.object(carla.urllib.request, "urlopen", fake_urlopen):
            self.assertEqual(REAL_READ_URL("https://leaderboard.carla.org/debug/lb1_map.json"), b"{}")
        self.assertEqual(seen[0].get_header("User-agent"), "av-atlas-leaderboards")

    def test_units_of_an_existing_board_are_applied(self):
        cfg = {"benchmarks": [{"id": "carla-leaderboard", "metrics": [{"id": "ds", "unit": "fraction"}, {"id": "ip", "unit": "score"}]}]}
        (Path(self.tmp.name) / "cfg.json").write_text(json.dumps(cfg), encoding="utf-8")
        with mock.patch.object(carla, "CONFIG", Path(self.tmp.name) / "cfg.json"):
            carla.fetch()
        first = self.written("carla-leaderboard")[0]
        self.assertEqual(first["values"], {"ds": 0.70739, "ip": 0.749})


if __name__ == "__main__":
    unittest.main()
