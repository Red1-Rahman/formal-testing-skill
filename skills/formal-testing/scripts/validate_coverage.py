#!/usr/bin/env python3
"""OPTIONAL: validate verification/coverage.json with Pydantic models.

This is an extra for teams that already use Pydantic. The core scripts stay dependency-free:
check_sync.py performs the same checks with the standard library only. Both enforce the same
rules, and tests/test_validate_coverage.py keeps them in agreement.

Requires: Pydantic v2 (the `pydantic` package, version 2 or later).

Usage:
    python validate_coverage.py                    # validate <repo>/verification/coverage.json
    python validate_coverage.py --file path.json
    python validate_coverage.py --json-schema      # print the JSON Schema for editors and CI

Exit codes: 0 valid, 1 invalid, 2 usage error (missing pydantic, unreadable file).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Annotated, Literal

try:
    from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator
except ImportError:  # pragma: no cover
    print("error: this optional script needs Pydantic v2 (package 'pydantic', version 2 or later)", file=sys.stderr)
    sys.exit(2)

UNSYNCED = "UNSYNCED"
_SHA = re.compile(r"[0-9a-fA-F]{7,64}")

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _repo_relative(value: str) -> str:
    text = value.replace("\\", "/")
    if (
        "\x00" in value
        or PurePosixPath(text).is_absolute()
        or PureWindowsPath(value).is_absolute()
        or re.match(r"^[A-Za-z]:", text)
    ):
        raise ValueError("must be a repository-relative path")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise ValueError("must be a repository-relative path without '..'")
    return "/".join(parts)


class CoverageEntry(BaseModel):
    """One verified component and the real source files its proof is about."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.\-]+$")]
    property: NonEmpty = Field(description="The guarantee, in plain English.")
    tool: NonEmpty = Field(description="Prover and version, for example 'Lean 4.37.1'.")
    artifact: NonEmpty = Field(description="Proof or model file, relative to the repository root.")
    covers: list[NonEmpty] = Field(min_length=1, description="Real source files or directories the proof is about.")
    synced_commit: str = Field(description=f"'{UNSYNCED}' or the commit at which the proof was last confirmed.")
    notes: str = ""

    @field_validator("artifact")
    @classmethod
    def _artifact_path(cls, v: str) -> str:
        return _repo_relative(v)

    @field_validator("covers")
    @classmethod
    def _covers_paths(cls, v: list[str]) -> list[str]:
        paths = [_repo_relative(p) for p in v]
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate paths in covers")
        return paths

    @field_validator("synced_commit")
    @classmethod
    def _commit(cls, v: str) -> str:
        v = v.strip()
        if v.upper() == UNSYNCED or _SHA.fullmatch(v):
            return v
        raise ValueError(f"must be '{UNSYNCED}' or a hex commit hash (7 to 64 characters)")


class CoverageFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    entries: list[CoverageEntry]

    @model_validator(mode="after")
    def _unique_ids(self) -> "CoverageFile":
        ids = [e.id for e in self.entries]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate entry ids: {dupes}")
        return self


def default_path() -> Path:
    """<repo root>/verification/coverage.json, found by walking up from the current directory."""
    here = Path.cwd().resolve()
    for parent in [here, *here.parents]:
        if (parent / ".git").exists():
            return parent / "verification" / "coverage.json"
    return here / "verification" / "coverage.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", help="coverage file (default: <repo root>/verification/coverage.json)")
    ap.add_argument("--json-schema", action="store_true", help="print the JSON Schema and exit")
    args = ap.parse_args(argv)

    if args.json_schema:
        print(json.dumps(CoverageFile.model_json_schema(), indent=2))
        return 0

    path = Path(args.file) if args.file else default_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    try:
        model = CoverageFile.model_validate_json(raw)
    except ValidationError as e:
        for err in e.errors():
            loc = ".".join(str(p) for p in err["loc"]) or "<file>"
            print(f"INVALID {loc}: {err['msg']}")
        print(f"\n{e.error_count()} problem(s) in {path}")
        return 1
    print(f"OK: {len(model.entries)} entr{'y' if len(model.entries) == 1 else 'ies'} valid in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())