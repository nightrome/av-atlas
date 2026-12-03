import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts"))
sys.path.insert(0, str(LB / "scripts" / "official"))
import build as bl  # noqa: E402
import hf_competitions as hf  # noqa: E402

# Cut-down copies of real answers of the public leaderboards (numbers as printed, team names and links made up).
# The NAVSIM v1 table: the team cell holds markdown, HTML anchors (quoted or not, "</a >" with a space), bold and tags.
V1 = """\
|   rank | id                          |   avg_seeds_score |   std_seeds_score |   best_seed_score |   num_seeds |   avg_seeds_no_at_fault_collisions |   avg_seeds_drivable_area_compliance |   avg_seeds_driving_direction_compliance |   avg_seeds_ego_progress |   avg_seeds_time_to_collision_within_bound |   avg_seeds_comfort | submission_datetime   |
|-------:|:----------------------------|------------------:|------------------:|------------------:|------------:|-----------------------------------:|-------------------------------------:|-----------------------------------------:|-------------------------:|-------------------------------------------:|--------------------:|:----------------------|
|      1 | Team Alpha                  |           96.4393 |          nan      |           96.4393 |           1 |                            99.5142 |                              99.7777 |                                  96.8426 |                  94.2064 |                                    97.7688 |             99.9918 | 2026-11-30 04:36:58   |
|      4 | [Method Beta](https://example.org/beta/) | 96.0503 | nan | 96.0503 | 1 | 99.1808 | 99.152 | 94.2738 | 95.1604 | 96.8302 | 99.9259 | 2026-10-08 07:09:20 |
|      7 | <a href=https://github.com/example-org/gamma>Gamma-Drive</a> | 95.5968 | nan | 95.5968 | 1 | 99.1726 | 99.3413 | 95.8875 | 93.5706 | 97.1019 | 100 | 2026-10-03 16:53:26 |
|     11 | **[Delta](https://github.com/example-org/delta)** | 95.3688 | nan | 95.3688 | 1 | 99.1973 | 99.5636 | 97.2131 | 92.5179 | 97.2995 | 100 | 2026-09-08 05:43:18 |
|     14 | [**Epsilon**](https://arxiv.org/abs/2601.00001) | 95.0215 | nan | 95.0215 | 1 | 99.4401 | 99.2837 | 96.9249 | 91.6094 | 97.7359 | 99.8189 | 2026-11-16 20:08:22 |
|     18 | <strong><a href="https://github.com/example-org/zeta">Zeta</a></strong> | 94.8755 | nan | 94.8755 | 1 | 99.1643 | 99.4648 | 97.3654 | 91.3058 | 97.4971 | 99.9918 | 2026-09-23 14:49:23 |
|     25 | <a href="https://arxiv.org/html/2601.00002v1">Eta</a> | 94.0721 | nan | 94.0721 | 1 | 99.012 | 98.4192 | 94.4014 | 92.2415 | 96.0563 | 99.9177 | 2026-10-04 10:01:39 |
|     39 | <a href="https://github.com/example-org/theta">Theta</a > | 88.0157 | nan | 88.0157 | 1 | 98.1887 | 96.1963 | 98.1475 | 82.1677 | 94.7308 | 99.9835 | 2025-07-07 03:00:26 |
|     42 | <a href=https://github.com/example-org/toolkit/blob/main/docs/agents.md>Baseline: Constant</a> | 83.8822 | 0.4477 | 84.2937 | 3 | 97.777 | 92.6258 | 97.9678 | 78.88 | 92.892 | 99.9753 | 2024-09-03 15:24:57 |
|     45 | <a href="javascript:alert(1)">Iota</a> | 66.3989 | 0.9406 | 67.3885 | 3 | 93.0883 | 78.2617 | 90.4482 | 63.1987 | 84.0194 | 99.9726 | 2024-09-04 09:11:04 |
|     46 | Broken | nan | nan | nan | 1 | nan | nan | nan | nan | nan | nan | 2024-09-04 09:11:04 |
|     47 | Left | Right | 20.6517 | nan | 20.6517 | 1 | 68.0183 | 57.838 | 79.907 | 19.437 | 50.0329 | 100 | 2024-09-03 12:56:41 |
"""

