from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _helpers as h
import check_sync as cs

WRITE_GIT = cs.ALLOWED_GIT_SUBCOMMANDS | {"init", "add", "commit", "mv"}
IDENT = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")


class RepoCase(unittest.TestCase):
    """Builds a throwaway git repository. Tests extend the read-only allow-list themselves."""

    def setUp(self):
        patcher = mock.patch.object(cs, "ALLOWED_GIT_SUBCOMMANDS", WRITE_GIT)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._cwd = os.getcwd()
        self.addCleanup(os.chdir, self._cwd)
        cs.git(self.root, "init", "-q")
        self.write("src/a.rs", "fn a() {}\n")
        self.write("src/b.rs", "fn b() {}\n")
        self.write("verification/lean/P.lean", "theorem t : True := trivial\n")
        self.entry = {
            "id": "buf", "property": "no overflow", "tool": "Lean 4.37.1",
            "artifact": "verification/lean/P.lean", "covers": ["src"], "synced_commit": "UNSYNCED",
        }
        self.save([self.entry])
        self.commit("initial")
        os.chdir(self.root)

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def save(self, entries: list[dict]) -> None:
        self.write("verification/coverage.json", json.dumps({"entries": entries}, indent=2))

    def commit(self, msg: str) -> None:
        cs.git(self.root, "add", "-A")
        r = cs.git(self.root, *IDENT, "commit", "-q", "-m", msg)
        self.assertEqual(0, r.returncode, r.stderr)

    def run_sync(self, *argv: str):
        return h.run_main(cs.main, list(argv))

    def entry_now(self) -> dict:
        return json.loads((self.root / "verification" / "coverage.json").read_text(encoding="utf-8"))["entries"][0]

    def synced(self) -> None:
        code, out, err = self.run_sync("--mark-synced", "buf")
        self.assertEqual(0, code, out + err)
        self.commit("sync")


class Lifecycle(RepoCase):
    def test_unsynced_then_synced_then_stale(self):
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("never synced", out)

        self.synced()
        code, out, _ = self.run_sync()
        self.assertEqual(0, code, out)
        self.assertIn("ok      buf", out)

        self.write("src/a.rs", "fn a() { /* changed */ }\n")
        self.commit("change code")
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("STALE   buf", out)
        self.assertIn("src/a.rs", out)

        code, _, _ = self.run_sync("--warn-only")
        self.assertEqual(0, code)

    def test_uncommitted_change_is_stale(self):
        self.synced()
        self.write("src/a.rs", "fn a() { /* dirty */ }\n")
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("src/a.rs", out)

    def test_untracked_new_file_under_covers_is_stale(self):
        self.synced()
        self.write("src/new.rs", "fn n() {}\n")
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("src/new.rs", out)

    def test_artifact_change_is_review_by_default_and_failure_when_strict(self):
        self.synced()
        self.write("verification/lean/P.lean", "theorem t : True := by trivial\n")
        self.commit("edit proof")
        code, out, _ = self.run_sync()
        self.assertEqual(0, code, out)
        self.assertIn("REVIEW", out)
        code, out, _ = self.run_sync("--strict-artifacts")
        self.assertEqual(1, code)
        self.assertIn("STALE", out)


class EdgeCases(RepoCase):
    def test_works_from_a_subdirectory(self):
        self.synced()
        os.chdir(self.root / "src")
        code, out, err = self.run_sync()
        self.assertEqual(0, code, out + err)
        self.assertNotIn("no longer exist", out)

    def test_rename_inside_covered_dir_reports_both_names(self):
        self.synced()
        r = cs.git(self.root, "mv", "src/a.rs", "src/renamed.rs")
        self.assertEqual(0, r.returncode, r.stderr)
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("src/a.rs", out)
        self.assertIn("src/renamed.rs", out)
        self.assertNotIn("->", out)

    def test_covered_file_moved_away_is_a_problem(self):
        self.entry["covers"] = ["src/a.rs"]
        self.save([self.entry])
        self.commit("narrow covers")
        self.synced()
        cs.git(self.root, "mv", "src/a.rs", "elsewhere.rs")
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("no longer exist", out)

    def test_missing_artifact_is_a_problem(self):
        self.synced()
        (self.root / "verification/lean/P.lean").unlink()
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("proof artifact does not exist", out)

    def test_unknown_but_valid_looking_commit_is_a_problem(self):
        self.entry["synced_commit"] = "deadbeefdeadbeef"
        self.save([self.entry])
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("not found", out)

    def test_backslash_paths_are_normalised(self):
        self.entry["covers"] = ["src\\a.rs"]
        self.save([self.entry])
        code, out, _ = self.run_sync()
        self.assertNotIn("PROBLEM", out)
        self.assertEqual(1, code)  # still UNSYNCED, but the path was accepted
        self.assertIn("never synced", out)

    def test_outside_a_repository_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as plain:
            os.chdir(plain)
            try:
                code, _, err = self.run_sync()
            finally:
                os.chdir(self.root)  # Windows cannot delete the current directory
        self.assertEqual(2, code)
        self.assertIn("not inside a git repository", err)


