# -*- coding: utf-8 -*-
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch_abstracts_openalex as fo
import fetch_affiliations_openalex as fa
from fetch_abstracts_web import Unavailable


def listing(pages, per_page=2):
    """A fake get(): answers page=N or cursor=C from `pages`, and records the paths asked for."""
    asked = []

    def get(path):
        asked.append(path)
        if "&page=" in path:
            n = int(path.rsplit("&page=", 1)[1])
            results = pages[n - 1] if n <= len(pages) else []
            return {"results": results}
        if "&cursor=%2A" in path:
            n = 0
        else:
            n = int(path.rsplit("&cursor=", 1)[1].replace("c", ""))
        results = pages[n] if n < len(pages) else []
        return {"results": results, "meta": {"next_cursor": f"c{n + 1}" if results else None}}

    return get, asked


class WorkPagesTests(unittest.TestCase):
    def test_without_a_key_it_pages_by_number_and_never_asks_for_a_cursor(self):
        get, asked = listing([[1, 2], [3, 4], [5]])
        with mock.patch.object(fo, "api_key", return_value=None):
            got = list(fo.work_pages("f", "title", per_page=2, get=get))
        self.assertEqual(got, [[1, 2], [3, 4], [5]])
        self.assertEqual(len(asked), 3)  # the short last page ends it
        self.assertTrue(all("cursor" not in p for p in asked))

    def test_without_a_key_an_empty_listing_gives_no_pages(self):
        get, asked = listing([])
        with mock.patch.object(fo, "api_key", return_value=None):
            self.assertEqual(list(fo.work_pages("f", "title", per_page=2, get=get)), [])
        self.assertEqual(len(asked), 1)

    def test_without_a_key_it_stops_at_the_first_10000_works(self):
        full = [[0, 0]] * 80
        get, asked = listing(full)
        with mock.patch.object(fo, "api_key", return_value=None), contextlib.redirect_stdout(io.StringIO()) as out:
            got = list(fo.work_pages("f", "title", per_page=2, get=get))
        self.assertEqual(len(got), fo.MAX_PLAIN_PAGES)
        self.assertEqual(len(asked), fo.MAX_PLAIN_PAGES)
        self.assertIn("without an API key", out.getvalue())

    def test_with_a_key_it_follows_the_cursor(self):
        get, asked = listing([[1, 2], [3, 4]])
        with mock.patch.object(fo, "api_key", return_value="k"):
            got = list(fo.work_pages("f", "title", per_page=2, get=get))
        self.assertEqual(got, [[1, 2], [3, 4]])
        self.assertTrue(all("page=" not in p.replace("per-page=", "") for p in asked))
        self.assertIn("cursor=c1", asked[1])


class RefusedTests(unittest.TestCase):
    def fetch_that_says(self, message):
        def fetch(url):
            raise Unavailable(message, 0)
        return fetch

    def test_a_401_stops_the_call_without_waiting(self):
        slept = []
        with mock.patch.object(fo, "api_key", return_value=None), \
                self.assertRaises(fo.Refused) as ctx:
            fo.get_json("/works?filter=x", sleep=slept.append, fetch=self.fetch_that_says("HTTP 401"))
        self.assertEqual([s for s in slept if s > 1], [])
        self.assertIn("OPENALEX_API_KEY", str(ctx.exception))

    def test_a_403_for_a_key_that_is_not_activated_stops_too(self):
        with mock.patch.object(fo, "api_key", return_value="k"), self.assertRaises(fo.Refused) as ctx:
            fo.get_json("/works?filter=x", sleep=lambda s: None, fetch=self.fetch_that_says("HTTP 403"))
        self.assertIn("API key was refused", str(ctx.exception))

    def test_a_rate_limit_is_still_waited_out(self):
        answers = [Unavailable("HTTP 429", 120), None]
        slept = []

        def fetch(url):
            a = answers.pop(0)
            if a:
                raise a
            return b'{"results": []}'

        with mock.patch.object(fo, "api_key", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fo.get_json("/works?filter=x", sleep=slept.append, fetch=fetch), {"results": []})
        self.assertIn(120, slept)


class AffiliationRunTests(unittest.TestCase):
    def test_a_refused_request_saves_the_state_and_exits_with_the_retry_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file, papers_file = Path(tmp) / "aff.json", Path(tmp) / "papers.json"
            papers_file.write_text("[]", encoding="utf-8")
            with mock.patch.object(fa, "OUT_FILE", out_file), mock.patch.object(fa, "PAPERS_FILE", papers_file), \
                    mock.patch.object(fa, "pass_venues", side_effect=fo.Refused("no key")), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                code = fa.main([])
            self.assertEqual(code, fo.EXIT_REFUSED)
            self.assertIn("details", json.loads(out_file.read_text(encoding="utf-8")))
            self.assertIn("Stopping: no key", out.getvalue())


if __name__ == "__main__":
    unittest.main()