# The NAVSIM v2 two-stage table of the challenge Space (team column "team_name"); only some of the 18 sub-score columns.
TWO_STAGE = """\
|   rank | team_name                  |   extended_pdm_score_combined |   no_at_fault_collisions_stage_one |   ego_progress_stage_two |   lane_keeping_stage_two | submission_datetime   |
|-------:|:---------------------------|------------------------------:|-----------------------------------:|-------------------------:|-------------------------:|:----------------------|
|      1 | Team Simple                |                       53.0582 |                            98.2143 |                  79.9752 |                  56.1499 | 2025-09-19 03:05:44   |
|      9 | Team Launch                |                       48.8439 |                            95      |                  84.6846 |                  57.5555 | 2025-09-20 13:06:15   |
|     19 | baseline_constant_velocity |                       17.5071 |                            86.0714 |                  72.6588 |                  51.6701 | 2025-08-27 07:35:22   |
"""

# The DriveLM table: no links in the team names, language metrics as fractions, CIDEr as the evaluator prints it.
DRIVELM = """\
|   rank | id       |   accuracy |   chatgpt |   language/Bleu_1 |   language/Bleu_4 |   language/ROUGE_L |   language/CIDEr |   match |   final_score | submission_datetime   |
|-------:|:---------|-----------:|----------:|------------------:|------------------:|-------------------:|-----------------:|--------:|--------------:|:----------------------|
|      1 | Team One |     0.7861 |    64.235 |            0.9411 |            0.8798 |             0.9377 |           7.8806 | 93.0625 |        0.7761 | 2024-12-29 14:39:49   |
|    135 | Team Two |     0      |    55.9666 |            0.0157 |            0.0005 |             0.0177 |           0      | 17.8506 |        0.2611 | 2024-08-22 02:19:09   |
|    136 | Team One |     0.1    |    25.3514 |            0.0034 |            0.0001 |             0.0808 |           0.0006 | 14.8021 |        0.1365 | 2024-12-12 13:20:50   |
"""


def board(board_id):
    return next(b for b in hf.BOARDS if b["board_id"] == board_id)


class TableTests(unittest.TestCase):
    def test_columns_and_rows_are_read_and_the_alignment_row_is_skipped(self):
        columns, rows, problems = hf.parse_table(V1)
        self.assertEqual(columns[:3], ["rank", "id", "avg_seeds_score"])
        self.assertEqual(columns[-1], "submission_datetime")
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["id"], "Team Alpha")
        self.assertEqual(problems, [])

    def test_a_team_name_with_a_bar_is_joined_again(self):
        _, rows, problems = hf.parse_table(V1)
        self.assertEqual(rows[-1]["id"], "Left | Right")
        self.assertEqual(rows[-1]["avg_seeds_score"], "20.6517")
        self.assertEqual(problems, [])

    def test_a_row_with_too_few_cells_is_reported(self):
        _, rows, problems = hf.parse_table("| rank | id | score |\n|--:|:--|--:|\n| 1 | Team |\n| 2 | Other | 3 |\n")
        self.assertEqual([r["id"] for r in rows], ["Other"])
        self.assertEqual(len(problems), 1)

    def test_an_answer_without_a_table_is_refused(self):
        with self.assertRaises(ValueError):
            hf.response_text(json.dumps({"response": "No teams yet. Why not make a submission?"}))
        with self.assertRaises(ValueError):
            hf.response_text("<html>sign in</html>")
        with self.assertRaises(ValueError):
            hf.response_text(json.dumps({"detail": "Not Found"}))
        self.assertTrue(hf.response_text(json.dumps({"response": V1})).startswith("|"))


