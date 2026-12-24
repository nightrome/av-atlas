#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests for monthly_update.py: the step order and failure policy with every
script mocked out, the time budgets with a fake clock, the carry-forward
and commit/push of the bot branch against a local bare repo, the failure
issue with a fake gh, and deploy.py publishing from a fresh checkout (no
.deploy-cache) to a remote whose gh-pages already has content. No network.

Usage: python -m unittest discover -s av-atlas/scripts/tests
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deploy
import monthly_update as mu

# On the maintainer's Windows machine git now and then cannot start its helper (upload-pack, receive-pack) for a local
# remote and exits 128 with "Could not read from remote repository" (the same machine shows "fork: Resource temporarily
# unavailable" in Git Bash), which failed about one run in four. The command is fine; running it again works. Only that
# message is retried, so a git call that really fails still fails, after three tries.
TRANSIENT_GIT_ERROR = "Could not read from remote repository"
_real_run = subprocess.run


def run_git_again_if_it_could_not_start(cmd, *args, **kwargs):
    if not (isinstance(cmd, (list, tuple)) and cmd and cmd[0] == "git"):
        return _real_run(cmd, *args, **kwargs)
    check = kwargs.pop("check", False)
    for attempt in range(3):
        r = _real_run(cmd, *args, **kwargs)
        err = r.stderr if isinstance(r.stderr, str) else (r.stderr or b"").decode("utf-8", "replace")
        if r.returncode == 0 or TRANSIENT_GIT_ERROR not in err or attempt == 2:
            break
        time.sleep(1)
    if check and r.returncode:
        raise subprocess.CalledProcessError(r.returncode, cmd, r.stdout, r.stderr)
    return r


def setUpModule():
    global _patch
    _patch = mock.patch.object(subprocess, "run", run_git_again_if_it_could_not_start)
    _patch.start()


def tearDownModule():
    _patch.stop()


