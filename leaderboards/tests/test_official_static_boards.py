import json
import sys
import tempfile
import unittest
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts" / "official"))
import static_boards as sb  # noqa: E402

PAGE = "https://example.org/board"

# --- ONCE: the markup of the real page (cells carry sdval/font tags), a few real rows -----------------------------------------

def once_cell(text):
    return '<td align="center" valign=middle sdval="%s" sdnum="1033;0;0.00"><font face="Arial Unicode MS" color="#000000">%s</font></td>' % (text, text)


def once_row(name, numbers):
    return '<tr><td height="20" align="center" valign=middle><font face="Arial Unicode MS" color="#000000">%s</font></td>%s</tr>' % (
        name, "".join(once_cell(n) for n in numbers.split()))


ONCE_HEAD = """<table cellspacing="0" border="0"><colgroup width="193"></colgroup><colgroup span="13" width="80"></colgroup>
<tr><td rowspan=2 height="40" align="center" valign=middle bgcolor="#FDEADA"><font face="Arial Unicode MS" color="#000000">Method</font></td>
<td colspan=4 align="center" valign=middle bgcolor="#DCE6F2"><font face="Arial Unicode MS" color="#000000">Vehicle</font></td>
<td colspan=4 align="center" valign=middle bgcolor="#F2DCDB"><font face="Arial Unicode MS" color="#000000">Pedestrian</font></td>
<td colspan=4 align="center" valign=middle bgcolor="#EBF1DE"><font face="Arial Unicode MS" color="#000000">Cyclist</font></td>
<td rowspan=2 align="center" valign=middle bgcolor="#E6E0EC"><font face="Arial Unicode MS" color="#000000">mAP</font></td></tr>
<tr><td align="center" valign=middle bgcolor="#DCE6F2"><font face="Arial Unicode MS" color="#000000">overall</font></td>
<td align="center" valign=middle bgcolor="#DCE6F2"><font face="Arial Unicode MS" color="#000000">0-30m</font></td></tr>"""

ONCE_GROUP = '<tr><td colspan=14 align="center" valign=middle><font face="Arial Unicode MS" color="#000000">%s</font></td></tr>'

ONCE_PAGE = (
    '<h3><b>Benchmarks</b></h3>\n<p>Results of detection models on the validation split.</p>\n' + ONCE_HEAD
    + once_row("PointRCNN", "52.09 74.45 40.89 16.81 4.28 6.17 2.40 0.91 29.84 46.03 20.94 5.46 28.74")
    + once_row("PV-RCNN", "77.77 89.39 72.55 58.64 23.50 25.61 22.84 17.27 59.37 71.66 52.58 36.17 53.55")
    + '</table>\n<div class="col-md-7 order-2 order-md-1 pt-5"></div>\n<p>Results of detection models on the testing split.</p>\n' + ONCE_HEAD
    + once_row("SECOND", "69.71 86.96 60.22 43.02 26.09 30.52 24.63 14.19 59.92 70.54 54.89 34.34 51.90")
    + once_row("CenterPoints", "66.35 83.65 56.74 41.57 51.80 62.80 45.41 24.53 65.57 73.02 62.85 44.77 61.24")
    + '</table>\n<div class="col-md-7 order-2 order-md-1 pt-5"></div>\n<p>Results of self-supervised learning methods on the testing split.</p>\n' + ONCE_HEAD
    + once_row("baseline (SECOND)", "69.71 86.96 60.22 43.02 26.09 30.52 24.63 14.19 59.92 70.54 54.89 34.34 51.9")
    + ONCE_GROUP % "Small"
    + once_row("BYOL", "67.57 84.61 58.26 41.59 17.22 19.45 16.71 10.43 53.36 64.95 47.47 27.66 46.05")
    + ONCE_GROUP % "Large"
    + once_row("DeepCluster", "71.85 86.96 62.91 48.54 30.54 37.08 27.55 13.86 60.42 70.60 55.47 36.29 54.27")
    + '</table>\n<div class="col-md-7 order-2 order-md-1 pt-5"></div>\n<p>Results of semi-supervised learning methods on the validation split.</p>\n' + ONCE_HEAD
    + once_row("baseline (SECOND)", "71.19 84.04 63.02 47.25 26.44 29.33 24.05 18.05 58.04 69.96 52.43 34.61 51.89")
    + ONCE_GROUP % "Medium"
    + once_row("Mean Teacher", "76.01 86.47 70.34 55.92 35.58 40.86 30.44 19.82 63.21 74.89 56.77 40.29 58.27")
    + '</table>\n<div class="col-md-7 order-2 order-md-1 pt-5"></div>\n<p>Results on unsupervised domain adaptation. </p>\n'
    + '<table cellspacing="0" border="0"><colgroup width="193"></colgroup><colgroup span="6" width="146"></colgroup>'
    + '<tr><td rowspan=2 align="center">Task</td><td colspan=2 align="center">Waymo-&gt;ONCE</td><td colspan=2>nuScenes-&gt;ONCE</td></tr>'
    + '<tr><td>Method</td><td>AP_BEV</td><td>AP_3D</td><td>AP_BEV</td><td>AP_3D</td></tr>'
    + '<tr><td>Source Only</td><td>65.55</td><td>32.88</td><td>46.85</td><td>23.74</td></tr></table>\n'
)


