#!/usr/bin/env python3
"""Detect stale verification: code covered by a proof changed after the proof was last confirmed.

Reads verification/coverage.json (see references/spec-writing.md for the schema), and for each
entry compares the files it covers against the commit in `synced_commit`.

Usage:
    python check_sync.py                       # check, exit 1 if anything is stale
    python check_sync.py --warn-only           # report but always exit 0 (non-blocking CI)
    python check_sync.py --mark-synced ID ...  # set synced_commit of the given ids to HEAD
    python check_sync.py --file path/to/coverage.json

Only run --mark-synced AFTER confirming the model/proof still describes the covered code at
HEAD. It refuses if covered files have uncommitted changes. Needs git; in CI use
`fetch-depth: 0` so old commits exist. Exit codes: 0 ok, 1 stale/problem, 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REQUIRED = ("id", "property", "tool", "artifact", "covers", "synced_commit")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data.get("entries"), list):
        print("error: coverage file needs an 'entries' list", file=sys.stderr)
        sys.exit(2)
    return data


def changed_files(commit: str, covers: list[str]) -> tuple[list[str], str | None]:
    """Covered files changed since `commit` (committed or uncommitted). Second item = error."""
    if git("cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        return [], f"commit {commit[:12]} not found (shallow clone? use fetch-depth: 0)"
    out = set()
    d = git("diff", "--name-only", commit, "HEAD", "--", *covers)
    if d.returncode != 0:
        return [], f"git diff failed: {d.stderr.strip()}"
    out.update(x for x in d.stdout.splitlines() if x)
    s = git("status", "--porcelain", "--", *covers)
    out.update(line[3:] for line in s.stdout.splitlines() if line)
    return sorted(out), None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default="verification/coverage.json")
    ap.add_argument("--warn-only", action="store_true")
    ap.add_argument("--mark-synced", nargs="+", metavar="ID")
    args = ap.parse_args()

    if git("rev-parse", "--is-inside-work-tree").returncode != 0:
        print("error: not inside a git repository", file=sys.stderr)
        return 2
    path = Path(args.file)
    data = load(path)
    entries = data["entries"]

    if args.mark_synced:
        head = git("rev-parse", "HEAD").stdout.strip()
        by_id = {e.get("id"): e for e in entries}
        for eid in args.mark_synced:
            e = by_id.get(eid)
            if e is None:
                print(f"error: no entry with id '{eid}'", file=sys.stderr)
                return 2
            dirty = git("status", "--porcelain", "--", *e["covers"]).stdout.strip()
            if dirty:
                print(f"refused: '{eid}' covers files with uncommitted changes; commit first:\n{dirty}", file=sys.stderr)
                return 1
            e["synced_commit"] = head
            print(f"{eid}: synced_commit -> {head[:12]}")
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return 0

    problems = 0
    for e in entries:
        eid = e.get("id", "<no id>")
        missing = [k for k in REQUIRED if k not in e]
        if missing:
            print(f"PROBLEM {eid}: missing fields {missing}")
            problems += 1
            continue
        gone = [c for c in e["covers"] if not Path(c).exists()]
        if gone:
            print(f"PROBLEM {eid}: covered path(s) no longer exist: {gone}")
            problems += 1
            continue
        commit = (e["synced_commit"] or "").strip()
        if not commit or commit.upper() == "UNSYNCED":
            print(f"STALE   {eid}: never synced (set after confirming the proof matches the code)")
            problems += 1
            continue
        files, err = changed_files(commit, e["covers"])
        if err:
            print(f"PROBLEM {eid}: {err}")
            problems += 1
        elif files:
            print(f"STALE   {eid}: covered code changed since {commit[:12]}: {', '.join(files)}")
            problems += 1
        else:
            print(f"ok      {eid}: covered code unchanged since {commit[:12]}")

    if problems:
        print(f"\n{problems} entr{'y needs' if problems == 1 else 'ies need'} review. Re-check the model/proof against the "
              "changed code, update it if needed, then run --mark-synced <id>.")
        return 0 if args.warn_only else 1
    print("\nAll verification entries are in sync with the code.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