def git(*args, cwd):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        # CalledProcessError alone hides what git said, which made a rare failure impossible to read
        raise RuntimeError("git %s failed (exit %d): %s" % (" ".join(args), r.returncode, (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


def commit_all(repo, msg):
    git("add", "-A", cwd=repo)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", msg, cwd=repo)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class ScriptedOrchestrator(mu.Orchestrator):
    """Every script and git step replaced: `outcomes` maps a script name to
    (returncode, timed_out, minutes it takes)."""

    missing = ()

    def __init__(self, work_dir, outcomes=None, **kw):
        self.clock_ = FakeClock()
        super().__init__(work_dir, clock=self.clock_, **kw)
        self.outcomes = outcomes or {}
        self.calls = []
        self.envs = {}
        self.budgets = {}

    def run_cmd(self, argv, timeout_min, env):
        script = Path(argv[1]).name
        self.calls.append(script)
        self.envs[script] = env
        self.budgets[script] = timeout_min
        code, timed_out, minutes = self.outcomes.get(script, (0, False, 1))
        self.clock_.t += min(minutes, timeout_min) * 60
        return code, timed_out

    def script_exists(self, name):
        return name not in self.missing

    def git(self, *args, check=True):
        return "" if check else subprocess.CompletedProcess(args, 1, "", "")

    def ensure_env_file(self):
        pass

    def carry_forward(self):
        self.calls.append("carry_forward()")
        return "ok", ""

    def fetch_previous_stats(self):
        self.calls.append("fetch_previous_stats()")
        return "ok", ""

    def commit_data(self):
        self.calls.append("commit_data()")
        self.committed = ["data/venues/x.json"]
        return "ok", ""

    def open_pr(self):
        self.calls.append("open_pr()")
        return "ok", ""

    def merge_pr(self):
        self.calls.append("merge_pr()")
        return self.merge_result

    merge_result = ("ok", "")

    def mark_done(self):
        self.calls.append("mark_done()")
        return ("ok", "") if self.complete() else ("skipped", "incomplete")

    def file_counts(self, paths):
        return [(p, None, 1) for p in paths]


class StepOrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_run_order(self):
        orch = ScriptedOrchestrator(self.work)
        self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.calls, [
            "restore_corpus.py", "carry_forward()", "fetch_previous_stats()", "fetch_arxiv_monthly.py", "check_new_editions.py",
            "fetch_crossref.py", "fix_suspect_venues.py", "merge_corpus.py",
            "fetch_abstracts_semanticscholar.py", "apply_abstracts_semanticscholar.py",
            "fetch_abstracts_web.py", "fetch_abstracts_pmlr.py", "fetch_abstracts_crossref.py",
            "fetch_abstracts_web.py", "fetch_affiliations_openalex.py", "fetch_affiliations_openalex.py",
            "fetch_s2_references.py", "build_public_site.py", "commit_data()", "deploy.py",
            "check_site.py", "backup_corpus.py", "open_pr()", "merge_pr()", "mark_done()"])
        summary = (self.work / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| publish | ok |", summary)
        self.assertIn("data/venues/x.json", summary)

    def test_soft_failure_still_publishes_but_exits_1(self):
        orch = ScriptedOrchestrator(self.work, {"fetch_arxiv_monthly.py": (1, False, 1)})
        self.assertEqual(orch.run(), 1)
        self.assertIn("deploy.py", orch.calls)
        self.assertIn("open_pr()", orch.calls)
        self.assertEqual(orch.results["arxiv"][0], "failed")

    def test_failed_build_stops_before_publish_backup_and_pr(self):
        orch = ScriptedOrchestrator(self.work, {"build_public_site.py": (1, False, 5)})
        self.assertEqual(orch.run(), 1)
        for later in ("commit_data()", "deploy.py", "backup_corpus.py", "open_pr()"):
            self.assertNotIn(later, orch.calls)
        self.assertEqual(orch.results["publish"][0], "not run")

    def test_failed_restore_runs_nothing_else(self):
        orch = ScriptedOrchestrator(self.work, {"restore_corpus.py": (1, False, 1)})
        self.assertEqual(orch.run(), 1)
        self.assertEqual(orch.calls, ["restore_corpus.py"])

    def test_failed_premerge_skips_the_semantic_scholar_steps(self):
        orch = ScriptedOrchestrator(self.work, {"merge_corpus.py": (1, False, 1)})
        orch.run()
        for script in ("fetch_abstracts_semanticscholar.py", "apply_abstracts_semanticscholar.py",
                       "fetch_s2_references.py"):
            self.assertNotIn(script, orch.calls)
        self.assertEqual(orch.results["s2_refs"], ("skipped", 0, "needs premerge"))
        self.assertIn("build_public_site.py", orch.calls)

    def test_failed_publish_skips_backup_and_pr(self):
        orch = ScriptedOrchestrator(self.work, {"deploy.py": (1, False, 1)})
        self.assertEqual(orch.run(), 1)
        self.assertNotIn("backup_corpus.py", orch.calls)
        self.assertNotIn("open_pr()", orch.calls)

    def test_a_page_missing_on_the_live_site_fails_the_run_and_is_not_tagged_done(self):
        orch = ScriptedOrchestrator(self.work, {"check_site.py": (1, False, 1)})
        self.assertEqual(orch.run(), 1)
        self.assertEqual(orch.results["verify"][0], "failed")
        self.assertEqual(orch.results["mark_done"][0], "skipped")  # no tag, so the next slot publishes again
        self.assertIn("backup_corpus.py", orch.calls)  # the data is still saved

    def test_verify_looks_at_the_production_site(self):
        verify = next(s for s in mu.plan("w") if s.name == "verify")
        self.assertEqual(verify.cmds[0][:3], ("check_site.py", "--url", mu.PRODUCTION_SITE_URL))
        self.assertEqual(verify.needs, ("publish",))

    def test_s2_timeout_is_partial_not_a_failure(self):
        orch = ScriptedOrchestrator(self.work, {"fetch_s2_references.py": (-2, True, 999)})
        self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.results["s2_refs"][0], "partial")

    def test_s2_rate_limit_stop_is_partial_not_a_failure(self):
        orch = ScriptedOrchestrator(self.work, {"fetch_s2_references.py": (75, False, 5)})
        self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.results["s2_refs"][0], "partial")

    def test_arxiv_outage_waits_for_the_next_slot_but_fails_on_the_last(self):
        out = {"fetch_arxiv_monthly.py": (75, False, 5)}
        orch = ScriptedOrchestrator(self.work, out, retry_later=True)
        self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.results["arxiv"][0], "retry")
        self.assertEqual(orch.results["mark_done"][0], "skipped")  # no tag, so the next slot runs
        self.assertIn("publish", orch.results)
        last = ScriptedOrchestrator(self.work, out)
        self.assertEqual(last.run(), 1)

    def test_a_real_crash_fails_at_once(self):
        orch = ScriptedOrchestrator(self.work, {"fetch_arxiv_monthly.py": (1, False, 1)}, retry_later=True)
        self.assertEqual(orch.run(), 1)
        self.assertEqual(orch.results["arxiv"][0], "failed")
        orch = ScriptedOrchestrator(self.work, {"fetch_crossref.py": (1, False, 1)}, retry_later=True)
        self.assertEqual(orch.run(), 1)

    def test_clean_run_is_tagged_done(self):
        orch = ScriptedOrchestrator(self.work, {"fetch_s2_references.py": (75, False, 5)}, retry_later=True)
        self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.results["mark_done"][0], "ok")

    def test_other_timeouts_are_failures(self):
        orch = ScriptedOrchestrator(self.work, {"check_new_editions.py": (-2, True, 999)})
        self.assertEqual(orch.run(), 1)
        self.assertEqual(orch.results["editions"][0], "timed out")

    def test_publish_runs_without_github_token(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "x", "AV_ATLAS_BOT_TOKEN": "y"}):
            orch = ScriptedOrchestrator(self.work)
            orch.run()
        self.assertNotIn("GITHUB_TOKEN", orch.envs["deploy.py"])
        self.assertEqual(orch.envs["deploy.py"]["AV_ATLAS_BOT_TOKEN"], "y")
        self.assertEqual(orch.envs["backup_corpus.py"]["GITHUB_TOKEN"], "x")
        self.assertEqual(orch.envs["restore_corpus.py"]["GITHUB_TOKEN"], "x")

    def test_skip(self):
        orch = ScriptedOrchestrator(self.work, skip=["arxiv", "s2_refs"])
        self.assertEqual(orch.run(), 0)
        self.assertNotIn("fetch_arxiv_monthly.py", orch.calls)
        self.assertNotIn("fetch_s2_references.py", orch.calls)
        self.assertEqual(orch.results["arxiv"], ("skipped", 0, "--skip"))

    def test_missing_script_is_a_failure(self):
        orch = ScriptedOrchestrator(self.work)
        orch.missing = ("fetch_crossref.py",)
        self.assertEqual(orch.run(), 1)
        self.assertEqual(orch.results["crossref"][0], "failed")
        self.assertIn("not in this checkout", orch.results["crossref"][2])

    def test_dry_run_runs_nothing(self):
        orch = ScriptedOrchestrator(self.work, dry_run=True)
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("ran something")):
            self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.calls, [])
        self.assertTrue(all(r[0] == "dry run" for r in orch.results.values()))
        self.assertIn("Dry run", (self.work / "summary.md").read_text(encoding="utf-8"))