class OnceTests(unittest.TestCase):
    def setUp(self):
        self.rows = sb.parse_once(ONCE_PAGE)
        self.entries = sb.entries_once(self.rows, PAGE)
        self.by = {(e["split"], e["name"]): e for e in self.entries}

    def test_every_table_with_an_map_column_is_read_and_the_domain_adaptation_table_is_not(self):
        self.assertEqual(len(self.rows), 2 + 2 + 3 + 2)
        self.assertNotIn("Source Only", [r["method"] for r in self.rows])

    def test_a_row_carries_the_split_the_sentence_above_its_table_names(self):
        self.assertEqual(sorted({e["split"] for e in self.entries}), ["test", "val"])
        self.assertEqual({k for k in self.by if k[1] == "PointRCNN"}, {("val", "PointRCNN")})
        self.assertEqual({k for k in self.by if k[1] == "SECOND"}, {("test", "SECOND")})

    def test_the_map_is_the_last_column_on_the_fraction_scale_with_no_digit_added(self):
        self.assertEqual(self.by[("val", "PointRCNN")]["values"], {"map": 0.2874})
        self.assertEqual(repr(self.by[("test", "CenterPoints")]["values"]["map"]), "0.6124")
        self.assertEqual(self.by[("test", "SECOND")]["values"], {"map": 0.519})            # printed 51.90
        self.assertEqual(repr(sb.percent_to_fraction("60.05")), "0.6005")                 # 60.05 / 100 in floats would not print so
        self.assertEqual(sb.percent_to_fraction("0.91"), 0.0091)

    def test_a_method_listed_in_several_sizes_is_one_entry_per_row_with_the_setting_in_the_name(self):
        self.assertEqual(self.by[("test", "BYOL (self-supervised, Small)")]["values"], {"map": 0.4605})
        self.assertEqual(self.by[("test", "DeepCluster (self-supervised, Large)")]["values"], {"map": 0.5427})
        self.assertEqual(self.by[("val", "Mean Teacher (semi-supervised, Medium)")]["values"], {"map": 0.5827})

    def test_the_pages_baseline_rows_keep_baseline_in_the_name_and_say_which_table_they_are_from(self):
        names = sorted(e["name"] for e in self.entries if "baseline" in e["name"])
        self.assertEqual(names, ["baseline (SECOND, self-supervised table)", "baseline (SECOND, semi-supervised table)"])
        self.assertIn("Baseline row", self.by[("val", "baseline (SECOND, semi-supervised table)")]["notes"])

    def test_the_entry_has_exactly_the_agreed_keys(self):
        e = self.by[("val", "PointRCNN")]
        self.assertEqual(sorted(e), sorted(["name", "date", "split", "values", "paper_url", "code_url", "team", "source_url", "notes"]))
        self.assertEqual((e["date"], e["paper_url"], e["code_url"], e["team"], e["source_url"]), (None, None, None, None, PAGE))


# --- SegmentMeIfYouCan: real rows of /assets/leaderboard.json (only the fields that are read, plus one that must be ignored) ---