class HostileInput(RepoCase):
    def test_commit_that_looks_like_a_git_option_is_rejected_and_nothing_is_written(self):
        self.entry["synced_commit"] = "--output=pwned.txt"
        self.save([self.entry])
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("synced_commit", out)
        self.assertFalse((self.root / "pwned.txt").exists())

    def test_unsafe_paths_are_rejected(self):
        for bad in ("../outside", "/etc/passwd", "C:/Windows", "a/../../b", ""):
            e = {**self.entry, "covers": [bad]}
            self.save([e])
            code, out, _ = self.run_sync()
            self.assertEqual(1, code, bad)
            self.assertIn("PROBLEM", out, bad)
        e = {**self.entry, "artifact": "../x"}
        self.save([e])
        self.assertEqual(1, self.run_sync()[0])

    def test_pathspec_magic_is_treated_literally(self):
        e = {**self.entry, "covers": [":(top)src"]}
        self.save([e])
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("no longer exist", out)

    def test_schema_errors(self):
        cases = {
            "missing": {k: v for k, v in self.entry.items() if k != "tool"},
            "unknown": {**self.entry, "cover": ["src"]},
            "empty covers": {**self.entry, "covers": []},
            "bad id": {**self.entry, "id": "has space"},
            "bad commit": {**self.entry, "synced_commit": "latest"},
        }
        for label, e in cases.items():
            self.save([e])
            code, out, _ = self.run_sync()
            self.assertEqual(1, code, label)
            self.assertIn("PROBLEM", out, label)

    def test_duplicate_ids(self):
        self.save([self.entry, dict(self.entry)])
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("duplicate id", out)

    def test_wrong_version(self):
        self.write("verification/coverage.json", json.dumps({"version": 2, "entries": []}))
        code, _, err = self.run_sync()
        self.assertEqual(2, code)
        self.assertIn("version", err)


class MarkSynced(RepoCase):
    def test_refuses_dirty_covered_files_and_dirty_artifact(self):
        self.write("src/a.rs", "fn a() { /* dirty */ }\n")
        code, _, err = self.run_sync("--mark-synced", "buf")
        self.assertEqual(1, code)
        self.assertIn("uncommitted", err)
        self.assertEqual("UNSYNCED", self.entry_now()["synced_commit"])
        self.commit("clean")
        self.write("verification/lean/P.lean", "theorem t : True := by trivial\n")
        code, _, err = self.run_sync("--mark-synced", "buf")
        self.assertEqual(1, code)
        self.assertIn("P.lean", err)

    def test_unknown_id_is_a_usage_error(self):
        code, _, err = self.run_sync("--mark-synced", "nope")
        self.assertEqual(2, code)
        self.assertIn("no entry", err)

    def test_preserves_notes_and_other_fields(self):
        self.entry["notes"] = "model assumes n < 2**32"
        self.save([self.entry])
        self.commit("notes")
        self.synced()
        after = self.entry_now()
        self.assertEqual("model assumes n < 2**32", after["notes"])
        self.assertNotEqual("UNSYNCED", after["synced_commit"])
        self.assertEqual([], [p.name for p in (self.root / "verification").glob(".coverage-*")])


def failing(match, returncode=128, stderr="fatal: simulated failure", nth=1, timeout=False):
    """A stand-in for subprocess.run that fails the nth git call for which match(cmd) is true."""
    real_run = subprocess.run
    calls = {"n": 0}

    def fake(cmd, **kwargs):
        if match(cmd):
            calls["n"] += 1
            if calls["n"] == nth:
                if timeout:
                    raise subprocess.TimeoutExpired(cmd, 60)
                return subprocess.CompletedProcess(cmd, returncode, "", stderr)
        return real_run(cmd, **kwargs)

    return mock.patch.object(cs.subprocess, "run", side_effect=fake)


def has(word):
    return lambda cmd: word in cmd