class BudgetTests(unittest.TestCase):
    def test_before_build_steps_leave_the_reserve(self):
        s2 = mu.Step("s2_refs", "soft", 180, before_build=True)
        self.assertEqual(mu.step_budget(s2, elapsed=0, deadline=320, reserve=100), 180)
        self.assertEqual(mu.step_budget(s2, elapsed=100, deadline=320, reserve=100), 120)
        self.assertEqual(mu.step_budget(s2, elapsed=219, deadline=320, reserve=100), 0)

    def test_build_uses_the_reserve(self):
        build = mu.Step("build", "hard", 150)
        self.assertEqual(mu.step_budget(build, elapsed=220, deadline=320, reserve=100), 100)

    def test_slow_sources_squeeze_the_s2_crawl_not_the_build(self):
        orch = ScriptedOrchestrator(tempfile.mkdtemp(), {
            "check_new_editions.py": (0, False, 120), "fetch_crossref.py": (0, False, 45),
            "fetch_s2_references.py": (-2, True, 999)})
        self.assertEqual(orch.run(), 0)
        # 1 + 1 + 120 + 45 + 1 + 1 + 1 + 1 + 6 (web abstracts, apply, affiliations, apply) = 177 minutes
        # used, 320 - 100 - 177 left
        self.assertAlmostEqual(orch.budgets["fetch_s2_references.py"], 43)
        self.assertGreaterEqual(orch.budgets["build_public_site.py"], 100)


class HelperTests(unittest.TestCase):
    def test_parse_porcelain(self):
        out = " M data/a.json\0?? data/venues/new.json\0R  data/b.json\0data/old.json\0 D data/c.json\0"
        self.assertEqual(mu.parse_porcelain(out), [
            (" M", "data/a.json"), ("??", "data/venues/new.json"), ("R ", "data/b.json"), (" D", "data/c.json")])

    def test_pr_candidates(self):
        entries = [(" M", "data/venues/tits_all.json"), ("??", "data/venues/iv2026.json"),
                   ("??", "data/arxiv_monthly_state.json"), (" D", "data/venues/cvpr2020.json"),
                   ("??", "data/corpus_backup_state.json"), ("??", "data/notes.txt"),
                   (" M", "scripts/aggregate.py"), ("??", "data/venues/huge.json")]
        paths, notes = mu.pr_candidates(entries, lambda p: 10 ** 9 if "huge" in p else 10)
        self.assertEqual(paths, ["data/arxiv_monthly_state.json", "data/venues/iv2026.json",
                                 "data/venues/tits_all.json"])
        self.assertEqual(len(notes), 2)

    def test_count_records(self):
        self.assertEqual(mu.count_records("[1, 2, 3]"), 3)
        self.assertEqual(mu.count_records('{"papers": [1]}'), 1)
        self.assertIsNone(mu.count_records('{"ids": {}}'))
        self.assertIsNone(mu.count_records("not json"))

    def test_redact(self):
        text = ("key abc123secret and ghp_" + "a" * 36 + " and github_pat_" + "b" * 40
                + " push https://x-access-token:tok@github.com/x")
        out = mu.redact(text, ["abc123secret"])
        self.assertNotIn("abc123secret", out)
        self.assertNotIn("ghp_a", out)
        self.assertNotIn("github_pat_b", out)
        self.assertNotIn("tok@", out)
        self.assertIn("https://***@github.com/x", out)

    def test_code_block_fence_outlasts_backticks(self):
        block = mu.code_block("a ```` b")
        self.assertTrue(block.startswith("`````\n"))

    def test_env_file_gets_the_key_once(self):
        with tempfile.TemporaryDirectory() as d:
            orch = mu.Orchestrator(d, base=d)
            (Path(d) / ".env").write_text("OTHER=1", encoding="utf-8")
            with mock.patch.dict(os.environ, {"SEMANTIC_SCHOLAR_API_KEY": "k1"}):
                orch.ensure_env_file()
                orch.ensure_env_file()
            self.assertEqual((Path(d) / ".env").read_text(encoding="utf-8"),
                             "OTHER=1\nSEMANTIC_SCHOLAR_API_KEY=k1\n")