class TeamCellTests(unittest.TestCase):
    def test_every_markup_form_gives_a_plain_name(self):
        forms = {
            "Team Alpha": "Team Alpha",
            "[Method Beta](https://example.org/beta/)": "Method Beta",
            "<a href=https://github.com/example-org/gamma>Gamma-Drive</a>": "Gamma-Drive",
            "**[Delta](https://github.com/example-org/delta)**": "Delta",
            "[**Epsilon**](https://arxiv.org/abs/2601.00001)": "Epsilon",
            '<strong><a href="https://github.com/example-org/zeta">Zeta</a></strong>': "Zeta",
            '<a href="https://github.com/example-org/theta">Theta</a >': "Theta",
            "<a href='https://example.org/'>**Kappa**</a>": "Kappa",
            "AMC_Zel": "AMC_Zel",                                    # a single underscore is part of the name
            "Genshin, launch!": "Genshin, launch!",
            "Tom &amp; Jerry": "Tom & Jerry",
        }
        for cell, name in forms.items():
            self.assertEqual(hf.parse_team(cell)[0], name, cell)

    def test_links_are_collected_and_unsafe_ones_dropped(self):
        self.assertEqual(hf.parse_team('<a href="https://github.com/example-org/theta">Theta</a >')[1], ["https://github.com/example-org/theta"])
        self.assertEqual(hf.parse_team("[Method Beta](https://example.org/beta/)")[1], ["https://example.org/beta/"])
        self.assertEqual(hf.parse_team('<a href="javascript:alert(1)">Iota</a>'), ("Iota", []))
        self.assertEqual(hf.parse_team("<a href=Link/to/repository>Method name</a>"), ("Method name", []))     # the template's own placeholder
        name, urls = hf.parse_team("Lambda https://github.com/example-org/lambda")
        self.assertEqual((name, urls), ("Lambda", ["https://github.com/example-org/lambda"]))

    def test_links_are_sorted_into_paper_code_and_project(self):
        self.assertEqual(hf.sort_links(["https://github.com/example-org/gamma"]), (None, "https://github.com/example-org/gamma", None))
        self.assertEqual(hf.sort_links(["https://arxiv.org/abs/2601.00001"]), ("https://arxiv.org/abs/2601.00001", None, None))
        self.assertEqual(hf.sort_links(["https://example.github.io/Project/"]), (None, None, "https://example.github.io/Project/"))
        self.assertEqual(hf.sort_links(["https://example.org/report.pdf"]), ("https://example.org/report.pdf", None, None))
        self.assertEqual(hf.sort_links(["https://github.com/example-org"]), (None, None, "https://github.com/example-org"))       # a user page is no repository
        # first of each kind, in the order of the cell
        paper, code, project = hf.sort_links(["https://example.org/", "https://github.com/a/b", "https://github.com/c/d", "https://arxiv.org/abs/2601.00003"])
        self.assertEqual((paper, code, project), ("https://arxiv.org/abs/2601.00003", "https://github.com/a/b", "https://example.org/"))

    def test_the_html_page_of_an_arxiv_paper_becomes_its_abstract_page(self):
        self.assertEqual(hf.clean_url("https://arxiv.org/html/2601.00002v1"), "https://arxiv.org/abs/2601.00002v1")
        self.assertEqual(bl.arxiv_of(hf.clean_url("https://arxiv.org/html/2601.00002v1")), "2601.00002")
        self.assertEqual(hf.clean_url("https://arxiv.org/pdf/2601.00002"), "https://arxiv.org/pdf/2601.00002")


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.entries, self.problems = hf.entries_from_response(V1, board("navsim-planning"))
        self.by_name = {e["name"]: e for e in self.entries}

    def test_rows_without_the_primary_metric_are_left_out_and_reported(self):
        self.assertEqual(len(self.entries), 11)
        self.assertNotIn("Broken", self.by_name)
        self.assertTrue(any("Broken" in p and "pdms" in p for p in self.problems))

    def test_numbers_stay_exactly_as_printed(self):
        first = self.by_name["Team Alpha"]
        self.assertEqual(first["values"], {"pdms": 96.4393, "nc": 99.5142, "dac": 99.7777, "ddc": 96.8426, "ep": 94.2064, "ttc": 97.7688, "comf": 99.9918})
        self.assertEqual(self.by_name["Gamma-Drive"]["values"]["comf"], 100.0)
        self.assertEqual(self.by_name["Gamma-Drive"]["values"]["dac"], 99.3413)

    def test_the_entry_has_the_agreed_fields(self):
        e = self.by_name["Team Alpha"]
        self.assertEqual(sorted(e), ["code_url", "date", "name", "notes", "paper_url", "project_url", "source_url", "split", "team", "values"])
        self.assertEqual(e["date"], "2026-11-30")
        self.assertEqual(e["split"], "test")
        self.assertIsNone(e["team"])                                               # the name is the team's; no separate affiliation
        self.assertEqual(e["source_url"], "https://huggingface.co/spaces/AGC2024-P/e2e-driving-navtest")
        self.assertEqual((e["paper_url"], e["code_url"], e["project_url"]), (None, None, None))
        self.assertEqual(e["notes"], "")

    def test_code_links_come_from_the_team_name(self):
        code = {n: e["code_url"] for n, e in self.by_name.items()}
        self.assertEqual(code["Gamma-Drive"], "https://github.com/example-org/gamma")
        self.assertEqual(code["Delta"], "https://github.com/example-org/delta")
        self.assertEqual(code["Zeta"], "https://github.com/example-org/zeta")
        self.assertEqual(code["Theta"], "https://github.com/example-org/theta")
        self.assertEqual(code["Baseline: Constant"], "https://github.com/example-org/toolkit/blob/main/docs/agents.md")
        self.assertIsNone(code["Team Alpha"])
        self.assertIsNone(code["Iota"])                                                    # a javascript: link is no link
        self.assertIsNone(code["Method Beta"])                                             # a project page is no repository
        self.assertEqual(self.by_name["Method Beta"]["project_url"], "https://example.org/beta/")

    def test_paper_links_come_from_the_team_name(self):
        self.assertEqual(self.by_name["Epsilon"]["paper_url"], "https://arxiv.org/abs/2601.00001")
        self.assertEqual(self.by_name["Eta"]["paper_url"], "https://arxiv.org/abs/2601.00002v1")
        self.assertIsNone(self.by_name["Epsilon"]["code_url"])

    def test_seeds_and_baselines_are_noted(self):
        self.assertEqual(self.by_name["Baseline: Constant"]["notes"], "Mean over 3 seeds. Listed as a baseline.")
        self.assertEqual(self.by_name["Iota"]["notes"], "Mean over 3 seeds.")
        self.assertEqual(self.by_name["Team Alpha"]["notes"], "")
        self.assertEqual(self.by_name["Left | Right"]["values"]["pdms"], 20.6517)

    def test_the_bar_in_a_name_does_not_shift_the_numbers(self):
        e = self.by_name["Left | Right"]
        self.assertEqual((e["date"], e["values"]["ttc"], e["values"]["comf"]), ("2024-09-03", 50.0329, 100.0))

    def test_a_missing_column_is_an_error_not_an_empty_board(self):
        with self.assertRaises(ValueError):
            hf.entries_from_response(TWO_STAGE, board("navsim-planning"))

    def test_notes_and_the_module_avoid_the_word_the_pages_may_not_use(self):
        for text in (V1, TWO_STAGE, DRIVELM):
            for b in hf.BOARDS:
                try:
                    entries, problems = hf.entries_from_response(text, b)
                except ValueError:
                    continue
                for e in entries:
                    self.assertNotRegex(e["notes"], r"(?i)organi[sz]er")
        self.assertNotRegex(Path(hf.__file__).read_text(encoding="utf-8"), r"(?i)organi[sz]er")