SMIYC = {
    "anomaly_track": [
        {"AnomalyTrack-test-PixBinaryClass-area_PRC": 0.5644142747, "AnomalyTrack-test-PixBinaryClass-tpr95_fpr": 0.6185654108,
         "AnomalyTrack-test-SegEval-AnomalyTrack-sIoU_gt": 0.3468139795, "AnomalyTrack-test-SegEval-AnomalyTrack-prec_pred": 0.1781202334,
         "AnomalyTrack-test-SegEval-AnomalyTrack-f1_25": 0.1810551559, "AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.0998712626,
         "method": "SynBoost", "requires_ood": True, "paper": "https://arxiv.org/abs/2103.05445", "code": "https://github.com/giandbt/synboost"},
        {"AnomalyTrack-test-PixBinaryClass-area_PRC": 0.7796442802, "AnomalyTrack-test-PixBinaryClass-tpr95_fpr": 0.0980984958,
         "AnomalyTrack-test-SegEval-AnomalyTrack-sIoU_gt": 0.5417447033, "AnomalyTrack-test-SegEval-AnomalyTrack-prec_pred": 0.2413366036,
         "AnomalyTrack-test-SegEval-AnomalyTrack-f1_25": 0.397260274, "AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.3108403896,
         "method": "DenseHybrid ", "requires_ood": True, "paper": "https://arxiv.org/pdf/2207.02606.pdf",
         "code": "https://github.com/matejgrcic/DenseHybrid"},
        {"AnomalyTrack-test-PixBinaryClass-area_PRC": 0.9446143543, "AnomalyTrack-test-PixBinaryClass-tpr95_fpr": 0.046034953,
         "AnomalyTrack-test-SegEval-AnomalyTrack-sIoU_gt": 0.6493350828, "AnomalyTrack-test-SegEval-AnomalyTrack-prec_pred": 0.475134636,
         "AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.5186692772,
         "method": "RbA", "requires_ood": True, "paper": "https://arxiv.org/abs/2211.14293"},
        {"AnomalyTrack-test-PixBinaryClass-area_PRC": 0.861283119, "AnomalyTrack-test-PixBinaryClass-tpr95_fpr": 0.1594367289,
         "AnomalyTrack-test-SegEval-AnomalyTrack-sIoU_gt": 0.5625931894, "AnomalyTrack-test-SegEval-AnomalyTrack-prec_pred": 0.4135231425,
         "AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.420364703,
         "method": "RbA", "requires_ood": False, "paper": "https://arxiv.org/abs/2211.14293"},
        {"AnomalyTrack-test-PixBinaryClass-area_PRC": 0.8732595607, "AnomalyTrack-test-PixBinaryClass-tpr95_fpr": 0.0782561758,
         "AnomalyTrack-test-SegEval-AnomalyTrack-sIoU_gt": 0.4806141219, "AnomalyTrack-test-SegEval-AnomalyTrack-prec_pred": 0.524087316,
         "AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.5608690823, "method": "OodDINO+RPL"},
        {"AnomalyTrack-test-PixBinaryClass-area_PRC": 0.6182240993, "AnomalyTrack-test-PixBinaryClass-tpr95_fpr": 0.3751576383,
         "AnomalyTrack-test-SegEval-AnomalyTrack-sIoU_gt": 0.3115092104, "AnomalyTrack-test-SegEval-AnomalyTrack-prec_pred": 0.2436555749,
         "AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.1372787641, "method": "ProtoSegNet", "paper": "", "requires_ood": True,
         "code": "https://github.com/alessioarcara/ml4cv_assignment"},
        {"AnomalyTrack-test-SegEval-AnomalyTrack-f1_mean": 0.1, "method": "No pixel score", "requires_ood": False},
    ],
}


class SmiycTests(unittest.TestCase):
    def setUp(self):
        self.entries = sb.entries_smiyc(SMIYC["anomaly_track"], PAGE)
        self.by = {e["name"]: e for e in self.entries}

    def test_the_five_page_columns_are_read_as_printed_in_the_file(self):
        self.assertEqual(self.by["SynBoost"]["values"], {"aupr": 0.5644142747, "fpr95": 0.6185654108, "siou_gt": 0.3468139795,
                                                         "ppv": 0.1781202334, "f1_mean": 0.0998712626})

    def test_f1_at_a_single_threshold_is_not_taken_for_the_mean(self):
        self.assertEqual(self.by["SynBoost"]["values"]["f1_mean"], 0.0998712626)

    def test_a_row_without_the_primary_metric_is_skipped(self):
        self.assertNotIn("No pixel score", self.by)
        self.assertEqual(len(self.entries), 6)

    def test_surrounding_spaces_of_a_name_go_and_an_empty_paper_link_is_none(self):
        self.assertIn("DenseHybrid", self.by)
        self.assertIsNone(self.by["ProtoSegNet"]["paper_url"])
        self.assertEqual(self.by["ProtoSegNet"]["code_url"], "https://github.com/alessioarcara/ml4cv_assignment")
        self.assertEqual(self.by["DenseHybrid"]["code_url"], "https://github.com/matejgrcic/DenseHybrid")
        self.assertIsNone(self.by["RbA (with OoD data)"]["code_url"])

    def test_a_method_listed_with_and_without_ood_data_gets_the_flag_in_its_name_only_then(self):
        self.assertEqual(self.by["RbA (with OoD data)"]["values"]["aupr"], 0.9446143543)
        self.assertEqual(self.by["RbA (no OoD data)"]["values"]["aupr"], 0.861283119)
        self.assertNotIn("RbA", self.by)
        self.assertNotIn("(", self.by["SynBoost"]["name"])

    def test_the_ood_flag_is_kept_for_the_external_data_filter(self):
        self.assertIs(self.by["SynBoost"]["external_data"], True)
        self.assertIs(self.by["RbA (no OoD data)"]["external_data"], False)
        self.assertIsNone(self.by["OodDINO+RPL"]["external_data"])                       # the file has no flag for this row
        self.assertEqual(self.by["OodDINO+RPL"]["notes"], "")

    def test_split_is_test_and_no_date_is_invented(self):
        self.assertEqual({(e["split"], e["date"]) for e in self.entries}, {("test", None)})


# --- IDD: the two tables, the footnote and the reference list of the real page ---------------------------------------------------

IDD_PAGE = """
<h5 class="subtitle" style="font-size: medium;">Results</h5>
<table id="pixel">
<thead><tr><th>Team/Uploader Name</th><th>Method Name</th><th>mIoU for L3 IDs at 1080p</th><th>mIoU for L2 IDs at 1080p</th><th>mIoU for L1 IDs at 1080p</th></tr></thead>
<tbody>
<tr><td>Baseline*</td><td>DRN-D-38 [3]</td><td>0.6656</td><td>-</td><td>-</td></tr>
<tr><td>Baseline*</td><td>ERFNet [2]</td><td>0.5541</td><td>-</td><td>-</td></tr>
<tr>
<td>Mapillary Research (AutoNUE Challenge)</td>
<td>Inplace ABN</td>
<td>0.7432</td>
<td>0.7789</td>
<td>0.8972</td>
</tr>
<tr><td>Anonymous</td><td>Anonymous</td><td>0.4784</td><td>0.5704</td><td>0.6707</td></tr>
<tr><td>Team A</td><td>No score yet</td><td>-</td><td>0.5</td><td>0.6</td></tr>
</tbody></table>
<p>* Baseline was run using the code released by the authors (ERFNet [2] here: <a href="https://github.com/Eromera/erfnet_pytorch">https://github.com/Eromera/erfnet_pytorch</a>) and (DRN [3] here: <a href="https://github.com/fyu/drn">https://github.com/fyu/drn</a>)</p>
<table id="instance">
<thead><tr><th>Team/Uploader Name</th><th>Method Name</th><th>AP</th><th>AP 50%</th></tr></thead>
<tbody>
<tr><td>TUTU (AutoNUE Challenge)</td><td>PANET</td><td>0.3918</td><td>0.6753</td></tr>
<tr><td>PolyMTL(LITIV)&amp;Genetec</td><td>CenterPoly</td><td>0.1443</td><td>0.3691</td></tr>
<tr><td>Anonymous</td><td>Anonymous</td><td>0.0</td><td>0.0</td></tr>
</tbody></table>
<h2 class="subtitle" style="font-size: larger; font-weight: bold;">References</h2>
<ol>
<li> The Cityscapes Dataset for Semantic Urban Scene Understanding.<br> Cordts et al.</li>
<li>
ERFNet: Efficient Residual Factorized ConvNet for Real-time Semantic Segmentation. <br>
Romera et al., Transactions on Intelligent Transportation Systems (T-ITS), December 2017.
<a class="links"
   href="http://www.robesafe.uah.es/personal/eduardo.romera/pdfs/Romera17tits.pdf">[pdf]</a>
</li>
<li>
Dilated Residual Networks. <br>
Yu et al., Computer Vision and Pattern Recognition (CVPR) 2017.
<a class="links" href="https://github.com/fyu/drn">[code]</a>
</li>
</ol>
"""


class IddTests(unittest.TestCase):
    def setUp(self):
        self.tables = sb.parse_idd(IDD_PAGE)
        self.foot, self.refs = sb.idd_references(IDD_PAGE)
        self.pixel = sb.entries_idd(self.tables["pixel"], "miou_l3", PAGE, self.foot, self.refs)
        self.instance = sb.entries_idd(self.tables["instance"], "ap", PAGE, self.foot, self.refs)
        self.by = {e["name"]: e for e in self.pixel + self.instance}

    def test_dashes_are_missing_values_and_a_row_without_the_primary_metric_is_skipped(self):
        self.assertEqual(self.by["DRN-D-38 (Baseline*)"]["values"], {"miou_l3": 0.6656})
        self.assertNotIn("No score yet", self.by)
        self.assertEqual(len(self.pixel), 4)

    def test_numbers_are_the_printed_fractions(self):
        self.assertEqual(self.by["Inplace ABN"]["values"], {"miou_l3": 0.7432, "miou_l2": 0.7789, "miou_l1": 0.8972})
        self.assertEqual(self.by["PANET"]["values"], {"ap": 0.3918, "ap50": 0.6753})
        self.assertEqual([e["values"] for e in self.instance if e["team"] == "Anonymous"], [{"ap": 0.0, "ap50": 0.0}])    # a zero is a value

    def test_baseline_rows_are_kept_and_say_so_in_the_name(self):
        e = self.by["ERFNet (Baseline*)"]
        self.assertIsNone(e["team"])
        self.assertIn("baseline", e["notes"])

    def test_a_baseline_gets_the_links_of_its_reference_and_the_footnote(self):
        e = self.by["ERFNet (Baseline*)"]
        self.assertEqual(e["code_url"], "https://github.com/Eromera/erfnet_pytorch")
        self.assertEqual(e["paper_url"], "http://www.robesafe.uah.es/personal/eduardo.romera/pdfs/Romera17tits.pdf")
        d = self.by["DRN-D-38 (Baseline*)"]
        self.assertEqual((d["paper_url"], d["code_url"]), (None, "https://github.com/fyu/drn"))
        self.assertEqual((self.by["Inplace ABN"]["paper_url"], self.by["Inplace ABN"]["code_url"]), (None, None))

    def test_the_team_column_is_kept_as_printed_with_html_entities_decoded(self):
        self.assertEqual(self.by["Inplace ABN"]["team"], "Mapillary Research (AutoNUE Challenge)")
        self.assertEqual(self.by["CenterPoly"]["team"], "PolyMTL(LITIV)&Genetec")

    def test_split_is_test_and_no_date_is_invented(self):
        self.assertEqual({(e["split"], e["date"]) for e in self.pixel + self.instance}, {("test", None)})


# --- View-of-Delft: the real table (user name replaced) -----------------------------------------------------------------------

VOD_PAGE = """
<table id="leaderboard-table" class="display nowrap">
    <thead>
        <tr>
            <th>User</th><th>Uploaded At</th><th>Research group</th><th>Sensors used</th><th>Radar version</th><th>Doppler used</th>
            <th>Other data used</th><th>Car_aos_all</th><th>Car_3d_all</th><th>Car_bev_all</th><th>Pedestrian_aos_all</th>
            <th>Pedestrian_3d_all</th><th>Pedestrian_bev_all</th><th>Cyclist_aos_all</th><th>Cyclist_3d_all</th><th>Cyclist_bev_all</th>
        </tr>
    </thead>
    <tbody>
    <tr>
        <td>user1</td><td>2026-09-09 10:27</td><td>iv</td><td>Radar</td><td>Five scans</td><td>No</td><td>No</td>
        <td>0.00</td><td>0.00</td><td>0.02</td><td>0.00</td><td>0.08</td><td>0.08</td><td>0.00</td><td>0.00</td><td>0.00</td>
    </tr>
    </tbody>
</table>
"""


class VodTests(unittest.TestCase):
    def test_the_table_is_read_without_scripts(self):
        rows = sb.parse_vod(VOD_PAGE)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["Uploaded At"], rows[0]["Radar version"], rows[0]["Pedestrian_3d_all"]), ("2026-09-09 10:27", "Five scans", "0.08"))

    def test_no_entry_is_written_while_the_page_prints_no_column_for_a_metric_of_the_board(self):
        self.assertEqual(sb.entries_vod(sb.parse_vod(VOD_PAGE), PAGE), [])

    def test_a_column_that_is_mapped_becomes_a_value_and_the_upload_time_a_date(self):
        out = sb.entries_vod(sb.parse_vod(VOD_PAGE), PAGE, {"Pedestrian_3d_all": "ped"})
        self.assertEqual([(e["values"], e["date"], e["team"]) for e in out], [({"ped": 0.08}, "2026-09-09", "iv")])