class BotBranchTests(unittest.TestCase):
    """carry_forward, commit_data and open_pr against a real local remote."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.remote = root / "remote.git"
        subprocess.run(["git", "init", "--bare", "--quiet", "-b", "main", str(self.remote)], check=True)
        self.seed = root / "seed"
        git("clone", "--quiet", str(self.remote), str(self.seed), cwd=None)
        git("symbolic-ref", "HEAD", "refs/heads/main", cwd=self.seed)
        (self.seed / "data" / "venues").mkdir(parents=True)
        (self.seed / "data" / "venues" / "a.json").write_text("[1]", encoding="utf-8")
        (self.seed / "data" / "shared.json").write_text("{}", encoding="utf-8")
        (self.seed / ".gitignore").write_text("data/ignored.json\n", encoding="utf-8")
        commit_all(self.seed, "main 1")
        git("push", "--quiet", "origin", "main", cwd=self.seed)
        self.work = root / "work"

    def tearDown(self):
        self.tmp.cleanup()

    def make_bot_branch(self):
        """Last month's run: a new venue file and an edit to shared.json."""
        git("checkout", "--quiet", "-b", mu.BOT_BRANCH, cwd=self.seed)
        (self.seed / "data" / "venues" / "iv2026.json").write_text("[1, 2]", encoding="utf-8")
        (self.seed / "data" / "shared.json").write_text('{"bot": 1}', encoding="utf-8")
        commit_all(self.seed, "bot")
        git("push", "--quiet", "origin", mu.BOT_BRANCH, cwd=self.seed)
        git("checkout", "--quiet", "main", cwd=self.seed)

    def clone(self):
        repo = Path(self.tmp.name) / "runner"
        git("clone", "--quiet", "-b", "main", str(self.remote), str(repo), cwd=None)
        return repo

    def orch(self, repo):
        o = mu.Orchestrator(self.work, base=repo)
        o.start_sha = git("rev-parse", "HEAD", cwd=repo)
        return o

    def test_no_bot_branch(self):
        o = self.orch(self.clone())
        self.assertEqual(o.carry_forward(), ("ok", "no bot branch yet"))
        self.assertEqual(o.bot_remote_sha, "")

    def test_carry_takes_bot_files_main_lacks_and_keeps_mains_edits(self):
        self.make_bot_branch()
        # Since then main changed shared.json itself (e.g. the PR was squash-merged).
        (self.seed / "data" / "shared.json").write_text('{"main": 2}', encoding="utf-8")
        commit_all(self.seed, "main 2")
        git("push", "--quiet", "origin", "main", cwd=self.seed)

        repo = self.clone()
        o = self.orch(repo)
        status, note = o.carry_forward()
        self.assertEqual(status, "ok")
        self.assertEqual(o.carried, ["data/venues/iv2026.json"])
        self.assertIn("main's version kept", note)
        self.assertEqual((repo / "data" / "venues" / "iv2026.json").read_text(encoding="utf-8"), "[1, 2]")
        self.assertEqual((repo / "data" / "shared.json").read_text(encoding="utf-8"), '{"main": 2}')
        # Carried files are left unstaged, like anything a fetcher writes.
        self.assertEqual(git("diff", "--cached", "--name-only", cwd=repo), "")

    def test_commit_and_pr_rebuild_the_branch_as_main_plus_one_commit(self):
        self.make_bot_branch()
        repo = self.clone()
        o = self.orch(repo)
        o.carry_forward()
        (repo / "data" / "venues" / "a.json").write_text("[1, 2, 3]", encoding="utf-8")
        (repo / "data" / "arxiv_monthly_state.json").write_text("{}", encoding="utf-8")
        (repo / "data" / "ignored.json").write_text("{}", encoding="utf-8")
        (repo / "data" / "corpus_backup_state.json").write_text("{}", encoding="utf-8")
        o.results["build"] = ("ok", 1, "")

        self.assertEqual(o.commit_data(), ("ok", "3 file(s)"))
        self.assertEqual(o.committed, ["data/arxiv_monthly_state.json", "data/venues/a.json",
                                       "data/venues/iv2026.json"])
        gh_calls = []

        def fake_gh(*args):
            gh_calls.append(args)
            return "" if args[:2] == ("pr", "list") else "https://github.com/x/y/pull/7"

        o.gh = fake_gh
        self.assertEqual(o.open_pr(), ("ok", "opened https://github.com/x/y/pull/7"))

        main_sha = git("rev-parse", "main", cwd=self.remote)
        bot = mu.BOT_BRANCH
        self.assertEqual(git("rev-parse", f"{bot}~1", cwd=self.remote), main_sha)
        changed = git("diff", "--name-only", "main", bot, cwd=self.remote).split()
        self.assertEqual(changed, o.committed)
        self.assertEqual([a[:2] for a in gh_calls], [("pr", "list"), ("pr", "create")])
        body = (self.work / "pr_body.md").read_text(encoding="utf-8")
        self.assertIn("| data/venues/a.json | 1 | 3 |", body)
        self.assertIn("| data/venues/iv2026.json | new | 2 |", body)

    def test_existing_pr_is_edited(self):
        repo = self.clone()
        o = self.orch(repo)
        o.carry_forward()
        (repo / "data" / "venues" / "b.json").write_text("[]", encoding="utf-8")
        o.commit_data()
        calls = []
        o.gh = lambda *a: calls.append(a) or ("12" if a[:2] == ("pr", "list") else "")
        self.assertEqual(o.open_pr(), ("ok", "updated PR #12"))
        self.assertEqual(calls[1][:3], ("pr", "edit", "12"))

    def test_push_refuses_if_the_branch_moved_since_the_carry(self):
        self.make_bot_branch()
        repo = self.clone()
        o = self.orch(repo)
        o.carry_forward()
        # Someone pushes to the bot branch while the job runs.
        git("checkout", "--quiet", mu.BOT_BRANCH, cwd=self.seed)
        (self.seed / "data" / "late.json").write_text("{}", encoding="utf-8")
        commit_all(self.seed, "late")
        git("push", "--quiet", "origin", mu.BOT_BRANCH, cwd=self.seed)
        (repo / "data" / "venues" / "c.json").write_text("[]", encoding="utf-8")
        o.commit_data()
        o.gh = lambda *a: ""
        with self.assertRaises(RuntimeError):
            o.open_pr()

    def test_push_recreates_a_branch_deleted_after_its_pr_was_merged(self):
        self.make_bot_branch()
        repo = self.clone()
        o = self.orch(repo)
        o.carry_forward()
        git("push", "--quiet", "origin", "--delete", mu.BOT_BRANCH, cwd=self.seed)
        (repo / "data" / "venues" / "c.json").write_text("[]", encoding="utf-8")
        o.commit_data()
        o.gh = lambda *a: ""
        o.open_pr()
        self.assertTrue(git("ls-remote", "origin", f"refs/heads/{mu.BOT_BRANCH}", cwd=repo))

    def test_push_moves_the_commit_onto_a_main_that_moved_during_the_run(self):
        repo = self.clone()
        o = self.orch(repo)
        (repo / "data" / "venues" / "c.json").write_text("[]", encoding="utf-8")
        o.commit_data()
        # While the run was going, main changed a workflow file.
        (self.seed / ".github" / "workflows").mkdir(parents=True)
        (self.seed / ".github" / "workflows" / "w.yml").write_text("on: push\n", encoding="utf-8")
        commit_all(self.seed, "main 2")
        git("push", "--quiet", "origin", "main", cwd=self.seed)
        o.gh = lambda *a: ""
        o.open_pr()
        pushed = git("rev-parse", f"refs/heads/{mu.BOT_BRANCH}", cwd=self.remote)
        self.assertEqual(git("rev-parse", f"{pushed}~1", cwd=self.remote), git("rev-parse", "main", cwd=self.remote))
        self.assertEqual(git("show", f"{pushed}:data/venues/c.json", cwd=self.remote), "[]")

    def opened_pr(self, merge_answers):
        """An orchestrator with PR 7 open, whose merges get these answers in turn
        (an exception is raised). Returns it and the list of gh calls."""
        o = self.orch(self.clone())
        (o.base / "data" / "venues" / "c.json").write_text("[]", encoding="utf-8")
        o.commit_data()
        calls = []

        def fake_gh(*args):
            calls.append(args)
            if args[:2] == ("pr", "merge"):
                answer = merge_answers.pop(0) if len(merge_answers) > 1 else merge_answers[0]
                if isinstance(answer, Exception):
                    raise answer
                return answer
            return "" if args[:2] == ("pr", "list") else "https://github.com/x/y/pull/7"

        clock = FakeClock()
        o.clock, o.gh = clock, fake_gh
        o.sleep = lambda seconds: setattr(clock, "t", clock.t + seconds)
        o.open_pr()
        return o, calls

    def test_the_pr_is_merged_once_github_allows_it(self):
        pending = RuntimeError("Required status check \"test\" is expected")
        o, calls = self.opened_pr([pending, pending, ""])
        self.assertEqual(o.merge_pr(), ("ok", "merged PR #7"))
        merges = [c for c in calls if c[:2] == ("pr", "merge")]
        self.assertEqual(len(merges), 3)
        # Only the commit this run pushed, never whatever is on the branch by then.
        self.assertEqual(merges[0][-2:], ("--match-head-commit", git("rev-parse", "HEAD", cwd=o.base)))

    def test_a_pr_github_keeps_refusing_is_left_for_the_next_slot(self):
        o, _ = self.opened_pr([RuntimeError("Required status check \"test\" failed")])
        status, note = o.merge_pr()
        self.assertEqual(status, "retry")
        self.assertIn("PR #7", note)
        self.assertIn("test", note)

    def test_nothing_to_propose_means_nothing_to_merge(self):
        o = self.orch(self.clone())
        o.gh = lambda *a: self.fail(f"called gh {a}")
        o.open_pr()
        self.assertEqual(o.merge_pr(), ("ok", "nothing to merge"))

    def test_nothing_changed_means_no_commit_and_no_pr(self):
        repo = self.clone()
        o = self.orch(repo)
        self.assertEqual(o.commit_data(), ("ok", "no tracked data changes"))
        self.assertEqual(o.open_pr(), ("ok", "nothing to propose"))
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo), "main")