class OtherBoardTests(unittest.TestCase):
    def test_two_stage_table_maps_every_sub_score_to_its_stage(self):
        entries, problems = hf.entries_from_response(TWO_STAGE, board("navsim-v2-challenge"))
        self.assertEqual(problems, [])
        self.assertEqual(entries[0]["name"], "Team Simple")
        self.assertEqual(entries[0]["values"], {"epdms": 53.0582, "nc_s1": 98.2143, "ep_s2": 79.9752, "lk_s2": 56.1499})
        self.assertEqual(entries[1]["values"]["nc_s1"], 95.0)                      # "95" is a number too
        self.assertEqual(entries[0]["date"], "2025-09-19")
        self.assertEqual(entries[0]["source_url"], "https://huggingface.co/spaces/AGC2025/e2e-driving-2025")
        self.assertEqual(entries[2]["notes"], "Listed as a baseline.")

    def test_the_team_column_depends_on_the_space(self):
        self.assertEqual(board("navsim-v2-challenge")["name_column"], "team_name")
        self.assertEqual(board("navsim-v2-navhard")["name_column"], "id")
        with self.assertRaises(ValueError):
            hf.entries_from_response(TWO_STAGE, board("navsim-v2-navhard"))        # there the column is "id"

    def test_drivelm_values_keep_their_own_scales(self):
        entries, problems = hf.entries_from_response(DRIVELM, board("drivelm-driving-qa"))
        v = entries[0]["values"]
        self.assertEqual(v["bleu4"], 0.8798)                                       # fraction
        self.assertEqual(v["bleu1"], 0.9411)
        self.assertEqual(v["rouge_l"], 0.9377)
        self.assertEqual(v["accuracy"], 0.7861)
        self.assertEqual(v["final_score"], 0.7761)
        self.assertEqual(v["cider"], 7.8806)                                       # as the evaluator prints it
        self.assertEqual(v["gpt_score"], 64.235)                                   # 0-100, a score
        self.assertEqual(v["match"], 93.0625)
        self.assertEqual(entries[1]["values"]["accuracy"], 0.0)                    # a zero is a value
        self.assertEqual(entries[1]["values"]["cider"], 0.0)

    def test_a_team_name_listed_twice_is_reported_and_both_rows_kept(self):
        entries, problems = hf.entries_from_response(DRIVELM, board("drivelm-driving-qa"))
        self.assertEqual([e["name"] for e in entries], ["Team One", "Team Two", "Team One"])
        self.assertEqual(problems, ["team name listed 2 times: Team One"])