# --- robots.txt, the cache and the files ----------------------------------------------------------------------------------------

class CrawlDelayTests(unittest.TestCase):
    def test_the_group_that_names_us_wins_over_the_star_group(self):
        text = "User-agent: *\nCrawl-delay: 10\nDisallow: /x\n\nUser-agent: av-atlas-leaderboards\nCrawl-delay: 3\n"
        self.assertEqual(sb.crawl_delay(text), 3.0)

    def test_the_star_group_applies_otherwise_and_no_line_means_no_delay(self):
        self.assertEqual(sb.crawl_delay("User-agent: *\nCrawl-delay: 7\n"), 7.0)
        self.assertEqual(sb.crawl_delay("User-agent: *\nDisallow: /_includes/\n"), 0.0)
        self.assertEqual(sb.crawl_delay(""), 0.0)


def fill_cache(cache_dir):
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / sb.SOURCES["once_benchmark"]["cache"]).write_text(ONCE_PAGE, encoding="utf-8")
    (cache_dir / sb.SOURCES["smiyc"]["cache"]).write_text(json.dumps(SMIYC), encoding="utf-8")
    (cache_dir / sb.SOURCES["idd"]["cache"]).write_text(IDD_PAGE, encoding="utf-8")
    (cache_dir / sb.SOURCES["vod"]["cache"]).write_text(VOD_PAGE, encoding="utf-8")


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw, self.cache = Path(self.tmp.name) / "raw", Path(self.tmp.name) / "cache"

    def never(self, url):
        raise AssertionError("a request was made: " + url)

    def test_a_filled_cache_makes_no_request_and_one_file_per_board_is_written(self):
        fill_cache(self.cache)
        result = sb.fetch(raw_dir=self.raw, cache_dir=self.cache, getter=self.never, pause=0)
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["rows"], {
            "once-detection.once_benchmark.json": 9,
            "roadanomaly21-anomaly-segmentation.smiyc.json": 6,
            "roadobstacle21-obstacle-segmentation.smiyc.json": 0,
            "lostandfound-obstacle-segmentation.smiyc.json": 0,
            "idd-semantic-segmentation.idd.json": 4,
            "idd-instance-segmentation.idd.json": 3,
            "vod-3d-detection.vod.json": 0,
        })
        data = json.loads((self.raw / "once-detection.once_benchmark.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), 9)
        self.assertEqual(data[0]["values"], {"map": 0.2874})

    def test_nothing_in_the_written_files_credits_who_ran_the_page(self):
        fill_cache(self.cache)
        sb.fetch(raw_dir=self.raw, cache_dir=self.cache, getter=self.never, pause=0)
        for path in self.raw.glob("*.json"):
            self.assertNotRegex(path.read_text(encoding="utf-8").lower(), "organi[sz]er")

    def test_refresh_requests_robots_txt_once_per_host_and_then_each_page_once(self):
        asked = []

        def getter(url):
            asked.append(url)
            if url.endswith("/robots.txt"):
                return 404, b""
            name = next(s["cache"] for s in sb.SOURCES.values() if s["url"] == url)
            return 200, (self.tmp_cache / name).read_bytes()

        self.tmp_cache = Path(self.tmp.name) / "source"
        fill_cache(self.tmp_cache)
        result = sb.fetch(refresh=True, raw_dir=self.raw, cache_dir=self.cache, getter=getter, pause=0)
        self.assertEqual(result["problems"], [])
        pages = [u for u in asked if not u.endswith("/robots.txt")]
        self.assertEqual(sorted(pages), sorted(s["url"] for s in sb.SOURCES.values()))
        self.assertEqual(len([u for u in asked if u.endswith("/robots.txt")]), 4)
        self.assertTrue((self.cache / sb.SOURCES["smiyc"]["cache"]).exists())            # the raw response is cached as it came

    def test_a_page_that_robots_txt_disallows_is_not_requested(self):
        asked = []

        def getter(url):
            asked.append(url)
            if url.endswith("/robots.txt"):
                return 200, b"User-agent: *\nDisallow: /\n"
            return 200, b"<html></html>"

        result = sb.fetch(refresh=True, raw_dir=self.raw, cache_dir=self.cache, getter=getter, pause=0)
        self.assertTrue(all(u.endswith("/robots.txt") for u in asked))
        self.assertEqual(len(result["problems"]), 4)
        self.assertEqual(result["rows"], {})


if __name__ == "__main__":
    unittest.main()
