"""A model call that meets a usage or rate limit waits and says so; no model is called, the subprocess and the sleep are replaced."""
import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import llm


def reply(payload):
    return mock.Mock(stdout=json.dumps(payload).encode("utf-8"))


class LimitWaitTests(unittest.TestCase):
    def setUp(self):
        # the subprocess is replaced, but ask() still looks for the command first, and a CI machine has none
        patch = mock.patch.object(llm, "_exe", return_value="claude")
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_wait_for_a_limit_is_printed_and_the_call_then_succeeds(self):
        limited = reply({"is_error": True, "result": "5-hour limit reached, resets 5:50pm"})
        fine = reply({"result": "ok", "usage": {"input_tokens": 3, "output_tokens": 1}, "total_cost_usd": 0.0})
        err = io.StringIO()
        with tempfile_usage_log(), mock.patch.object(llm.subprocess, "run", side_effect=[limited, fine]), \
                mock.patch.object(llm.time, "sleep") as sleep, redirect_stderr(err):
            text, usage = llm.ask("question", model="opus", tag="table:b:T1")
        self.assertEqual(text, "ok")
        sleep.assert_called_once_with(120)
        line = err.getvalue()
        self.assertIn("opus", line)
        self.assertIn("table:b:T1", line)
        self.assertIn("paused for 120 s", line)
        self.assertIn("5-hour limit", line)

    def test_a_call_that_never_gets_through_gives_up_after_the_waits_and_says_why(self):
        limited = reply({"is_error": True, "result": "rate limit"})
        err = io.StringIO()
        with mock.patch.object(llm.subprocess, "run", return_value=limited), mock.patch.object(llm.time, "sleep"), redirect_stderr(err):
            text, usage = llm.ask("question")
        self.assertIsNone(text)
        self.assertIn("rate limit", usage["error"])
        self.assertEqual(err.getvalue().count("paused for"), llm.MAX_WAITS)

    def test_an_ordinary_error_is_retried_without_a_limit_message(self):
        broken = reply({"is_error": True, "result": "bad input"})
        err = io.StringIO()
        with mock.patch.object(llm.subprocess, "run", return_value=broken), mock.patch.object(llm.time, "sleep"), redirect_stderr(err):
            text, usage = llm.ask("question")
        self.assertIsNone(text)
        self.assertEqual(err.getvalue(), "")


class tempfile_usage_log:
    """Keeps a successful call from writing to the real usage log."""
    def __enter__(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(llm, "USAGE_LOG", Path(self.dir.name) / "usage.jsonl")
        self.patch.start()

    def __exit__(self, *exc):
        self.patch.stop()
        self.dir.cleanup()


if __name__ == "__main__":
    unittest.main()