class ScaleTests(unittest.TestCase):
    def test_a_percent_column_becomes_a_fraction_without_float_noise(self):
        self.assertEqual(hf.to_unit("96.4393", "percent", "fraction"), 0.964393)
        self.assertEqual(hf.to_unit("100", "percent", "fraction"), 1.0)
        self.assertEqual(hf.to_unit("0", "percent", "fraction"), 0.0)
        self.assertEqual(hf.to_unit("65.0509", "percent", "fraction"), 0.650509)

    def test_a_fraction_column_becomes_a_percent(self):
        self.assertEqual(hf.to_unit("0.7861", "fraction", "percent"), 78.61)

    def test_a_score_or_a_matching_scale_is_left_alone(self):
        self.assertEqual(hf.to_unit("96.4393", "percent", "score"), 96.4393)
        self.assertEqual(hf.to_unit("0.7861", "fraction", "score"), 0.7861)
        self.assertEqual(hf.to_unit("0.7861", "fraction", "fraction"), 0.7861)
        self.assertEqual(hf.to_unit("96.4393", "percent", "percent"), 96.4393)

    def test_it_agrees_with_the_build_on_a_percent_printed_as_a_fraction_metric(self):
        for text in ("96.4393", "65.0509", "53.0582", "17.5071"):
            built = bl.normalise_value({"unit": "fraction"}, float(text), set())
            self.assertAlmostEqual(hf.to_unit(text, "percent", "fraction"), built, places=12)

    def test_a_board_metric_in_another_unit_is_converted_in_the_entries(self):
        spec = dict(board("navsim-planning"), metrics=[("pdms", "avg_seeds_score", "percent", "fraction")])
        entries, _ = hf.entries_from_response(V1, spec)
        self.assertEqual(entries[0]["values"], {"pdms": 0.964393})

    def test_a_cell_that_is_no_number_is_no_value(self):
        for cell in ("nan", "None", "", "-", "n/a", "inf"):
            self.assertIsNone(hf.number_text(cell), cell)
        for cell in ("95", "0", "96.4393", "-0.5", "1e-05"):
            self.assertEqual(hf.number_text(cell), cell)


class ConfigTests(unittest.TestCase):
    def test_metrics_the_boards_already_have_use_the_same_unit(self):
        cfg = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))
        existing = {b["id"]: b for b in cfg["benchmarks"]}
        for b in hf.BOARDS:
            if b["board_id"] not in existing:
                continue                                                           # a board that is new here
            declared = {m["id"]: m["unit"] for m in existing[b["board_id"]]["metrics"]}
            self.assertEqual(existing[b["board_id"]]["primary_metric"], b["primary"], b["board_id"])
            for metric_id, _, _, unit in b["metrics"]:
                if metric_id in declared:
                    self.assertEqual(declared[metric_id], unit, "%s %s" % (b["board_id"], metric_id))

    def test_every_board_has_a_distinct_id_space_and_host(self):
        for key in ("board_id", "space", "host"):
            values = [b[key] for b in hf.BOARDS]
            self.assertEqual(len(values), len(set(values)), key)
        for b in hf.BOARDS:
            self.assertEqual(b["host"], b["space"].lower().replace("/", "-") + ".hf.space")
            self.assertTrue(any(m[0] == b["primary"] for m in b["metrics"]), b["board_id"])


class RequestAndCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patches = [mock.patch.object(hf, "RAW", root / "raw"), mock.patch.object(hf, "CACHE", root / "raw" / "_cache" / "hf_competitions"),
                        mock.patch.object(sys, "stdout", io.StringIO())]          # fetch() reports on stdout
        for p in self.patches:
            p.start()
        self.root = root

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_the_request_is_the_public_leaderboard_post_of_the_page(self):
        seen = {}

        class Opener:
            def open(self, request, timeout=None):
                seen["request"] = request

                class Resp:
                    def __enter__(self_):
                        return self_

                    def __exit__(self_, *exc):
                        return False

                    def read(self_):
                        return b"{}"
                return Resp()

        with mock.patch.object(hf.urllib.request, "build_opener", return_value=Opener()):
            hf.post_leaderboard("agc2024-p-e2e-driving-navtest.hf.space")
        req = seen["request"]
        self.assertEqual(req.full_url, "https://agc2024-p-e2e-driving-navtest.hf.space/leaderboard")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(json.loads(req.data.decode("utf-8")), {"lb": "public"})
        self.assertEqual(req.get_header("User-agent"), "av-atlas-leaderboards")
        self.assertEqual(req.get_header("Content-type"), "application/json")
        self.assertFalse(req.has_header("Authorization"))
        self.assertFalse(req.has_header("Cookie"))

    def test_a_rerun_sends_nothing_and_refresh_sends_again(self):
        body = json.dumps({"response": V1}).encode("utf-8")
        with mock.patch.object(hf, "post_leaderboard", return_value=body) as post:
            first = hf.fetch(boards={"navsim-planning"}, pause=0)
            self.assertEqual(post.call_count, 1)
            second = hf.fetch(boards={"navsim-planning"}, pause=0)
            self.assertEqual(post.call_count, 1)                                   # served from the cache
            third = hf.fetch(refresh=True, boards={"navsim-planning"}, pause=0)
            self.assertEqual(post.call_count, 2)
        self.assertEqual(first, {"navsim-planning": 11})
        self.assertEqual(second, first)
        self.assertEqual(third, first)
        self.assertEqual((self.root / "raw" / "_cache" / "hf_competitions" / "agc2024-p-e2e-driving-navtest.json").read_bytes(), body)

    def test_the_board_file_holds_the_entries(self):
        body = json.dumps({"response": TWO_STAGE}).encode("utf-8")
        with mock.patch.object(hf, "post_leaderboard", return_value=body):
            written = hf.fetch(boards={"navsim-v2-challenge"}, pause=0)
        self.assertEqual(written, {"navsim-v2-challenge": 3})
        rows = json.loads((self.root / "raw" / "navsim-v2-challenge.hf_competition.json").read_text(encoding="utf-8"))
        self.assertEqual([r["name"] for r in rows], ["Team Simple", "Team Launch", "baseline_constant_velocity"])
        self.assertEqual(rows[0]["values"]["epdms"], 53.0582)

    def test_one_request_per_board_and_only_the_boards_asked_for(self):
        body = json.dumps({"response": DRIVELM}).encode("utf-8")
        with mock.patch.object(hf, "post_leaderboard", return_value=body) as post:
            hf.fetch(boards={"drivelm-driving-qa"}, pause=0)
        post.assert_called_once_with("agc2024-driving-with-language-official.hf.space")

    def test_a_board_that_answers_with_a_message_is_skipped_and_nothing_is_cached(self):
        body = json.dumps({"response": "Public leaderboard is disabled by the competition host."}).encode("utf-8")
        with mock.patch.object(hf, "post_leaderboard", return_value=body):
            written = hf.fetch(boards={"navsim-planning"}, pause=0)
        self.assertEqual(written, {})
        self.assertFalse((self.root / "raw" / "_cache" / "hf_competitions" / "agc2024-p-e2e-driving-navtest.json").exists())
        self.assertFalse((self.root / "raw" / "navsim-planning.hf_competition.json").exists())

    def test_a_refused_request_skips_the_board_and_keeps_the_old_cache(self):
        good = json.dumps({"response": V1}).encode("utf-8")
        with mock.patch.object(hf, "post_leaderboard", return_value=good):
            hf.fetch(boards={"navsim-planning"}, pause=0)
        error = hf.urllib.error.HTTPError("https://x/leaderboard", 403, "Forbidden", {}, None)
        with mock.patch.object(hf, "post_leaderboard", side_effect=error):
            written = hf.fetch(refresh=True, boards={"navsim-planning"}, pause=0)
        self.assertEqual(written, {})
        self.assertEqual((self.root / "raw" / "_cache" / "hf_competitions" / "agc2024-p-e2e-driving-navtest.json").read_bytes(), good)


if __name__ == "__main__":
    unittest.main()