class ReportFailureTests(unittest.TestCase):
    def run_report(self, listed):
        calls = []

        def gh(*args):
            calls.append(args)
            if args[:2] == ("issue", "list"):
                return json.dumps(listed)
            return "https://github.com/x/y/issues/3"

        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "log.txt"
            log.write_text("\n".join(f"line {i}" for i in range(400)) + "\nsecret-value-123\n", encoding="utf-8")
            (Path(d) / "summary.md").write_text("| build | failed |", encoding="utf-8")
            with mock.patch.dict(os.environ, {"GH_TOKEN": "secret-value-123"}):
                result = mu.report_failure(log, d, gh, repo="x/y", run_url="https://run/1")
            body = (Path(d) / "issue_body.md").read_text(encoding="utf-8")
        return result, calls, body

    def test_creates_an_issue_with_the_log_tail(self):
        result, calls, body = self.run_report([{"number": 9, "title": "Monthly update failed (old)"}])
        self.assertEqual(result, "opened https://github.com/x/y/issues/3")
        self.assertEqual(calls[-1][:2], ("issue", "create"))
        self.assertIn("https://run/1", body)
        self.assertIn("| build | failed |", body)
        self.assertIn("line 399", body)
        self.assertNotIn("line 200", body)
        self.assertNotIn("secret-value-123", body)

    def test_comments_on_the_open_issue(self):
        result, calls, _ = self.run_report([{"number": 4, "title": mu.ISSUE_TITLE}])
        self.assertEqual(result, "commented on issue #4")
        self.assertEqual(calls[-1][:3], ("issue", "comment", "4"))


