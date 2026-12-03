import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
try:
    import nuscenes_curves as nc  # noqa: E402
except ImportError:   # the CI test job has no third-party packages (PyMuPDF); these tests then skip
    nc = None

NEEDS_PYMUPDF = unittest.skipIf(nc is None, "needs PyMuPDF")


@NEEDS_PYMUPDF
class ResampleTests(unittest.TestCase):
    def test_even_line_is_resampled_at_even_steps(self):
        pts = [(0.0, 1.0), (10.0, 0.0)]
        out = nc.resample(pts, 0.0, 10.0, steps=3)
        self.assertEqual(out, [1.0, 0.5, 0.0])

    def test_precision_is_zero_beyond_the_highest_recall(self):
        pts = [(0.0, 1.0), (5.0, 1.0)]
        out = nc.resample(pts, 0.0, 10.0, steps=3)
        self.assertEqual(out, [1.0, 1.0, 0.0])

    def test_colours_map_to_match_distances_and_unknown_colours_are_ignored(self):
        self.assertEqual(nc.nearest_colour((0.12, 0.47, 0.71)), 0)
        self.assertEqual(nc.nearest_colour((0.84, 0.15, 0.16)), 3)
        self.assertIsNone(nc.nearest_colour((0.5, 0.5, 0.5)))


if __name__ == "__main__":
    unittest.main()
