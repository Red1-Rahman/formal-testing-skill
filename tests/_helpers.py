"""Shared test helpers: make the skill's scripts importable and run them quietly."""
from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / "skills" / "formal-testing"
SCRIPTS = SKILL / "scripts"
TEMPLATE = SKILL / "assets" / "lean-template"
POLICY = REPO / "tools" / "skill_policy"

for _path in (SCRIPTS, POLICY):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


def run_main(main, argv: list[str]) -> tuple[int, str, str]:
    """Call a script's main(argv) and capture (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()