class IssueGh:
    """A gh that knows which issues are open and records what it is asked."""

    def __init__(self, listed=()):
        self.listed, self.calls = list(listed), []

    def __call__(self, *args):
        self.calls.append(args)
        return json.dumps(self.listed) if args[:2] == ("issue", "list") else ""

    def writes(self):
        return [c[:3] for c in self.calls if c[:2] != ("issue", "list")]


class CloseFailureIssueTests(unittest.TestCase):
    def close(self, orch_run, listed):
        with tempfile.TemporaryDirectory() as d:
            gh = IssueGh(listed)
            orch_run(Path(d))
            mu.close_failure_issue(d, gh, repo="x/y", run_url="https://run/2")
        return gh

    def test_a_run_that_finished_everything_closes_the_issue(self):
        gh = self.close(lambda d: ScriptedOrchestrator(d).run(), [{"number": 4, "title": mu.ISSUE_TITLE}])
        self.assertEqual(gh.writes(), [("issue", "close", "4")])
        self.assertIn("https://run/2", gh.calls[-1][-1])

    def test_it_stays_open_while_something_is_unfinished(self):
        waiting = {"fetch_arxiv_monthly.py": (75, False, 5)}
        for run in (lambda d: ScriptedOrchestrator(d, waiting, retry_later=True).run(),
                    lambda d: ScriptedOrchestrator(d, skip=["arxiv"]).run(),
                    lambda d: None):  # no result at all
            gh = self.close(run, [{"number": 4, "title": mu.ISSUE_TITLE}])
            self.assertEqual(gh.calls, [])

    def test_an_unmerged_pr_keeps_it_open(self):
        def run(d):
            orch = ScriptedOrchestrator(d, retry_later=True)
            orch.merge_result = ("retry", "not merged")
            self.assertEqual(orch.run(), 0)
            self.assertEqual(orch.results["mark_done"][0], "skipped")

        self.assertEqual(self.close(run, [{"number": 4, "title": mu.ISSUE_TITLE}]).calls, [])

    def test_other_issues_are_left_alone(self):
        gh = self.close(lambda d: ScriptedOrchestrator(d).run(), [{"number": 9, "title": "Monthly update failed (old)"}])
        self.assertEqual(gh.writes(), [])


