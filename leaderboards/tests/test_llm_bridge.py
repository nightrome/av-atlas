import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
try:
    import llm
    import llm_bridge as lb
    import read_tables as rt
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    llm = lb = rt = None


@unittest.skipIf(rt is None, "beautifulsoup4 is not installed")
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old = (rt.CACHE, lb.CACHE, os.environ.get("LLM_EXPORT"), os.environ.get("LLM_OFFLINE"))
        rt.CACHE = lb.CACHE = self.root / "cache"
        os.environ.pop("LLM_OFFLINE", None)
        os.environ["LLM_EXPORT"] = str(self.root / "export")

    def tearDown(self):
        rt.CACHE, lb.CACHE = self.old[0], self.old[1]
        for name, value in (("LLM_EXPORT", self.old[2]), ("LLM_OFFLINE", self.old[3])):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.tmp.cleanup()

    def test_a_step_run_for_export_collects_its_prompts_and_calls_no_model(self):
        self.assertEqual(rt.model_call("Return {}", "sonnet", "t:1"), (None, {}, False))
        rt.model_call("Return {}", "sonnet", "t:1")                          # the same prompt is collected once
        rt.model_call("Return {}", "opus", "t:1")                            # another model is another call
        rows = lb.pending(self.root / "export")
        self.assertEqual(sorted(r["model"] for r in rows), ["opus", "sonnet"])
        self.assertEqual(rows[0]["prompt"], "Return {}")

    def test_answers_unpacked_into_the_cache_are_found_by_the_next_run_and_cost_nothing(self):
        folder = self.root / "export"
        rt.model_call("Return {}", "sonnet", "t:1")
        lb.pack(folder, 12)
        batch = json.loads(next(folder.glob("batch_*_sonnet.json")).read_text(encoding="utf-8"))
        self.assertEqual(len(batch), 1)
        (folder / "answers_001_sonnet.json").write_text(json.dumps({batch[0]["key"]: {"split": "val"}, "unknown-key": {"x": 1},
                                                                     "bad": "not an object"}), encoding="utf-8")
        lb.unpack(folder)
        self.assertEqual(lb.pending(folder), [])
        os.environ.pop("LLM_EXPORT")
        os.environ["LLM_OFFLINE"] = "1"                                      # a call that is not cached would raise now
        answer, usage, cached = rt.model_call("Return {}", "sonnet", "t:1")
        self.assertEqual((answer, cached, usage["cost"]), ({"split": "val"}, True, 0.0))

    def test_offline_mode_refuses_a_call_that_is_not_cached(self):
        os.environ.pop("LLM_EXPORT")
        os.environ["LLM_OFFLINE"] = "1"
        with self.assertRaises(RuntimeError):
            rt.model_call("never answered", "haiku", "t:2")


if __name__ == "__main__":
    unittest.main()
