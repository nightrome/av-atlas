import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts"))
import fetch  # noqa: E402


class FetchPwcTests(unittest.TestCase):
    def run_fetch(self, spec, answers):
        calls = []

        def fake_get(url, tries=4):
            calls.append(url)
            return json.dumps(answers.get(url.split("dataset_id=")[1].split("&")[0], {"results": []})).encode("utf-8")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(fetch, "get", fake_get), mock.patch.object(fetch, "RAW", Path(d)), \
                mock.patch.object(fetch, "PAUSE", 0):
            fetch.fetch_pwc({"id": "toy"}, spec)
            return json.loads((Path(d) / "toy.pwc.json").read_text(encoding="utf-8")), calls

    def test_a_single_dataset_is_read_as_before(self):
        out, calls = self.run_fetch({"dataset_id": "1", "task_id": "9"}, {"1": {"results": [{"model_name": "A"}]}})
        self.assertEqual(out["dataset_id"], "1")
        self.assertEqual([r["model_name"] for r in out["results"]], ["A"])
        self.assertEqual(len(calls), 1)

    def test_several_datasets_that_are_splits_of_one_board_tag_their_rows_with_the_split(self):
        spec = {"task_id": "9", "datasets": [{"dataset_id": "1", "default_split": "val"}, {"dataset_id": "2", "default_split": "test"}]}
        out, calls = self.run_fetch(spec, {"1": {"results": [{"model_name": "A"}]}, "2": {"results": [{"model_name": "B"}, {"model_name": "C"}]}})
        self.assertEqual([(r["model_name"], r["_split"], r["_dataset_id"]) for r in out["results"]], [("A", "val", "1"), ("B", "test", "2"), ("C", "test", "2")])
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