class CheckTokenTests(unittest.TestCase):
    def check(self, expires, listed=()):
        headers = "HTTP/2.0 200 OK\r\n"
        if expires:
            headers += f"Github-Authentication-Token-Expiration: {expires} 20:14:08 UTC\r\n"
        gh = IssueGh(listed)
        message = mu.check_token(lambda *a: headers + "\r\n{}", gh, repo="x/y", today=date(2026, 12, 1))
        return message, gh

    def test_a_token_that_runs_out_soon_opens_one_issue(self):
        message, gh = self.check("2026-12-27")
        self.assertIn("2026-12-27 (26 days", message)
        self.assertEqual([c[:2] for c in gh.writes()], [("issue", "create")])
        _, again = self.check("2026-12-27", [{"number": 5, "title": mu.TOKEN_ISSUE_TITLE}])
        self.assertEqual(again.writes(), [])

    def test_a_renewed_token_closes_the_issue(self):
        _, gh = self.check("2027-12-01", [{"number": 5, "title": mu.TOKEN_ISSUE_TITLE}])
        self.assertEqual(gh.writes(), [("issue", "close", "5")])

    def test_a_token_without_an_expiry_date(self):
        message, gh = self.check(None)
        self.assertIn("no expiry", message)
        self.assertEqual(gh.calls, [])