class FailClosed(RepoCase):
    """A failing git command must never be read as "clean" or "unchanged"."""

    def setUp(self):
        super().setUp()
        self.synced()

    def assert_stops(self, ctx, expect, *argv):
        with ctx:
            code, out, err = self.run_sync(*argv)
        self.assertEqual(2, code, out + err)
        self.assertIn(expect, err)
        self.assertNotIn("ok      buf", out)
        self.assertNotIn("in sync", out)

    def test_git_status_failure(self):
        self.assert_stops(failing(has("status")), "git status failed")

    def test_git_diff_failure(self):
        self.assert_stops(failing(has("diff")), "git diff failed")

    def test_artifact_diff_failure_is_not_discarded(self):
        # the first diff checks covered code, the second checks the proof artifact
        self.assert_stops(failing(has("diff"), nth=2), "git diff failed")

    def test_commit_lookup_failure_is_not_read_as_missing_commit(self):
        self.assert_stops(failing(lambda c: "--verify" in c and "--quiet" in c), "git rev-parse failed")

    def test_ls_tree_failure(self):
        self.assert_stops(failing(has("ls-tree")), "git ls-tree failed")

    def test_timeout(self):
        self.assert_stops(failing(has("diff"), timeout=True), "timed out")

    def test_warn_only_does_not_hide_a_git_failure(self):
        self.assert_stops(failing(has("status")), "git status failed", "--warn-only")

    def test_git_missing(self):
        with mock.patch.object(cs.shutil, "which", return_value=None):
            code, _, err = self.run_sync()
        self.assertEqual(2, code)
        self.assertIn("not found", err)

    def test_mark_synced_head_lookup_failure_writes_nothing(self):
        before = (self.root / "verification" / "coverage.json").read_text(encoding="utf-8")
        with failing(lambda c: "rev-parse" in c and "HEAD" in c):
            code, _, err = self.run_sync("--mark-synced", "buf")
        self.assertEqual(2, code)
        self.assertIn("git rev-parse failed", err)
        self.assertEqual(before, (self.root / "verification" / "coverage.json").read_text(encoding="utf-8"))

    def test_mark_synced_status_failure_writes_nothing(self):
        before = (self.root / "verification" / "coverage.json").read_text(encoding="utf-8")
        with failing(has("status")):
            code, _, err = self.run_sync("--mark-synced", "buf")
        self.assertEqual(2, code)
        self.assertEqual(before, (self.root / "verification" / "coverage.json").read_text(encoding="utf-8"))


class InHead(RepoCase):
    def test_in_head(self):
        self.write("we[r]d/x.txt", "x\n")
        self.commit("glob chars")
        self.assertTrue(cs.in_head(self.root, "src/a.rs"))
        self.assertTrue(cs.in_head(self.root, "src"))
        self.assertTrue(cs.in_head(self.root, "we[r]d"))
        self.assertFalse(cs.in_head(self.root, "src/*"))      # pathspec magic is literal
        self.assertFalse(cs.in_head(self.root, "sr[c]"))
        self.assertFalse(cs.in_head(self.root, "src/a"))      # a prefix is not a match
        self.assertFalse(cs.in_head(self.root, "nope.rs"))

    def make_entry_for(self, rel_artifact: str) -> None:
        self.save([{**self.entry, "artifact": rel_artifact}])
        self.commit("entry")

    def test_mark_synced_refuses_an_ignored_artifact(self):
        self.write(".gitignore", "verification/lean/Ignored.lean\n")
        self.write("verification/lean/Ignored.lean", "theorem i : True := trivial\n")
        self.commit("ignore")
        self.make_entry_for("verification/lean/Ignored.lean")
        before = (self.root / "verification" / "coverage.json").read_text(encoding="utf-8")
        code, _, err = self.run_sync("--mark-synced", "buf")
        self.assertEqual(1, code)
        self.assertIn("not committed in HEAD", err)
        self.assertIn("Ignored.lean", err)
        self.assertEqual(before, (self.root / "verification" / "coverage.json").read_text(encoding="utf-8"))

    def test_check_flags_a_synced_entry_whose_covered_path_is_ignored(self):
        self.write(".gitignore", "secret/\n")
        self.write("secret/model.rs", "fn m() {}\n")
        self.commit("ignore")
        head = cs.git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.save([{**self.entry, "covers": ["secret"], "synced_commit": head}])
        code, out, _ = self.run_sync()
        self.assertEqual(1, code)
        self.assertIn("not committed in HEAD", out)


if __name__ == "__main__":
    unittest.main()