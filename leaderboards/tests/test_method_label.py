"""The method name of a table row: a heading that spans several rows, a class, a threshold or a split must not become the name.
Grids are written by hand ("~" in front of a cell marks a copy carried down by a row span, as html_tables flags them)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

try:
    import decide as dc
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    dc = None


def grid(*rows):
    return [[{"t": t.lstrip("~"), "b": False, "g": False, "x": t.startswith("~")} for t in row] for row in rows]


@unittest.skipIf(dc is None, "beautifulsoup4 is not installed")
class MethodLabelTests(unittest.TestCase):
    def test_the_column_a_header_names_as_the_method_holds_the_name(self):
        g = grid(["Type", "Planner", "NR-CLS"],
                 ["Rule-based", "PLUTO", "92.9"],
                 ["~Rule-based", "Diffusion Planner", "94.3"],
                 ["Learning-based", "UrbanDriver", "68.6"])
        rec = {"hrows": [0], "headers": ["Type", "Planner", "NR-CLS"]}
        col = dc.label_column(rec, g)
        self.assertEqual(col, 1)
        self.assertEqual([dc.method_label(g, i, col) for i in (1, 2, 3)], ["PLUTO", "Diffusion Planner", "UrbanDriver"])

    def test_a_heading_that_spans_rows_is_skipped_without_a_method_header(self):
        g = grid(["", "", "Val"], ["Vehicle", "MTR", "0.76"], ["~Vehicle", "EDA", "0.68"], ["~Vehicle", "Ours", "0.69"], ["Pedestrian", "MTR", "0.35"], ["~Pedestrian", "EDA", "0.34"])
        self.assertIsNone(dc.label_column({"hrows": [0], "headers": ["", "", "Val"]}, g))
        self.assertEqual([dc.method_label(g, i) for i in (1, 2, 3, 4)], ["MTR", "EDA", "Ours", "MTR"])

    def test_a_row_with_no_name_of_its_own_names_no_method(self):
        g = grid(["Category", "Matching criteria", "AMOTA"], ["Pedestrian", "IoUthres = 0.25", "31.0"], ["", "IoUthres = 0.5", "27.3"], ["Cyclist", "IoUthres = 0.25", "44.3"], ["", "IoUthres = 0.5", "42.4"])
        self.assertEqual([dc.method_label(g, i) for i in (1, 2, 3)], [None, None, None])

    def test_a_heading_that_is_the_only_text_of_its_row_still_names_it(self):
        g = grid(["Backbone", "Params", "With KD", "Score"], ["InterFuser", "52.9M", "-", "53.4"], ["~InterFuser", "26.3M", "✗", "36.6"], ["~InterFuser", "26.3M", "✓", "55.9"])
        self.assertEqual([dc.method_label(g, i) for i in (1, 2, 3)], ["InterFuser"] * 3)

    def test_a_threshold_or_setting_is_never_a_name(self):
        for text in ("1.5 m", "0.5", "IoU = 0.25", "IoUthres = 0.25", "Pedestrian@IoU 0.5", "Car@IoU 0.7", "3 s", "60 × 30 m", "100×50​m"):
            self.assertFalse(dc.names_a_method(text), text)
        for text in ("✓", "-", "", "  "):
            self.assertFalse(dc.names_a_method(text), repr(text))
        for text in ("ResNet-50", "PointPillars", "YOLOv5", "3DSSD", "Ours (ResNet-18)", "BEVFusion-C", "Val14", "CLLD (α=1)", "Ours, λ=0.3", "RTNH+", "Det3D @ 0.7 (ours)"):
            self.assertTrue(dc.names_a_method(text), text)

    def test_an_ordinary_table_keeps_its_first_text_cell(self):
        g = grid(["Method", "mAP"], ["PointPillars", "0.40"], ["Ours", "0.45"])
        self.assertEqual(dc.label_column({"hrows": [0], "headers": ["Method", "mAP"]}, g), 0)
        self.assertEqual([dc.method_label(g, i, 0) for i in (1, 2)], ["PointPillars", "Ours"])
        self.assertEqual([dc.method_label(g, i) for i in (1, 2)], ["PointPillars", "Ours"])

    def test_the_header_row_nearest_the_data_and_the_fuller_column_decide(self):
        g = grid(["Planners", "Planners", "OLS"], ["Type", "Method", "NR-CLS"], ["", "PDM-Open", "52.8"], ["", "PlanTF (Ours)", "86.5"], ["Learning", "GameFormer", "79.9"])
        rec = {"hrows": [0, 1], "headers": ["Planners | Type", "Planners | Method", "OLS"]}
        self.assertEqual(dc.label_column(rec, g), 1)
        g = grid(["Model", "Method", "AP"], ["QAT", "8/8", "65.5"], ["", "LiDAR-PTQ", "65.6"], ["", "Full", "67.6"], ["QAT", "4/8", "60.1"])
        self.assertEqual(dc.label_column({"hrows": [0], "headers": ["Model", "Method", "AP"]}, g), 1)

    def test_a_rank_column_is_passed_over(self):
        g = grid(["#", "Model", "Score"], ["1", "A-Net", "90.1"], ["2", "B-Net", "88.7"])
        col = dc.label_column({"hrows": [0], "headers": ["#", "Model", "Score"]}, g)
        self.assertEqual(col, 1)
        self.assertEqual(dc.method_label(g, 1), "A-Net")

    def test_a_column_of_numbers_is_not_taken_for_the_method_column(self):
        g = grid(["Method", "Model size (M)", "AP"], ["12.5", "30", "0.4"], ["13.1", "31", "0.5"], ["14.0", "32", "0.6"])
        self.assertIsNone(dc.label_column({"hrows": [0], "headers": ["Params", "Model size (M)", "AP"]}, g))

    def test_a_method_that_spans_rows_keeps_its_name_when_its_column_is_headed_as_the_method(self):
        g = grid(["Method", "Setting", "AP"], ["DetNet", "single", "0.40"], ["~DetNet", "ensemble", "0.44"])
        col = dc.label_column({"hrows": [0], "headers": ["Method", "Setting", "AP"]}, g)
        self.assertEqual([dc.method_label(g, i, col) for i in (1, 2)], ["DetNet", "DetNet"])


if __name__ == "__main__":
    unittest.main()