class DeployFromFreshRunnerTests(unittest.TestCase):
    """What the monthly job does: no .deploy-cache yet, and production's
    gh-pages already holds last month's site."""

    def test_first_publish_replaces_the_live_tree(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            remote = root / "remote.git"
            subprocess.run(["git", "init", "--bare", "--quiet", str(remote)], check=True)
            old = root / "old"
            old.mkdir()
            git("init", "--quiet", cwd=old)
            (old / "index.html").write_text("old", encoding="utf-8")
            (old / "gone.html").write_text("stale", encoding="utf-8")
            commit_all(old, "old site")
            git("push", "--quiet", str(remote), "HEAD:refs/heads/gh-pages", cwd=old)

            public = root / "public"
            public.mkdir()
            (public / "index.html").write_text("new", encoding="utf-8")
            (public / "stats.json").write_text("{}", encoding="utf-8")
            repo = root / "repo"
            repo.mkdir()
            git("init", "--quiet", cwd=repo)
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "x", cwd=repo)
            cache = root / "cache"
            self.assertFalse(cache.exists())

            with mock.patch.object(deploy, "PUBLIC_DIR", public), \
                 mock.patch.object(deploy, "CACHE_DIR", cache), \
                 mock.patch.object(deploy, "BASE", repo), \
                 mock.patch.object(deploy, "verify_tree", return_value=[]):
                deploy.publish("production", str(remote), None, "production", "Publish AV Atlas")

            files = git("ls-tree", "--name-only", "gh-pages", cwd=remote).split()
            self.assertEqual(sorted(files), [deploy.BUILD_INFO_NAME, "index.html", "stats.json"])
            self.assertEqual(git("show", "gh-pages:index.html", cwd=remote), "new")
            self.assertEqual(git("rev-list", "--count", "gh-pages", cwd=remote), "1")

    def live_site_with_leaderboards(self, root):
        remote = root / "remote.git"
        subprocess.run(["git", "init", "--bare", "--quiet", str(remote)], check=True)
        old = root / "old"
        (old / "leaderboards" / "data").mkdir(parents=True)
        git("init", "--quiet", cwd=old)
        (old / "index.html").write_text("old", encoding="utf-8")
        (old / "leaderboards" / "index.html").write_text("boards", encoding="utf-8")
        (old / "leaderboards" / "data" / "index.json").write_text('{"boards": []}', encoding="utf-8")
        commit_all(old, "old site")
        git("push", "--quiet", str(remote), "HEAD:refs/heads/gh-pages", cwd=old)
        public = root / "public"
        public.mkdir()
        (public / "index.html").write_text("new", encoding="utf-8")
        (public / "stats.json").write_text("{}", encoding="utf-8")
        repo = root / "repo"
        repo.mkdir()
        git("init", "--quiet", cwd=repo)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "x", cwd=repo)
        return remote, public, repo

    def test_a_build_without_leaderboards_keeps_the_ones_that_are_live(self):
        # The monthly job's runner has no built leaderboard data: publishing its build used to delete /leaderboards/.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            remote, public, repo = self.live_site_with_leaderboards(root)
            with mock.patch.object(deploy, "PUBLIC_DIR", public), \
                 mock.patch.object(deploy, "CACHE_DIR", root / "cache"), \
                 mock.patch.object(deploy, "BASE", repo), \
                 mock.patch.object(deploy, "verify_tree", return_value=[]):
                deploy.publish("production", str(remote), None, "production", "Publish AV Atlas")

            files = git("ls-tree", "-r", "--name-only", "gh-pages", cwd=remote).split()
            self.assertIn("leaderboards/index.html", files)
            self.assertIn("leaderboards/data/index.json", files)
            self.assertEqual(git("show", "gh-pages:leaderboards/index.html", cwd=remote), "boards")
            self.assertEqual(git("show", "gh-pages:index.html", cwd=remote), "new")  # the rest is the new build

    def test_a_build_with_leaderboards_replaces_the_live_ones(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            remote, public, repo = self.live_site_with_leaderboards(root)
            (public / "leaderboards").mkdir()
            (public / "leaderboards" / "index.html").write_text("new boards", encoding="utf-8")
            with mock.patch.object(deploy, "PUBLIC_DIR", public), \
                 mock.patch.object(deploy, "CACHE_DIR", root / "cache"), \
                 mock.patch.object(deploy, "BASE", repo), \
                 mock.patch.object(deploy, "verify_tree", return_value=[]):
                deploy.publish("production", str(remote), None, "production", "Publish AV Atlas")

            files = git("ls-tree", "-r", "--name-only", "gh-pages", cwd=remote).split()
            self.assertEqual(git("show", "gh-pages:leaderboards/index.html", cwd=remote), "new boards")
            self.assertNotIn("leaderboards/data/index.json", files)

    def test_a_tree_with_a_page_missing_is_not_pushed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            remote, public, repo = self.live_site_with_leaderboards(root)
            before = git("rev-parse", "gh-pages", cwd=remote)
            with mock.patch.object(deploy, "PUBLIC_DIR", public), \
                 mock.patch.object(deploy, "CACHE_DIR", root / "cache"), \
                 mock.patch.object(deploy, "BASE", repo), \
                 mock.patch.object(deploy, "verify_tree", return_value=["page missing: about.html"]), \
                 self.assertRaises(SystemExit) as ctx:
                deploy.publish("production", str(remote), None, "production", "Publish AV Atlas")

            self.assertIn("NOT PUBLISHED", str(ctx.exception))
            self.assertIn("about.html", str(ctx.exception))
            self.assertEqual(git("rev-parse", "gh-pages", cwd=remote), before)


class FetchOnlyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fetch_only_skips_everything_from_the_build_on(self):
        self.assertEqual(mu.FETCH_ONLY_SKIPS, ["build", "commit", "publish", "verify", "backup", "pr", "merge", "mark_done"])
        orch = ScriptedOrchestrator(self.work, skip=mu.FETCH_ONLY_SKIPS)
        self.assertEqual(orch.run(), 0)
        self.assertEqual(orch.calls[-1], "fetch_s2_references.py")
        for later in ("build_public_site.py", "commit_data()", "deploy.py", "backup_corpus.py", "open_pr()"):
            self.assertNotIn(later, orch.calls)

    def test_main_passes_the_skips(self):
        with mock.patch.object(mu, "Orchestrator") as orch_cls, \
                mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}), \
                mock.patch("builtins.print"):
            orch_cls.return_value.run.return_value = 0
            orch_cls.return_value.write_summary.return_value = ""
            self.assertEqual(mu.main(["--fetch-only", "--skip", "arxiv", "--work-dir", str(self.work)]), 0)
        self.assertEqual(orch_cls.call_args.kwargs["skip"], ["arxiv", *mu.FETCH_ONLY_SKIPS])

    def test_env_file_key_is_written_without_quotes(self):
        orch = mu.Orchestrator(self.work, base=self.work)
        with mock.patch.dict(os.environ, {"SEMANTIC_SCHOLAR_API_KEY": ' "k1" \n'}):
            orch.ensure_env_file()
        self.assertEqual((self.work / ".env").read_text(encoding="utf-8"), "SEMANTIC_SCHOLAR_API_KEY=k1\n")


if __name__ == "__main__":
    unittest.main()
